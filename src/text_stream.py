"""Streaming helpers: sentence splitting for TTS and stateful reply sanitizing."""

from __future__ import annotations

import re

_FIRST_PUNCT = set("，。！？!?…~～\n")
_END_PUNCT = set("。！？!?…\n")
_BLOCK_TAGS = {
    "think",
    "thinking",
    "analysis",
    "think_fox",
    "dream_after_thinking",
    "dream_after_format",
    "dream_summary",
    "dream_option",
    "dream_discuss",
    "dream_big_discuss",
}
_TAG_NAME_RE = re.compile(r"<\s*([a-zA-Z_][\w-]*)")


class SentenceSplitter:
    """Split streaming text into speakable chunks.

    First chunk: flush on punctuation once the buffer has >= 4 chars (e.g. "你好呀，"),
    or force at 30 chars. Later chunks: flush on sentence-end punctuation once >= 20
    chars, or force at 60 chars.
    """

    def __init__(self) -> None:
        self._buf = ""
        self._first = True

    def feed(self, chunk: str) -> list[str]:
        out: list[str] = []
        for ch in chunk or "":
            self._buf += ch
            if self._first:
                if (ch in _FIRST_PUNCT and len(self._buf) >= 4) or len(self._buf) >= 30:
                    out.append(self._buf)
                    self._buf = ""
                    self._first = False
            else:
                if (ch in _END_PUNCT and len(self._buf) >= 20) or len(self._buf) >= 60:
                    out.append(self._buf)
                    self._buf = ""
        return out

    def flush(self) -> list[str]:
        if not self._buf:
            return []
        out = [self._buf]
        self._buf = ""
        return out


class StreamSanitizer:
    """Progressively strip stage directions, tags, asterisk actions and speaker prefixes.

    Unclosed ``<...>``/parenthetical spans are force-flushed after 120 chars so a
    malformed reply never swallows the rest of the text.
    """

    _LIMIT = 120
    _BLOCK_LIMIT = 400

    def __init__(self) -> None:
        self._out: list[str] = []
        self._mode = "none"  # none | tag | block | paren | star
        self._buf: list[str] = []
        self._block_close = ""
        self._line_start = True
        self._prefix_buf = ""
        self._skip_space = False

    def _take(self) -> str:
        text = "".join(self._out)
        self._out.clear()
        return text

    def _feed_char(self, ch: str) -> None:
        if self._mode != "none":
            self._buf.append(ch)
            if self._mode == "tag":
                if ch == ">":
                    tag_text = "".join(self._buf)
                    self._buf = []
                    self._mode = "none"
                    if not tag_text.startswith("</"):
                        m = _TAG_NAME_RE.match(tag_text)
                        name = m.group(1).lower() if m else ""
                        if name in _BLOCK_TAGS:
                            self._mode = "block"
                            self._block_close = f"</{name}>"
                elif len(self._buf) >= self._LIMIT:
                    self._out.append("".join(self._buf))
                    self._buf = []
                    self._mode = "none"
                return
            if self._mode == "block":
                tail = self._block_close and "".join(self._buf[-len(self._block_close):]).lower()
                if tail and tail.endswith(self._block_close):
                    self._buf = []
                    self._mode = "none"
                elif len(self._buf) >= self._BLOCK_LIMIT:
                    self._out.append("".join(self._buf))
                    self._buf = []
                    self._mode = "none"
                return
            if self._mode == "paren":
                if ch in "）)":
                    self._buf = []
                    self._mode = "none"
                elif len(self._buf) >= self._LIMIT:
                    self._out.append("".join(self._buf))
                    self._buf = []
                    self._mode = "none"
                return
            if self._mode == "star":
                if ch == "*":
                    self._buf = []
                    self._mode = "none"
                elif len(self._buf) >= self._LIMIT:
                    self._out.append("".join(self._buf))
                    self._buf = []
                    self._mode = "none"
                return

        if self._skip_space:
            if ch in " \t":
                return
            self._skip_space = False

        if self._line_start:
            if ch == "\n":
                self._out.append(self._prefix_buf + ch)
                self._prefix_buf = ""
                return
            if ch in " \t":
                self._out.append(self._prefix_buf + ch)
                self._prefix_buf = ""
                self._line_start = False
                return
            if ch in ":：":
                if 1 <= len(self._prefix_buf) <= 12:
                    self._prefix_buf = ""
                    self._skip_space = True
                    self._line_start = False
                    return
                self._out.append(self._prefix_buf + ch)
                self._prefix_buf = ""
                self._line_start = False
                return
            if ch in "<（(*，。！？!?…~～" or len(self._prefix_buf) >= 12:
                # A speaker prefix cannot contain these / be this long: flush and
                # let the normal handler process this character.
                if self._prefix_buf:
                    self._out.append(self._prefix_buf)
                    self._prefix_buf = ""
                self._line_start = False
            else:
                self._prefix_buf += ch
                return

        if ch == "\n":
            self._out.append(ch)
            self._line_start = True
            self._prefix_buf = ""
            return
        if ch == "<":
            self._mode = "tag"
            self._buf = ["<"]
            return
        if ch in "（(":
            self._mode = "paren"
            self._buf = [ch]
            return
        if ch == "*":
            self._mode = "star"
            self._buf = ["*"]
            return
        self._out.append(ch)

    def feed(self, chunk: str) -> str:
        for ch in chunk or "":
            self._feed_char(ch)
        return self._take()

    def flush(self) -> str:
        if self._mode != "none" and self._buf:
            self._out.append("".join(self._buf))
            self._buf = []
            self._mode = "none"
        if self._line_start and self._prefix_buf:
            self._out.append(self._prefix_buf)
            self._prefix_buf = ""
        self._skip_space = False
        return self._take()
