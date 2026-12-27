"""Store large voice weights as <100 MiB git-friendly chunks, and restore them.

GPT-SoVITS weights (``characters/*/tts/**/*.pth`` and ``*.ckpt``) and RVC
index files (``characters/*/rvc/**/*.index``) are larger than GitHub's 100 MiB
per-file limit, so the private repo tracks them as ``<file>.part001``,
``<file>.part002`` ... chunks. After cloning, or whenever a weight file is
missing, run::

    python scripts/voice_model_chunks.py restore

A manifest (``characters/voice_chunks_manifest.json``) records each file's
size, part count and SHA-256, so restore can detect missing or corrupted parts
and verify the merged file byte-for-byte.

After replacing a weight locally, re-create its chunks with::

    python scripts/voice_model_chunks.py split

The original *.pth / *.ckpt files are ignored by git (see .gitignore).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
CHARS_DIR = ROOT / "characters"
MANIFEST_PATH = CHARS_DIR / "voice_chunks_manifest.json"
DEFAULT_CHUNK_MB = 90
PART_RE = re.compile(r"^(?P<base>.+)\.part(?P<index>\d{3,})$")
COPY_BLOCK = 8 * 1024 * 1024


def iter_weight_files(chars_dir: Path) -> list[Path]:
    """Files stored as chunks: TTS *.pth/*.ckpt and RVC *.index."""
    files: list[Path] = []
    for pattern, suffixes in (
        ("*/tts/**/*", {".pth", ".ckpt"}),
        ("*/rvc/**/*", {".index"}),
    ):
        files.extend(
            p for p in chars_dir.glob(pattern)
            if p.is_file() and p.suffix.lower() in suffixes
        )
    return sorted(files)


def parts_for(base: Path) -> list[Path]:
    found: list[tuple[int, Path]] = []
    for p in base.parent.glob(f"{base.name}.part*"):
        if not p.is_file():
            continue
        m = PART_RE.match(p.name)
        if m and m.group("base") == base.name:
            found.append((int(m.group("index")), p))
    found.sort()
    return [p for _, p in found]


def find_part_sets(chars_dir: Path) -> dict[Path, list[tuple[int, Path]]]:
    sets: dict[Path, list[tuple[int, Path]]] = {}
    for p in chars_dir.glob("*/tts/**/*.part*"):
        if not p.is_file():
            continue
        m = PART_RE.match(p.name)
        if not m:
            continue
        base = p.with_name(m.group("base"))
        sets.setdefault(base, []).append((int(m.group("index")), p))
    return sets


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(COPY_BLOCK), b""):
            h.update(block)
    return h.hexdigest()


def sha256_parts(parts: list[Path]) -> str:
    h = hashlib.sha256()
    for part in parts:
        with part.open("rb") as f:
            for block in iter(lambda: f.read(COPY_BLOCK), b""):
                h.update(block)
    return h.hexdigest()


def write_manifest(chunk_mb: int) -> None:
    files: list[dict] = []
    for base in iter_weight_files(CHARS_DIR):
        parts = parts_for(base)
        if not parts:
            print(f"[警告] 缺少分片，未写入清单: {base.relative_to(ROOT)}")
            continue
        parts = sorted(parts)
        files.append(
            {
                "path": base.relative_to(ROOT).as_posix(),
                "size": sum(p.stat().st_size for p in parts),
                "sha256": sha256_parts(parts),
                "parts": len(parts),
            }
        )
    manifest = {"format": "tts-chunks-v1", "chunk_mb": chunk_mb, "files": files}
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[清单] {MANIFEST_PATH.relative_to(ROOT)}: {len(files)} 个权重")


def _remove_stale_parts(weight: Path, keep: set[Path]) -> None:
    for old in weight.parent.glob(f"{weight.name}.part*"):
        if old in keep or not old.is_file():
            continue
        m = PART_RE.match(old.name)
        if m and m.group("base") == weight.name:
            old.unlink()


def split_file(weight: Path, chunk_size: int) -> list[Path]:
    parts: list[Path] = []
    with weight.open("rb") as src:
        index = 1
        while True:
            data = src.read(chunk_size)
            if not data:
                break
            part = weight.with_name(f"{weight.name}.part{index:03d}")
            part.write_bytes(data)
            parts.append(part)
            index += 1
    if not parts:  # empty file still needs a marker part
        part = weight.with_name(f"{weight.name}.part001")
        part.write_bytes(b"")
        parts.append(part)
    _remove_stale_parts(weight, set(parts))
    return parts


