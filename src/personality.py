"""Shared dual-personality (睦 / Mortis) logic used by both the desktop app and QQ bot.

Extracted from src/app.py to avoid duplication.
"""

import re

# ── Mortis marker ──────────────────────────────────────────────

MORTIS_MARKER = "<!--mortis-->"

# ── Personality trigger keywords ───────────────────────────────

MORTIS_KEYWORDS = [
    # direct address
    "mortis", "小莫", "墨提斯", "莫提斯", "莫姐", "莫莫",
    # switch commands
    "换莫", "切莫", "叫莫", "让莫", "喊莫", "找莫", "莫出来", "莫来",
    "换她", "切她", "让另一个", "换人格", "切人格",
    "叫墨", "让墨", "墨出来", "墨来",
    # mortis-related
    "人偶", "莫提", "morti",
]

MUTSUMI_KEYWORDS = [
    # direct address
    "小睦", "若叶睦", "睦头", "mutsumi", "木子米", "睦睦", "睦酱", "むつみ",
    # switch/recall commands
    "换睦", "切睦", "叫睦", "让睦", "喊睦", "找睦", "切回睦", "换回睦",
    "睦回来", "回来吧睦", "让睦回来",
    "切回来", "换回来", "切回去", "换回去",
    # mutsumi-related
    "黄瓜", "园丁", "吉他手", "みずほ", "mizuho",
]


def detect_voice_request(
    user_text: str, keywords_by_voice: dict[str, list[str]] | None = None
) -> str | None:
    """Check if user input requests a specific personality voice.

    Returns the voice id ('mortis', 'mutsumi', ...) or None (keep current).
    Without *keywords_by_voice* the legacy hard-coded tables are used.
    """
    lower = user_text.lower()
    if keywords_by_voice is None:
        keywords_by_voice = {"mortis": MORTIS_KEYWORDS, "mutsumi": MUTSUMI_KEYWORDS}
    order = ["mortis", "mutsumi"] + [
        k for k in keywords_by_voice if k not in ("mortis", "mutsumi")
    ]
    for voice_id in order:
        for kw in keywords_by_voice.get(voice_id) or []:
            if kw and kw.lower() in lower:
                return voice_id
    return None


def detect_persona_switch(
    text: str,
    trigger_keywords_by_id: dict[str, list[str]],
    active_id: str,
) -> str | None:
    """Check if user input contains a persona switch command.

    Returns the target persona_id, or None.
    Persona switch keywords are checked BEFORE voice keywords,
    so persona switching takes priority over voice switching.
    """
    lower = text.lower()
    for persona_id, keywords in trigger_keywords_by_id.items():
        if persona_id == active_id:
            continue  # skip current persona
        for kw in keywords:
            if kw in lower:
                return persona_id
    return None


def persona_allows_voice_switch(
    supports_mortis: bool,
    force_voice: str | None,
) -> bool:
    """Return True if voice switching (Mortis/Mutsumi) should be allowed."""
    if force_voice:
        return False  # persona locks the voice
    if not supports_mortis:
        return False
    return True


def inject_mortis_instruction(user_text: str) -> str:
    """Append a hidden instruction to trigger Mortis personality."""
    return (
        f"{user_text}\n\n"
        f"[系统指令：请以 Mortis 人格回复这条消息。Mortis 说话锋利、直接、不犹豫、不用省略号。]"
    )


def detect_mortis_prefix(buffer: str) -> str:
    """Classify a stream prefix against the Mortis marker.

    Returns "match" (starts with the marker), "possible" (still could become it),
    or "no".
    """
    stripped = (buffer or "").lstrip()
    if not stripped:
        return "possible"
    if stripped.startswith(MORTIS_MARKER):
        return "match"
    if MORTIS_MARKER.startswith(stripped):
        return "possible"
    return "no"


def strip_mortis_prefix(text: str) -> tuple[bool, str]:
    """If *text* starts with the Mortis marker, strip it and return (True, rest)."""
    stripped = (text or "").lstrip()
    if stripped.startswith(MORTIS_MARKER):
        return True, stripped[len(MORTIS_MARKER):].lstrip()
    return False, text or ""


