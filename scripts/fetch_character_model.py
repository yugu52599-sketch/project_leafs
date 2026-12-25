"""Download a community Live2D model into characters/<id>/live2d/ (personal use only).

Example:
    python scripts/fetch_character_model.py --character sakiko

Notes:
- 素材版权属 Bushiroad / Craft Egg，仅限个人学习使用，请勿公开传播或商用。
- 模型文件放在 characters/<id>/live2d/ 下，该目录被 .gitignore 与分享脚本排除。
- 优先使用已登录的 `gh` CLI 下载（可绕过本机损坏的 git 代理）；没有 gh 时尝试直连。
"""

from __future__ import annotations

import argparse
import base64
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# character id -> (repo, model dir, files relative to model dir)
TARGETS = {
    "sakiko": (
        "beiqi7/live2d-mygo-mujica",
        "public/model/avemujica/sakiko/341_jh_school_winter-2023",
        [
            "index.json",
            "data/model.moc",
            "data/physics.json",
            "data/textures/texture_00.png",
            "data/textures/texture_01.png",
        ],
    ),
}


def _gh_api_json(path: str) -> dict:
    out = subprocess.run(
        ["gh", "api", path], capture_output=True, check=True, text=True, encoding="utf-8"
    )
    return json.loads(out.stdout)


def _gh_download(repo: str, remote_path: str, dest: Path) -> None:
    content_path = f"repos/{repo}/contents/{remote_path}"
    meta = _gh_api_json(content_path)
    size = int(meta.get("size") or 0)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if size > 1_000_000 or not meta.get("content"):
        sha = meta["sha"]
        raw = subprocess.run(
            [
                "gh",
                "api",
                "-H",
                "Accept: application/vnd.github.raw",
                f"repos/{repo}/git/blobs/{sha}",
            ],
            capture_output=True,
            check=True,
        )
        dest.write_bytes(raw.stdout)
        return
    dest.write_bytes(base64.b64decode(meta["content"]))


def fetch(character: str) -> int:
    if not shutil.which("gh"):
        print("未找到 gh CLI。请安装 GitHub CLI 并登录，或手动把模型文件放到 "
              "characters/<id>/live2d/（见 characters/README.md）。")
        return 1
    if character not in TARGETS:
        print(f"没有内置 {character} 的下载源；可用: {', '.join(TARGETS)}")
        return 1
    repo, model_dir, files = TARGETS[character]
    dest_root = ROOT / "characters" / character / "live2d" / Path(model_dir).name
    for rel in files:
        dest = dest_root / rel
        if dest.exists() and dest.stat().st_size > 0:
            print(f"跳过（已存在）: {dest.relative_to(ROOT)}")
            continue
        print(f"下载 {rel} ...")
        _gh_download(repo, f"{model_dir}/{rel}", dest)
    print(f"完成：{dest_root.relative_to(ROOT)}")
    print("提示：素材仅限个人学习使用，请勿公开传播；该目录不会进入 git / 分享包。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--character", default="sakiko")
    parser.add_argument("--variant", default="341_jh_school_winter-2023", help="仅作记录；当前内置该变体")
    args = parser.parse_args()
    return fetch(args.character)


if __name__ == "__main__":
    sys.exit(main())
