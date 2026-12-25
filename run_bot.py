#!/usr/bin/env python3
"""Project Leaf QQ Bot — 若叶睦 群聊助手 entry point.

Run:  python run_bot.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.bot import run_bot


def main() -> None:
    # Redirected stdout on Windows defaults to the GBK code page; make output
    # UTF-8 so a stray non-GBK character can never crash the event loop.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

    print("Project Leaf QQ Bot 启动中...")
    print("支持 OneBot v11 协议 (NapCatQQ)")
    try:
        asyncio.run(run_bot())
    except KeyboardInterrupt:
        print("\n[Bot] 已退出。")


if __name__ == "__main__":
    main()
