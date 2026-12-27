"""Build ``Project Leaf.exe`` (windowed PyInstaller stub) and its paper-leaf icon.

Usage:
    .venv\\Scripts\\python.exe scripts\\build_launcher_exe.py

Requires PyInstaller (installed on demand into the active interpreter) and Pillow.
The exe sits in the project root and simply starts ``.venv\\Scripts\\pythonw.exe -m
src.launcher`` without any console window. Re-run after editing the stub.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
ICON_PATH = ROOT / "assets" / "leaf.ico"
EXE_NAME = "Project Leaf"


def _bezier(p0, p1, p2, steps=24):
    out = []
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        out.append((x, y))
    return out


def make_icon(path: Path = ICON_PATH) -> Path:
    """Draw a paper-and-garden leaf icon (rounded paper tile + sage leaf)."""
    from PIL import Image, ImageDraw

    size = 1024
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # rounded paper tile with a soft border
    pad = int(size * 0.05)
    radius = int(size * 0.24)
    d.rounded_rectangle(
        (pad, pad, size - pad, size - pad), radius=radius,
        fill=(247, 243, 234, 255), outline=(218, 211, 194, 255), width=int(size * 0.022),
    )

    # leaf body: two quadratic curves from base (lower-left) to tip (upper-right)
    base = (size * 0.30, size * 0.71)
    tip = (size * 0.74, size * 0.26)
    ctrl_a = (size * 0.26, size * 0.34)   # upper edge
    ctrl_b = (size * 0.78, size * 0.66)   # lower edge
    edge_a = _bezier(base, ctrl_a, tip)
    edge_b = _bezier(tip, ctrl_b, base)
    d.polygon(edge_a + edge_b, fill=(95, 115, 85, 255))

    # midrib + stem in paper colour
    mid = _bezier(base, (size * 0.50, size * 0.48), tip, steps=32)
    d.line(mid, fill=(247, 243, 234, 235), width=int(size * 0.026), joint="curve")
    d.line(
        [(base[0] - size * 0.05, base[1] + size * 0.08), base],
        fill=(95, 115, 85, 255), width=int(size * 0.032),
    )
    # two side veins
    for t, sgn in ((0.38, -1), (0.58, 1), (0.38, 1), (0.58, -1)):
        idx = int(t * (len(mid) - 1))
        px, py = mid[idx]
        d.line(
            [(px, py), (px + size * 0.09 * sgn + size * 0.03, py - size * 0.10)],
            fill=(247, 243, 234, 200), width=int(size * 0.014),
        )

    img = img.resize((256, 256), Image.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    return path


def ensure_pyinstaller() -> None:
    if importlib.util.find_spec("PyInstaller") is not None:
        return
    print("PyInstaller not found — installing into the current interpreter...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])


def build() -> Path:
    make_icon()
    ensure_pyinstaller()
    work = ROOT / "build" / "pyinstaller"
    work.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        EXE_NAME,
        "--icon",
        str(ICON_PATH),
        "--distpath",
        str(ROOT),
        "--workpath",
        str(work),
        "--specpath",
        str(work),
        str(ROOT / "scripts" / "launcher_stub.py"),
    ]
    subprocess.check_call(cmd, cwd=str(ROOT))
    exe = ROOT / f"{EXE_NAME}.exe"
    if not exe.is_file():
        raise SystemExit(f"build failed: {exe} not found")
    return exe


if __name__ == "__main__":
    out = build()
    print(f"Built: {out} ({out.stat().st_size // 1024} KB)")