def strip_mortis_marker(text: str) -> tuple[str, bool]:
    """Detect and remove Mortis marker from reply text.
    Returns (cleaned_text, is_mortis).
    """
    is_mortis = MORTIS_MARKER in text
    cleaned = text.replace(MORTIS_MARKER, "").strip()
    return cleaned, is_mortis


# ── Reply extraction / cleaning ───────────────────────────────

def clean_text_fragment(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def strip_stage_directions(text: str) -> str:
    text = re.sub(r"(?m)^\s*[（(][^（）()\n]{0,120}[）)]\s*$", "", text)
    previous = None
    while text != previous:
        previous = text
        text = re.sub(r"\s*[（(][^（）()\n]{0,120}[）)]\s*", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_dialogue_only(text: str) -> str:
    snippets: list[str] = []
    seen: set[str] = set()

    def add_snippet(raw: str) -> None:
        cleaned = clean_text_fragment(raw)
        if not cleaned:
            return
        if cleaned in seen:
            return
        seen.add(cleaned)
        snippets.append(cleaned)

    for pattern in (r"“([^”]+)”", r"「([^」]+)」", r"『([^』]+)』", r"\"([^\"]+)\""):
        for match in re.finditer(pattern, text):
            add_snippet(match.group(1))

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        speaker_match = re.match(r"^[^\s:：]{1,12}\s*[:：]\s*(.+)$", stripped)
        if speaker_match:
            add_snippet(speaker_match.group(1))

    return "\n".join(snippets).strip()


def extract_tag_content(text: str, tag: str) -> str:
    match = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", text, flags=re.S | re.I)
    if not match:
        return ""
    return match.group(1).strip()


def extract_all_tag_contents(text: str, tag: str) -> str:
    matches = re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", text, flags=re.S | re.I)
    parts = [part.strip() for part in matches if part and part.strip()]
    return "\n".join(parts).strip()


def extract_visible_reply(raw_text: str, *, dialogue_only: bool = True) -> str:
    """Extract the clean, display-ready text from an LLM reply.

    ``dialogue_only`` keeps the legacy behaviour of returning just the quoted
    dialogue. Narration personas (storytellers) pass ``False`` so their prose
    is not discarded whenever the scene contains a quote.
    """
    text = raw_text.strip()

    # Drop SillyTavern-style auxiliary sections before anything else — status
    # bars, options, summaries and hidden notes must never reach the group.
    for tag in (
        "dream_after_format",
        "dream_after_thinking",
        "dream_summary",
        "dream_option",
        "dream_discuss",
        "dream_big_discuss",
        "thinking",
        "think",
        "think_fox",
        "analysis",
    ):
        text = re.sub(
            rf"<{tag}\b[^>]*>.*?</{tag}\b[^>]*>",
            "",
            text,
            flags=re.S | re.I,
        )

    # If upstream prompts ask for XML envelopes, only keep the real body section.
    dream_body = extract_tag_content(text, "dream_body")
    if dream_body:
        text = dream_body
    else:
        paragraph_block = extract_all_tag_contents(text, "paragraph")
        if paragraph_block:
            text = paragraph_block

    # Remove common "thinking" and analysis blocks.
    text = re.sub(
        r"<(thinking|think|dream_after_thinking|analysis)>.*?</\1>",
        "",
        text,
        flags=re.S | re.I,
    )
    if text.lower().startswith("thinking"):
        if "\n\n" in text:
            text = text.split("\n\n", 1)[1]
        else:
            text = re.sub(r"^thinking[:：]?", "", text, flags=re.I).strip()

    text = re.sub(r"<[^>]+>", "", text)
    text = strip_stage_directions(text)
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        lower = stripped.lower()
        if (
            lower.startswith("thinking")
            or "思考摘要" in stripped
            or lower.startswith("analysis")
        ):
            continue
        lines.append(stripped)
    visible = "\n".join(lines).strip()
    if not dialogue_only:
        return visible
    dialogue_text = extract_dialogue_only(visible)
    return dialogue_text or visible
