"""Conversation memory — compress sessions into summaries, load on startup."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Optional


class MemoryEntry:
    def __init__(
        self,
        entry_id: str,
        date: str,
        summary: str,
        enabled: bool = True,
        group_id: str = "",
        group_name: str = "",
    ) -> None:
        self.id = entry_id
        self.date = date
        self.summary = summary
        self.enabled = enabled
        self.group_id = group_id
        self.group_name = group_name

    def preview(self) -> str:
        return self.summary[:60] + "…" if len(self.summary) > 60 else self.summary


class MemoryStore:
    """Persist and manage conversation summaries."""

    def __init__(self, file_path: Path) -> None:
        self._path = file_path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._entries: list[MemoryEntry] = []

    def _read_entries(self) -> list[MemoryEntry]:
        if not self._path.exists():
            return []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []
        if not isinstance(raw, list):
            print(f"[记忆] {self._path} 格式不对（应为 JSON 数组），已忽略。")
            return []
        entries: list[MemoryEntry] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            entries.append(
                MemoryEntry(
                    entry_id=str(item.get("id", "")),
                    date=str(item.get("date", "")),
                    summary=str(item.get("summary", "")),
                    enabled=bool(item.get("enabled", True)),
                    group_id=str(item.get("group_id", "")),
                    group_name=str(item.get("group_name", "")),
                )
            )
        return entries

    def load(self) -> None:
        self._entries = self._read_entries()

    def save(self) -> None:
        payload = [
            {
                "id": e.id,
                "date": e.date,
                "summary": e.summary,
                "enabled": e.enabled,
                "group_id": e.group_id,
                "group_name": e.group_name,
            }
            for e in self._entries
        ]
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        try:
            import os

            tmp = self._path.with_name(f"{self._path.name}.{os.getpid()}.tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            self._path.write_text(text, encoding="utf-8")

    def add(
        self,
        summary: str,
        group_id: str = "",
        group_name: str = "",
    ) -> MemoryEntry:
        # Reload first so edits made in another process (launcher/memory panel)
        # since this store was loaded are not overwritten.
        self._reload_preserving_unsaved()
        now = time.strftime("%Y-%m-%d %H:%M")
        # A plain timestamp collides when several groups are summarized in the
        # same second, which would make delete/toggle affect multiple entries.
        entry_id = time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
        entry = MemoryEntry(
            entry_id=entry_id,
            date=now,
            summary=summary,
            enabled=True,
            group_id=group_id,
            group_name=group_name,
        )
        self._entries.append(entry)
        self.save()
        return entry

    def _reload_preserving_unsaved(self) -> None:
        disc = self._read_entries()
        if disc:
            self._entries = disc

    def delete(self, entry_id: str) -> bool:
        self._reload_preserving_unsaved()
        before = len(self._entries)
        self._entries = [e for e in self._entries if e.id != entry_id]
        if len(self._entries) != before:
            self.save()
            return True
        return False

    def toggle(self, entry_id: str) -> bool:
        self._reload_preserving_unsaved()
        for e in self._entries:
            if e.id == entry_id:
                e.enabled = not e.enabled
                self.save()
                return True
        return False

    def update_summary(self, entry_id: str, new_summary: str) -> bool:
        self._reload_preserving_unsaved()
        for e in self._entries:
            if e.id == entry_id:
                e.summary = new_summary
                self.save()
                return True
        return False

    @property
    def entries(self) -> list[MemoryEntry]:
        return list(self._entries)

    def enabled_entries(self) -> list[MemoryEntry]:
        return [e for e in self._entries if e.enabled]

    def enabled_context(self, group_id: str | None = None) -> str:
        """Build the context string to inject into system prompt.

        When *group_id* is given, only entries for that group (plus legacy
        entries without a group) are included.  ``None`` returns everything.
        """
        active = self.enabled_entries()
        if group_id is not None:
            active = [e for e in active if not e.group_id or e.group_id == group_id]
        if not active:
            return ""
        lines = ["[对话记忆]", "以下是之前对话的摘要，请将这些信息融入你的角色认知中："]
        for e in active[-20:]:  # Max 20 entries to avoid blowing up context
            tag = ""
            if e.group_name:
                tag = f"[{e.group_name}] "
            elif e.group_id:
                tag = f"[群{e.group_id}] "
            lines.append(f"- ({e.date}) {tag}{e.summary}")
        return "\n".join(lines)


def generate_summary(chat_client, history_text: str) -> Optional[str]:
    """Ask the LLM to summarize a conversation session.

    Uses a neutral system prompt so the LLM acts as a summarizer,
    not in-character.
    """
    neutral_sp = "你是一个中立的对话记录员。你的任务是用第三人称客观总结对话内容。"
    prompt = (
        "请用2-4句中文客观总结以下对话。"
        "只描述事实：讨论了什么话题、用户表达了什么、角色回应了什么。"
        "用第三人称。禁止以任何角色的口吻写作。禁止输出对话或台词。"
        f"\n\n对话记录：\n{history_text}"
    )
    try:
        result = chat_client.reply(prompt, history=[], system_prompt=neutral_sp)
        return result.strip() if result else None
    except Exception:
        return None
