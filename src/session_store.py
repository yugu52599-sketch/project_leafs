"""Crash-safe session history persistence (atomic JSON writes)."""

from __future__ import annotations

import json
import os
from pathlib import Path


class SessionStore:
    """Persist the live conversation turns so a crash never loses the session."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    def load(self) -> list[dict[str, str]]:
        if not self._path.exists():
            return []
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(data, list):
            return []
        out: list[dict[str, str]] = []
        for item in data:
            if isinstance(item, dict) and "role" in item and "content" in item:
                out.append({"role": str(item["role"]), "content": str(item["content"])})
        return out

    def _save(self, messages: list[dict[str, str]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_name(self._path.name + ".tmp")
        tmp.write_text(json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)

    def append_turn(self, user: str, assistant: str) -> None:
        messages = self.load()
        messages.append({"role": "user", "content": user})
        messages.append({"role": "assistant", "content": assistant})
        self._save(messages)

    def clear(self) -> None:
        self._save([])
