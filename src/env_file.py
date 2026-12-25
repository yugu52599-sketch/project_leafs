"""Read/write .env while preserving comments and blank lines."""

from __future__ import annotations

import re
from pathlib import Path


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
        self._path.write_text("".join(self._lines), encoding="utf-8")
