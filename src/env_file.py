"""Read/write .env while preserving comments and blank lines."""

from __future__ import annotations

import os
import re
from pathlib import Path


def write_private(path: Path, text: str) -> None:
    """Atomically write *text* to *path* with owner-only permissions (0o600)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(tmp, flags, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except OSError:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)


class EnvFile:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lines: list[str] = []
        self._key_index: dict[str, int] = {}

    def load(self) -> dict[str, str]:
        raw: dict[str, str] = {}
        self._lines = []
        self._key_index = {}
        if not self._path.exists():
            return raw
        text = self._path.read_text(encoding="utf-8-sig")
        for i, line in enumerate(text.splitlines(keepends=True)):
            self._lines.append(line)
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", stripped)
            if not m:
                continue
            key = m.group(1)
            val = m.group(2).strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            raw[key] = val
            self._key_index[key] = i
        return raw

    def save(self, updates: dict[str, str]) -> None:
        for key, value in updates.items():
            new_line = f"{key}={value}\n"
            if key in self._key_index:
                self._lines[self._key_index[key]] = new_line
            else:
                if self._lines and not self._lines[-1].endswith("\n"):
                    self._lines.append("\n")
                self._lines.append(new_line)
                self._key_index[key] = len(self._lines) - 1
        write_private(self._path, "".join(self._lines))
