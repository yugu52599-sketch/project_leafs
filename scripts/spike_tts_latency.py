"""Spike: measure one GPT-SoVITS synthesis latency (skips if service is down)."""
import os
import socket
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False


def main() -> int:
    load_dotenv(dotenv_path=str(ROOT / ".env"), encoding="utf-8-sig")
    url = os.getenv("GPT_SOVITS_URL", "http://127.0.0.1:9880").rstrip("/")
    host = url.split("://")[-1].split(":")[0]
    port = int(url.split(":")[-1])
    if not _port_open(host, port):
        print(f"GPT-SoVITS 未启动（{url}），跳过延迟测量")
        return 0
    ref = os.getenv("GPT_SOVITS_REF_WAV", "")
    payload = {
        "text": "今天天气很好，我们一起出去走走吧，顺便买点你喜欢的东西回来。",
        "text_lang": os.getenv("GPT_SOVITS_TEXT_LANG", "zh"),
        "ref_audio_path": str((ROOT / ref).resolve()) if ref else "",
        "prompt_text": os.getenv("GPT_SOVITS_PROMPT_TEXT", ""),
        "prompt_lang": os.getenv("GPT_SOVITS_PROMPT_LANG", "ja"),
        "speed": 1.0,
    }
    t0 = time.monotonic()
    try:
        r = requests.post(f"{url}/", json=payload, timeout=180)
        dt = time.monotonic() - t0
        print(f"HTTP {r.status_code} latency={dt:.2f}s bytes={len(r.content)}")
    except Exception as exc:  # noqa: BLE001
        print("request failed:", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