def restore_file(base: Path, parts: list[tuple[int, Path]]) -> bool:
    parts = sorted(parts)
    if [i for i, _ in parts] != list(range(1, len(parts) + 1)):
        print(f"[跳过] 分片编号不连续: {base}")
        return False
    total = sum(p.stat().st_size for _, p in parts)
    if base.exists() and base.stat().st_size == total:
        print(f"[已存在] {base.relative_to(ROOT)}")
        return False
    tmp = base.with_name(base.name + ".restoring")
    try:
        with tmp.open("wb") as out:
            for _, part in parts:
                with part.open("rb") as src:
                    shutil.copyfileobj(src, out, length=COPY_BLOCK)
        os.replace(tmp, base)
    finally:
        if tmp.exists():
            tmp.unlink()
    print(f"[已合并] {base.relative_to(ROOT)} ({total / (1024 * 1024):.1f} MB)")
    return True


def cmd_split(args: argparse.Namespace) -> int:
    chunk_size = max(1, args.chunk_mb) * 1024 * 1024
    weights = iter_weight_files(CHARS_DIR)
    if not weights:
        print("未找到 characters/*/tts/**/*.pth 或 *.ckpt")
        return 1
    for weight in weights:
        parts = split_file(weight, chunk_size)
        print(
            f"[已分片] {weight.relative_to(ROOT)} -> {len(parts)} 片"
            f" ({weight.stat().st_size / (1024 * 1024):.1f} MB)"
        )
    write_manifest(args.chunk_mb)
    return 0


def cmd_manifest(_args: argparse.Namespace) -> int:
    existing = load_manifest()
    chunk_mb = int(existing.get("chunk_mb", DEFAULT_CHUNK_MB)) if existing else DEFAULT_CHUNK_MB
    write_manifest(chunk_mb)
    return 0


def load_manifest() -> dict | None:
    if not MANIFEST_PATH.exists():
        return None
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"[清单] 读取失败，回退到扫描分片: {exc}")
        return None
    return data if isinstance(data, dict) else None


def restore_from_manifest(manifest: dict) -> int:
    failures = 0
    files = manifest.get("files", [])
    if not isinstance(files, list):
        print("[清单] 格式错误：files 不是数组")
        return 1
    for entry in files:
        try:
            rel = str(entry["path"])
            expected_size = int(entry["size"])
            expected_sha = str(entry["sha256"]).lower()
            part_count = int(entry["parts"])
        except (KeyError, TypeError, ValueError):
            print(f"[清单] 条目格式错误: {entry!r}")
            failures += 1
            continue
        base = ROOT / rel
        parts = [base.with_name(f"{base.name}.part{i:03d}") for i in range(1, part_count + 1)]
        missing = [p.relative_to(ROOT).as_posix() for p in parts if not p.exists()]
        if missing:
            print(f"[缺少分片] {rel}: 缺 {len(missing)} 片（请重新 git clone / checkout）")
            failures += 1
            continue
        if sum(p.stat().st_size for p in parts) != expected_size:
            print(f"[分片大小不符] {rel}（仓库不完整，请重新 clone）")
            failures += 1
            continue
        if base.exists() and base.stat().st_size == expected_size:
            if sha256_file(base) == expected_sha:
                print(f"[已存在且校验通过] {rel}")
                continue
            print(f"[原文件校验失败，将重新合并] {rel}")
        tmp = base.with_name(base.name + ".restoring")
        h = hashlib.sha256()
        try:
            with tmp.open("wb") as out:
                for part in parts:
                    with part.open("rb") as src:
                        for block in iter(lambda: src.read(COPY_BLOCK), b""):
                            out.write(block)
                            h.update(block)
            if h.hexdigest() != expected_sha:
                print(f"[校验失败] {rel}: 合并结果 SHA-256 与清单不符（分片可能损坏）")
                failures += 1
                continue
            os.replace(tmp, base)
            print(f"[已合并并校验] {rel} ({expected_size / (1024 * 1024):.1f} MB)")
        finally:
            if tmp.exists():
                tmp.unlink()
    return 1 if failures else 0


def cmd_restore(_args: argparse.Namespace) -> int:
    manifest = load_manifest()
    if manifest is not None:
        return restore_from_manifest(manifest)
    sets = find_part_sets(CHARS_DIR)
    if not sets:
        print("未找到分片（*.part001 等）")
        return 0
    for base, parts in sorted(sets.items()):
        restore_file(base, parts)
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_split = sub.add_parser("split", help="将语音权重切分为 <100MB 分片并生成清单")
    p_split.add_argument("--chunk-mb", type=int, default=DEFAULT_CHUNK_MB)
    p_split.set_defaults(func=cmd_split)
    p_restore = sub.add_parser("restore", help="将分片合并回原始权重文件并按清单校验")
    p_restore.set_defaults(func=cmd_restore)
    p_manifest = sub.add_parser("manifest", help="根据现有分片重新生成清单")
    p_manifest.set_defaults(func=cmd_manifest)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
