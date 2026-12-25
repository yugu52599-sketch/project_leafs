"""Three trigger conditions for the QQ bot to respond.

1. @-mention  — someone @'d the bot directly.
2. Keyword    — message contains a character name (若叶睦, Mortis, etc.).
3. Reply chain — someone quoted/replied to a message the bot sent.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.bot.onebot_parser import ParsedMessage, contains_character_keyword


@dataclass
class TriggerResult:
    """Describes what triggered the bot (and whether it should respond)."""

    should_respond: bool
    reason: str  # human-readable log label, e.g. "mention", "keyword", "reply_chain"


def evaluate_triggers(
    parsed: ParsedMessage,
    sent_message_ids: set[str],
    *,
    trigger_mention: bool = True,
    trigger_keyword: bool = True,
    trigger_reply: bool = True,
    extra_keywords: list[str] | None = None,
) -> TriggerResult:
    """Check all enabled trigger conditions against a parsed message.

    Returns a ``TriggerResult``.  ``should_respond`` is True as soon as any
    enabled trigger fires.
    """
    # Strategy 1 — @-mention
    if trigger_mention and parsed.is_at_bot:
        return TriggerResult(should_respond=True, reason="mention")

    # Strategy 2 — character keyword (includes persona switch keywords)
    if trigger_keyword and contains_character_keyword(parsed.clean_text):
        return TriggerResult(should_respond=True, reason="keyword")
    if trigger_keyword and extra_keywords:
        lower = parsed.clean_text.lower()
        for kw in extra_keywords:
            if kw in lower:
                return TriggerResult(should_respond=True, reason="keyword")

    # Strategy 3 — reply chain (user replied to a bot message)
    if (
        trigger_reply
        and parsed.reply_target_id
        and parsed.reply_target_id in sent_message_ids
    ):
        return TriggerResult(should_respond=True, reason="reply_chain")

    return TriggerResult(should_respond=False, reason="none")
