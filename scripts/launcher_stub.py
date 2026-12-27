"""Tiny windowed entry stub behind ``Project Leaf.exe``.

Starts the real launcher (``.venv\\Scripts\\pythonw.exe -u -m src.launcher``) with no
console window and logs its output to ``runtime/logs/launcher.log``. Built with
``scripts/build_launcher_exe.py`` (PyInstaller --onefile --windowed).

Stdlib only: this runs before any project dependency is available.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

_MAX_LOG_BYTES = 1_000_000


def _project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _message_box(title: str, text: str) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, str(text), str(title), 0x10)
    except Exception:  # noqa: BLE001
        pass


def _gui_python(root: Path) -> Path | None:
    scripts = root / ".venv" / "Scripts"
    for name in ("pythonw.exe", "python.exe"):
        candidate = scripts / name
        if candidate.is_file():
            return candidate
    return None


def _rotate(path: Path, max_bytes: int = _MAX_LOG_BYTES) -> None:
    try:
        if path.is_file() and path.stat().st_size > max_bytes:
            old = path.with_name(path.name + ".old")
            try:
                if old.exists():
                    old.unlink()
                path.replace(old)
            except OSError:
                pass
    except OSError:
        pass


def _launch_command(root: Path, python: Path) -> list[str]:
    return [str(python), "-u", "-m", "src.launcher"]


def main() -> int:
    root = _project_root()
    python = _gui_python(root)
    if python is None:
        _message_box(
            "Project Leaf",
            "未找到 .venv\\Scripts\\pythonw.exe。\n\n请先双击根目录的 launch.bat 完成首次安装（创建虚拟环境并安装依赖），然后再双击本程序。",
        )
        return 1

    logs_dir = root / "runtime" / "logs"
    log = logs_dir / "launcher.log"
    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
        _rotate(log)
    except OSError:
        pass

    cmd = _launch_command(root, python)
    if os.environ.get("LEAF_EXE_PROBE"):
        probe = root / "runtime" / "stub_probe.json"
        try:
            probe.write_text(
                json.dumps({"cmd": cmd, "cwd": str(root), "frozen": bool(getattr(sys, "frozen", False))}, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass
        return 0

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONUTF8", "1")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    try:
        with log.open("a", encoding="utf-8", errors="replace") as fp:
            fp.write(f"\n=== Project Leaf launcher {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
            fp.flush()
            subprocess.Popen(
                cmd,
                cwd=str(root),
                stdin=subprocess.DEVNULL,
                stdout=fp,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
                env=env,
            )
    except Exception as exc:  # noqa: BLE001
        _message_box("Project Leaf", f"启动启动器失败：\n{exc}\n\n可尝试双击 launch.bat 查看错误。")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
