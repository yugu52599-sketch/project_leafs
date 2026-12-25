"""Pure helpers for the desktop app input parsing and auto-chat timing."""

from __future__ import annotations


def parse_work_prefix(text: str) -> tuple[bool, str]:
    raw = (text or "").strip()
    if raw.lower().startswith("/w "):
        task = raw[3:].strip()
        if task:
            return True, task
    return False, raw


def parse_input(text: str, settings) -> tuple[str, str]:
    raw = (text or "").strip()
    low = raw.lower()
    if low in ("q", "quit"):
        return "quit", ""
    is_work, task = parse_work_prefix(raw)
    if is_work:
        return "work", task
    if low.startswith("t ") or low.startswith("text "):
        payload = raw.split(" ", 1)[1].strip()
        return "text", payload
    return "text", raw


def should_auto_selfchat(now: float, next_at: float | None, n_chars: int) -> bool:
    return next_at is not None and now >= next_at and n_chars >= 2
