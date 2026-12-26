"""Send text replies to QQ groups via WebSocket (OneBot v11 action API).

Uses the existing WebSocket connection — no separate HTTP port needed.
"""

from __future__ import annotations

import asyncio
import json
import re
import time


# QQ messages have a practical limit around 4500 bytes (UTF-8).
# Conservative character limit for Chinese text.
_MAX_SEGMENT_LEN = 2000

# Split at sentence boundaries when segmenting long messages.
_SPLIT_CHARS = re.compile(r"[。！？!?\n]")


def _escape_cq(text: str) -> str:
    """Prevent model text from being interpreted as OneBot CQ codes / @all."""
    return text.replace("&", "&amp;").replace("[", "&#91;").replace("]", "&#93;")


def _split_text(text: str, max_len: int = _MAX_SEGMENT_LEN) -> list[str]:
    max_len = max(1, int(max_len))
    if len(text) <= max_len:
        return [text]

    segments: list[str] = []
    remaining = text

    while len(remaining) > max_len:
        split_at = -1
        for match in _SPLIT_CHARS.finditer(remaining[:max_len]):
            split_at = match.end()

        if split_at <= max_len // 2:
            split_at = max_len

        segments.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()

    if remaining:
        segments.append(remaining)

    return segments


async def send_group_reply(
    ws,
    group_id: str,
    user_id: str,
    text: str,
    *,
    max_segment_len: int = _MAX_SEGMENT_LEN,
) -> bool:
    """Send a text reply to a QQ group via OneBot v11 WebSocket action.

    Parameters
    ----------
    ws:
        Active websockets connection to NapCatQQ.
    group_id:
        Target group (string of digits).
    user_id:
        The user being replied to — will be @ mentioned in the first segment.
    text:
        Reply text.  Automatically split into multiple messages if too long.
    max_segment_len:
        Max characters per segment.

    Returns
    -------
    True on success, False on failure.
    """
    segments = _split_text(text, max_segment_len)
    uid = re.sub(r"\D", "", str(user_id or ""))

    for i, segment in enumerate(segments):
        body = _escape_cq(segment)
        if i == 0 and uid:
            message_text = f"[CQ:at,qq={uid}] {body}"
        else:
            message_text = body

        action = {
            "action": "send_group_msg",
            "params": {
                "group_id": int(group_id),
                "message": message_text,
                "auto_escape": False,
            },
            "echo": f"send_{int(time.time() * 1000)}",
        }

        try:
            await ws.send(json.dumps(action, ensure_ascii=False))
        except Exception as exc:
            print(f"[Bot] WebSocket 发送失败: {exc}")
            return False

        if i < len(segments) - 1:
            await asyncio.sleep(0.5)

    return True
