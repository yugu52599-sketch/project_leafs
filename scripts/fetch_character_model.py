"""Download a community Live2D model into characters/<id>/live2d/ (personal use only).

Example:
    python scripts/fetch_character_model.py --character sakiko

Notes:
- 素材版权属 Bushiroad / Craft Egg，仅限个人学习使用，请勿公开传播或商用。
- 模型文件放在 characters/<id>/live2d/ 下，随私人仓库提交、不进分享包。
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

# character id -> (repo, [(model dir, files or None for "all files under dir")])
TARGETS = {
    "sakiko": (
        "beiqi7/live2d-mygo-mujica",
        [
            (
                "public/model/avemujica/sakiko/341_jh_school_winter-2023",
                [
                    "index.json",
                    "data/model.moc",
                    "data/physics.json",
                    "data/textures/texture_00.png",
                    "data/textures/texture_01.png",
                ],
            ),
        ],
    ),
    "mana": (
        "beiqi7/live2d-mygo-mujica",
        [
            ("public/model/avemujica/mana/018_sumimi", None),
            ("public/model/avemujica/mana/018_general", None),
        ],
    ),
    "anon": (
        "beiqi7/live2d-mygo-mujica",
        [
            ("public/model/anon/037_casual-2023", None),
            ("public/model/anon/037_general", None),
        ],
    ),
    "rana": (
        "beiqi7/live2d-mygo-mujica",
        [
            ("public/model/rana/038_casual-2023", None),
            ("public/model/rana/038_general", None),
        ],
    ),
    "soyo": (
        "beiqi7/live2d-mygo-mujica",
        [
            ("public/model/soyo/039_casual-2023", None),
            ("public/model/soyo/039_general", None),
        ],
    ),
    "taki": (
        "beiqi7/live2d-mygo-mujica",
        [
            ("public/model/taki/040_casual-2023", None),
            ("public/model/taki/040_general", None),
        ],
    ),
    "tomori": (
        "beiqi7/live2d-mygo-mujica",
        [
            ("public/model/tomori/036_casual-2023", None),
            ("public/model/tomori/036_general", None),
        ],
    ),
}


def _gh_api_json(path: str) -> dict:
    out = subprocess.run(
        ["gh", "api", path], capture_output=True, check=True, text=True, encoding="utf-8"
    )
    return json.loads(out.stdout)


def _gh_tree(repo: str) -> list[dict]:
    out = subprocess.run(
        ["gh", "api", f"repos/{repo}/git/trees/main?recursive=1"],
        capture_output=True, check=True, text=True, encoding="utf-8",
    )
    return json.loads(out.stdout).get("tree", [])


def _gh_blob(repo: str, sha: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = subprocess.run(
        ["gh", "api", "-H", "Accept: application/vnd.github.raw", f"repos/{repo}/git/blobs/{sha}"],
        capture_output=True, check=True,
    )
    dest.write_bytes(raw.stdout)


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
    repo, groups = TARGETS[character]
    tree = None
    for model_dir, files in groups:
        dest_root = ROOT / "characters" / character / "live2d" / Path(model_dir).name
        if files is None:
            if tree is None:
                tree = _gh_tree(repo)
            prefix = model_dir.rstrip("/") + "/"
            nodes = [n for n in tree if n.get("type") == "blob" and n.get("path", "").startswith(prefix)]
            if not nodes:
                print(f"仓库里找不到模型目录：{model_dir}")
                return 1
            files = [n["path"][len(prefix):] for n in nodes]
            for node, rel in zip(nodes, files):
                dest = dest_root / rel
                if dest.exists() and dest.stat().st_size == int(node.get("size") or 0):
                    print(f"跳过（已存在）: {dest.relative_to(ROOT)}")
                    continue
                print(f"下载 {rel} ...")
                _gh_blob(repo, node["sha"], dest)
        else:
            for rel in files:
                dest = dest_root / rel
                if dest.exists() and dest.stat().st_size > 0:
                    print(f"跳过（已存在）: {dest.relative_to(ROOT)}")
                    continue
                print(f"下载 {rel} ...")
                _gh_download(repo, f"{model_dir}/{rel}", dest)
        print(f"完成：{dest_root.relative_to(ROOT)}")
    print("提示：素材仅限个人学习使用，请勿公开传播；该目录随私人仓库提交、不进分享包。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--character", default="sakiko")
    parser.add_argument("--variant", default="341_jh_school_winter-2023", help="仅作记录；当前内置该变体")
    args = parser.parse_args()
    return fetch(args.character)


if __name__ == "__main__":
    sys.exit(main())
