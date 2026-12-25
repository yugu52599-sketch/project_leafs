"""Helpers to compose per-turn user prompts (awareness, screen attachment, self/peer notes)."""

from __future__ import annotations


def build_user_text(
    base_text: str,
    awareness_text: str,
    *,
    screen_attached: bool = False,
    self_and_peers: str = "",
) -> str:
    parts: list[str] = []
    base = (base_text or "").strip()
    if base:
        parts.append(base)
    if screen_attached:
        parts.append("[附：你当前的屏幕截图]\n请像亲眼看到一样结合截图自然回应，不必逐条复述。")
    if self_and_peers and self_and_peers.strip():
        parts.append(self_and_peers.strip())
    if awareness_text and awareness_text.strip():
        parts.append(awareness_text.strip())
    return "\n\n".join(parts)
