"""OneBot v11 event parsing — CQ-code stripping, reply-chain extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


# ── CQ code helpers ────────────────────────────────────────────

_CQ_RE = re.compile(r"\[CQ:[^\]]+\]")


def strip_cq_codes(text: str) -> str:
    """Remove all CQ codes like ``[CQ:at,qq=xxx]``, ``[CQ:image,...]`` etc."""
    return _CQ_RE.sub("", text).strip()


def extract_cq_reply_target(event: dict) -> str | None:
    """If the event's first message segment is a ``[CQ:reply,...]``,
    return the replied message id. Otherwise return None.
    """
    message = event.get("message")
    if not isinstance(message, list) or not message:
        return None
    first = message[0]
    if not isinstance(first, dict):
        return None
    if first.get("type") != "reply":
        return None
    data = first.get("data") or {}
    return str(data.get("id", ""))


# ── Parsed event ───────────────────────────────────────────────


@dataclass
class ParsedMessage:
    """Clean representation of a parsed incoming group message."""

    group_id: str
    group_name: str
    user_id: str
    user_nickname: str
    user_card: str  # 群名片, empty string if not set
    raw_message: str
    clean_text: str  # plain text with all CQ codes stripped
    is_at_bot: bool
    reply_target_id: str  # non-empty if user replied to a specific message
    timestamp: int

    # fields set after parsing (not from the event itself)
    message_id: str = ""  # set from event.message_id by caller
    # image sources (URLs / local paths) attached to this message
    image_urls: list[str] = field(default_factory=list)

    @property
    def display_name(self) -> str:
        """Best-effort display name for this user."""
        return self.user_card or self.user_nickname


# ── Character trigger keywords (separate from personality-switch keywords) ──

_CHARACTER_KEYWORDS = [
    "若叶睦", "睦头", "小睦", "睦睦", "睦酱",
    "mortis", "小莫", "莫莫", "莫姐", "墨提斯", "莫提斯",
    "mutsumi", "木子米",
    "黄瓜", "人偶",
]


def contains_character_keyword(text: str) -> bool:
    """Check whether *text* contains any character-related keyword."""
    lower = text.lower()
    return any(kw in lower for kw in _CHARACTER_KEYWORDS)


# ── Main parser ────────────────────────────────────────────────


def parse_message(
    event: dict,
    self_id: str,
    group_name_cache: dict[str, str],
    sent_message_ids: set[str],
) -> ParsedMessage | None:
    """Parse a OneBot v11 group message event into a ``ParsedMessage``.

    Parameters
    ----------
    event:
        Raw OneBot event dict.
    self_id:
        Bot's own QQ number (as string).
    group_name_cache:
        Mutable dict ``group_id -> group_name``.  Populated lazily.
    sent_message_ids:
        Set of message IDs that the bot has sent.  Used to detect
        reply-chain triggers.

    Returns
    -------
    ParsedMessage or None if the event is malformed.
    """
    group_id = str(event.get("group_id", ""))
    user_id = str(event.get("user_id", ""))
    sender = event.get("sender") or {}

    raw_message = str(event.get("raw_message", ""))
    message_segments = event.get("message") or []

    nick = str(sender.get("nickname", user_id))
    card = str(sender.get("card", ""))
    display = card or nick

    # Cache group name (lazy — caller fills in via API when unknown)
    group_name = group_name_cache.get(group_id, f"群{group_id}")

    # Detect @-mention
    at_segments = [
        seg
        for seg in message_segments
        if isinstance(seg, dict) and seg.get("type") == "at"
    ]
    is_at_bot = any(
        str(seg.get("data", {}).get("qq", "")) == self_id for seg in at_segments
    )

    # Detect reply chain: first segment is [CQ:reply] and target is a bot message
    reply_target = extract_cq_reply_target(event)
    is_reply_to_bot = reply_target in sent_message_ids if reply_target else False

    # Collect image segments (url > path > file — NapCat usually provides url)
    image_sources: list[str] = []
    for seg in message_segments:
        if not isinstance(seg, dict) or seg.get("type") != "image":
            continue
        data = seg.get("data") or {}
        src = str(
            data.get("url") or data.get("path") or data.get("file") or ""
        ).strip()
        if src:
            image_sources.append(src)

    # Strip CQ codes to get clean text
    clean = strip_cq_codes(raw_message)

    # Also strip @bot mentions in text form (usually CQ covers it, but raw_message
    # may have literal "@bot_name" text as well)
    clean = re.sub(r"@\S+\s*", "", clean).strip()

    # Empty after stripping and no image? Skip.
    if not clean and not is_at_bot and not image_sources:
        return None

    return ParsedMessage(
        group_id=group_id,
        group_name=group_name,
        user_id=user_id,
        user_nickname=nick,
        user_card=card,
        raw_message=raw_message,
        clean_text=clean,
        is_at_bot=is_at_bot,
        reply_target_id=reply_target or "",
        timestamp=int(event.get("time", 0)),
        message_id=str(event.get("message_id", "")),
        image_urls=image_sources,
    )
