"""Pure helpers for the desktop app input parsing and auto-chat timing."""

from __future__ import annotations


def parse_input(text: str, settings) -> tuple[str, str]:
    """Parse console/stdin input.

    Agent tasks are no longer triggered by chat text or a ``/w`` prefix; the
    desktop app arms agent mode only when the user clicks the 「帮忙」 button,
    then treats the next input as the task. Ordinary text always goes to chat.
    """
    raw = (text or "").strip()
    low = raw.lower()
    if low in ("q", "quit"):
        return "quit", ""
    if low.startswith("t ") or low.startswith("text "):
        payload = raw.split(" ", 1)[1].strip()
        return "text", payload
    return "text", raw


def route_user_input(text: str, *, armed: bool, agent_enabled: bool) -> tuple[str, str]:
    """Route one text input.

    ``armed`` is set only by the desktop 「帮忙」 button. Chat text never triggers
    agent mode by itself; when armed, the next text becomes the agent task.
    """
    raw = (text or "").strip()
    if not raw:
        return "ignore", ""
    if armed and agent_enabled:
        # Keep muscle-memory /w working only inside an already-armed request.
        if raw.lower() == "/w" or raw.lower().startswith("/w "):
            raw = raw[2:].strip()
        if not raw:
            return "ignore", ""
        return "work", raw
    return "text", raw


def should_auto_selfchat(now: float, next_at: float | None, n_chars: int) -> bool:
    return next_at is not None and now >= next_at and n_chars >= 2
