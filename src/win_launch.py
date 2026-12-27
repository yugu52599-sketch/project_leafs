"""Hidden-console process launching for the desktop app.

The project is normally started from ``Project Leaf.exe`` (a tiny windowed stub),
so every Python child process must run without a console window. Output that used
to go to the console is appended to ``runtime/logs/<name>.log`` instead.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_MAX_LOG_BYTES = 1_000_000


def gui_python() -> str:
    """Prefer pythonw.exe next to the current interpreter so no console window appears."""
    exe = Path(sys.executable)
    if not getattr(sys, "frozen", False) and sys.platform == "win32":
        pyw = exe.with_name("pythonw.exe")
        if pyw.is_file():
            return str(pyw)
    return str(exe)


def hidden_flags() -> int:
    """CREATE_NO_WINDOW on Windows; 0 elsewhere."""
    if sys.platform != "win32":
        return 0
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def log_path(log_name: str, runtime_dir: Path | str | None = None) -> Path:
    base = Path(runtime_dir) if runtime_dir is not None else (_PROJECT_ROOT / "runtime")
    return base / "logs" / Path(str(log_name)).name


def rotate_log(path: Path, max_bytes: int = _MAX_LOG_BYTES) -> None:
    """Keep logs bounded: rename a too-large log to <name>.old before appending again."""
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


def spawn_python(
    args: list[str],
    log_name: str,
    cwd: Path | str | None = None,
    runtime_dir: Path | str | None = None,
) -> subprocess.Popen:
    """Start a Python child process (pythonw, no console, unbuffered) logging to a file."""
    log = log_path(log_name, runtime_dir)
    log.parent.mkdir(parents=True, exist_ok=True)
    rotate_log(log)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONUTF8", "1")
    cmd = [gui_python(), "-u", *[str(a) for a in args]]
    with log.open("a", encoding="utf-8", errors="replace") as fp:
        return subprocess.Popen(
            cmd,
            cwd=str(cwd) if cwd else None,
            stdin=subprocess.DEVNULL,
            stdout=fp,
            stderr=subprocess.STDOUT,
            creationflags=hidden_flags(),
            env=env,
        )


def has_console() -> bool:
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (AttributeError, OSError, ValueError):
        return False


def notify_error(title: str, message: str) -> None:
    """Always print; also pop a native dialog when running without a console."""
    print(f"[{title}] {message}", flush=True)
    if sys.platform != "win32" or has_console():
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, str(message), f"Project Leaf · {title}", 0x10)
    except Exception:  # noqa: BLE001
        pass
