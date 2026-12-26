"""Build a clean share package for friends (excludes personal data and copyrighted assets).

Usage:
    python scripts/prepare_share.py --out ../project_leaf_share
"""

from __future__ import annotations

import argparse
import fnmatch
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

EXCLUDE_NAMES = {
    ".venv",
    "model",
    "runtime",
    ".env",
    "GPT-SoVITS-v2pro-20250604",
    "NapCat-OneKey",
    "RVC",
    "docs",
    "__pycache__",
    ".git",
    ".superpowers",
}
EXCLUDE_GLOBS = (
    "characters/*/live2d/*",
    "characters/*/tts/*",
    "characters/*/emotions/*",
    "characters/*/rvc/*",
    "*.pth",
    "*.ckpt",
    "*.index",
    "*.moc",
    "*.moc3",
)

WHITELIST_DIRS = ("src", "ui", "scripts", "characters", "presets", "prompts", "tests")
WHITELIST_FILES = (
    "requirements.txt",
    ".env.example",
    "launch.bat",
    "run_bot.py",
    "world_book_template.json",
    "world_book_mygo_mujica.json",
)


def _excluded(rel: Path) -> bool:
    if any(part in EXCLUDE_NAMES for part in rel.parts):
        return True
    posix = rel.as_posix()
    for pat in EXCLUDE_GLOBS:
        if fnmatch.fnmatch(posix, pat) or fnmatch.fnmatch(rel.name, pat):
            return True
    return False


def build_share(project_root: Path, out_dir: Path) -> list[str]:
    project_root = Path(project_root)
    out_dir = Path(out_dir)
    copied: list[str] = []

    def copy_file(src: Path, rel: Path) -> None:
        if _excluded(rel):
            return
        dst = out_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(rel.as_posix())

    for d in WHITELIST_DIRS:
        base = project_root / d
        if not base.is_dir():
            continue
        for f in sorted(base.rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(project_root)
            copy_file(f, rel)

    for name in WHITELIST_FILES:
        f = project_root / name
        if f.is_file():
            copy_file(f, Path(name))

    for f in sorted(project_root.glob("README*")):
        if f.is_file():
            copy_file(f, Path(f.name))

    return copied


def _unsafe_out_dir(out_dir: Path) -> bool:
    """Refuse to delete the project root/ancestors, the user's home or a drive root."""
    try:
        resolved = out_dir.resolve()
        project = PROJECT_ROOT.resolve()
        home = Path.home().resolve()
    except OSError:
        return True
    if resolved == resolved.parent or resolved == home or resolved == project:
        return True
    if project.is_relative_to(resolved):
        return True
    return resolved.is_relative_to(project)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(PROJECT_ROOT.parent / "project_leaf_share"))
    parser.add_argument("--force", action="store_true", help="覆盖已存在的输出目录")
    args = parser.parse_args()

    out_dir = Path(args.out)
    if out_dir.exists():
        if not args.force:
            print(f"输出目录已存在：{out_dir}（加 --force 覆盖）")
            return 1
        if _unsafe_out_dir(out_dir):
            print(f"拒绝删除不安全的输出目录：{out_dir.resolve()}")
            return 1
        shutil.rmtree(out_dir)
    copied = build_share(PROJECT_ROOT, out_dir)
    zip_base = out_dir.with_suffix("")
    archive = shutil.make_archive(str(zip_base), "zip", root_dir=str(out_dir.parent), base_dir=out_dir.name)
    print(f"已生成分享包：{out_dir}（{len(copied)} 个文件）")
    print(f"压缩包：{archive}")
    print("提醒：分享包不含 .env / runtime / 模型 / 语音权重；对方双击 launch.bat 打开启动器，填好 API 后在启动器里点「启动桌面版」。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
