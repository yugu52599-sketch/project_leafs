"""Store large voice weights as <100 MiB git-friendly chunks, and restore them.

GPT-SoVITS weights (``characters/*/tts/**/*.pth`` and ``*.ckpt``) are larger
than GitHub's 100 MiB per-file limit, so the private repo tracks them as
``<file>.part001``, ``<file>.part002`` ... chunks. After cloning, or whenever a
weight file is missing, run::

    python scripts/voice_model_chunks.py restore

After replacing a weight locally, re-create its chunks with::

    python scripts/voice_model_chunks.py split

The original *.pth / *.ckpt files are ignored by git (see .gitignore).
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
CHARS_DIR = ROOT / "characters"
WEIGHT_SUFFIXES = {".pth", ".ckpt"}
DEFAULT_CHUNK_MB = 90
PART_RE = re.compile(r"^(?P<base>.+)\.part(?P<index>\d{3,})$")


def iter_weight_files(chars_dir: Path) -> list[Path]:
    files = [
        p for p in chars_dir.glob("*/tts/**/*")
        if p.is_file() and p.suffix.lower() in WEIGHT_SUFFIXES
    ]
    return sorted(files)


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
                    shutil.copyfileobj(src, out, length=8 * 1024 * 1024)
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
    return 0


def cmd_restore(_args: argparse.Namespace) -> int:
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
    p_split = sub.add_parser("split", help="将语音权重切分为 <100MB 分片")
    p_split.add_argument("--chunk-mb", type=int, default=DEFAULT_CHUNK_MB)
    p_split.set_defaults(func=cmd_split)
    p_restore = sub.add_parser("restore", help="将分片合并回原始权重文件")
    p_restore.set_defaults(func=cmd_restore)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
