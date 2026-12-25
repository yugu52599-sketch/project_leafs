"""Persona manager — multi-persona support for the QQ bot.

Loads persona definitions from ``personas/``, tracks the active persona,
builds system prompts, and handles hot-switching at runtime.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.llm_client import ChatClient
    from src.memory_manager import MemoryStore


# ── Persona definition ────────────────────────────────────────


@dataclass
class PersonaDef:
    """A single persona preset."""

    persona_id: str
    name: str
    description: str = ""
    role_card_path: str = ""
    world_book_path: str = ""
    preset_json_path: str = ""
    reply_regex_path: str = ""
    base_prompt: str = ""
    trigger_keywords: list[str] = field(default_factory=list)
    switch_notice: str = ""
    supports_mortis_voice: bool = True
    force_voice: str | None = None  # "mortis" | "mutsumi" | None
    reply_mode: str = "dialogue"  # "dialogue" | "narration"

    @property
    def display_name(self) -> str:
        return self.name or self.persona_id


def _load_context_text(file_path: str) -> str:
    """Load role card / world book content from a JSON or plain text file."""
    if not file_path:
        return ""
    path = Path(file_path)
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.is_file():
        return ""
    raw = path.read_text(encoding="utf-8").strip()
    if path.suffix.lower() != ".json":
        return raw

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return raw

    if isinstance(payload, dict):
        if isinstance(payload.get("content"), str):
            return payload["content"].strip()
        if isinstance(payload.get("sections"), list):
            chunks: list[str] = []
            for item in payload["sections"]:
                if not isinstance(item, dict):
                    continue
                title = str(item.get("title", "")).strip()
                content = str(item.get("content", "")).strip()
                if not content:
                    continue
                if title:
                    chunks.append(f"{title}:\n{content}")
                else:
                    chunks.append(content)
            return "\n\n".join(chunks).strip()
    return raw


def _load_preset_prompts(file_path: str) -> str:
    """Load enabled system prompts from a SillyTavern-style preset JSON.

    Returns concatenated prompt text, or empty string on failure.
    """
    if not file_path:
        return ""
    path = Path(file_path)
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.is_file():
        return ""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ""

    prompts = payload.get("prompts", [])
    if not isinstance(prompts, list):
        return ""

    sections: list[str] = []
    for item in prompts:
        if not isinstance(item, dict):
            continue
        if not item.get("enabled", False):
            continue
        content = str(item.get("content", "")).strip()
        if not content:
            continue
        role = str(item.get("role", "system")).strip().lower()
        name = str(item.get("name", "")).strip()
        title = f"{role}:{name}" if name else role
        sections.append(f"[{title}]\n{content}")

    return "\n\n".join(sections).strip()


def _js_regex_to_python(js_pattern: str) -> tuple[str, int] | None:
    """Convert a JavaScript regex literal like ``/pattern/flags`` to (pattern, re_flags)."""
    if not js_pattern or not js_pattern.startswith("/"):
        return None
    # Find the last / that isn't escaped
    last_slash = -1
    i = len(js_pattern) - 1
    while i > 0:
        if js_pattern[i] == "/" and js_pattern[i - 1] != "\\":
            last_slash = i
            break
        i -= 1
    if last_slash <= 1:
        return None
    pattern = js_pattern[1:last_slash]
    flags_str = js_pattern[last_slash + 1:]
    flags = 0
    if "s" in flags_str:
        flags |= re.DOTALL
    if "m" in flags_str:
        flags |= re.MULTILINE
    if "i" in flags_str:
        flags |= re.IGNORECASE
    return pattern, flags


def _js_replace_to_python(js_replace: str) -> str:
    """Convert JS replacement string ``$1$2`` → Python ``\\1\\2``."""
    return re.sub(r"\$(\d+)", r"\\\1", js_replace)


def _load_regex_rules(file_path: str) -> list[tuple[str, str, int]]:
    """Load enabled regex rules from a SillyTavern regex profile JSON.

    Returns a list of (pattern, replacement, flags) tuples.
    """
    if not file_path:
        return []
    path = Path(file_path)
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.is_file():
        return []

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []

    # The profile wraps rules under a named key
    rules: list[tuple[str, str, int]] = []
    for group in payload.values():
        if not isinstance(group, dict):
            continue
        entries = group.get("regexEntries", [])
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if entry.get("disabled", False):
                continue
            find_regex = entry.get("findRegex", "")
            replace_str = entry.get("replaceString", "")
            if not find_regex:
                continue
            converted = _js_regex_to_python(find_regex)
            if converted is None:
                continue
            rules.append((converted[0], _js_replace_to_python(replace_str), converted[1]))

    return rules


# ── Persona Manager ───────────────────────────────────────────


class PersonaManager:
    """Loads, tracks, and switches between bot personas."""

    def __init__(self, personas_dir: Path) -> None:
        self._dir = personas_dir
        self._manifest_path = self._dir / "manifest.json"
        self._active_id: str = ""
        self._personas: dict[str, PersonaDef] = {}
        # Wired after construction
        self._chat: ChatClient | None = None
        self._memory_store: MemoryStore | None = None
        self._base_system_prompt: str = ""

    # ── wiring ────────────────────────────────────────────

    def wire(
        self,
        chat: ChatClient,
        memory_store: MemoryStore,
        base_system_prompt: str = "",
    ) -> None:
        """Connect to live bot components after construction."""
        self._chat = chat
        self._memory_store = memory_store
        self._base_system_prompt = base_system_prompt

    # ── loading ───────────────────────────────────────────

    def load(self) -> str:
        """Load manifest and all persona definitions.

        Returns the persona ID that should be active (from manifest).
        """
        if not self._manifest_path.exists():
            print("[人设] manifest.json 未找到，人设系统未激活。")
            return ""

        try:
            manifest = json.loads(self._manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            print(f"[人设] manifest.json 解析失败: {exc}")
            return ""

        self._personas.clear()
        for entry in manifest.get("personas", []):
            if not isinstance(entry, dict):
                continue
            pid = entry.get("id", "")
            if not pid:
                continue
            file_name = entry.get("file", f"{pid}.json")
            persona = self._load_persona_file(file_name)
            if persona is None:
                continue
            # Allow manifest to override name/description
            if entry.get("name"):
                persona.name = entry["name"]
            if entry.get("description"):
                persona.description = entry["description"]
            self._personas[pid] = persona

        self._active_id = manifest.get("active", "")
        if self._active_id not in self._personas and self._personas:
            self._active_id = next(iter(self._personas))

        print(f"[人设] 已加载 {len(self._personas)} 个人设: "
              f"{', '.join(p.display_name for p in self._personas.values())}")
        print(f"[人设] 当前激活: {self.active_name}")

        return self._active_id

    def _load_persona_file(self, file_name: str) -> PersonaDef | None:
        file_path = self._dir / file_name
        if not file_path.is_file():
            print(f"[人设] 文件不存在: {file_path}")
            return None

        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            print(f"[人设] {file_name} 解析失败: {exc}")
            return None

        return PersonaDef(
            persona_id=data.get("id", file_name.rsplit(".", 1)[0]),
            name=data.get("name", ""),
            description=data.get("description", ""),
            role_card_path=data.get("role_card_path", ""),
            world_book_path=data.get("world_book_path", ""),
            preset_json_path=data.get("preset_json_path", ""),
            reply_regex_path=data.get("reply_regex_path", ""),
            base_prompt=data.get("base_prompt", ""),
            trigger_keywords=data.get("trigger_keywords", []),
            switch_notice=data.get("switch_notice", ""),
            supports_mortis_voice=data.get("supports_mortis_voice", True),
            force_voice=data.get("force_voice") or None,
            reply_mode=data.get("reply_mode", "dialogue"),
        )

    # ── query ─────────────────────────────────────────────

    @property
    def active_id(self) -> str:
        return self._active_id

    @property
    def active_persona(self) -> PersonaDef | None:
        return self._personas.get(self._active_id)

    @property
    def active_name(self) -> str:
        p = self.active_persona
        return p.display_name if p else "(无)"

    @property
    def all_personas(self) -> dict[str, PersonaDef]:
        return dict(self._personas)

    # ── persona switching ─────────────────────────────────

    def switch(self, persona_id: str) -> bool:
        """Switch to a different persona. Returns True on success."""
        if persona_id not in self._personas:
            print(f"[人设] 未知人设: {persona_id}")
            return False
        if persona_id == self._active_id:
            print(f"[人设] 已经是当前人设: {self.active_name}")
            return False

        old_name = self.active_name
        self._active_id = persona_id
        self._save_manifest()

        # Rebuild and apply system prompt
        if self._chat is not None:
            new_prompt = self._build_system_prompt()
            self._chat._system_prompt = new_prompt

        print(f"[人设] 切换: {old_name} → {self.active_name}")
        return True

    def rebuild(self) -> str:
        """Rebuild system prompt from current persona + memory.
        Returns the composed prompt string.
        """
        prompt = self._build_system_prompt()
        if self._chat is not None:
            self._chat._system_prompt = prompt
        return prompt

    # ── system prompt construction ────────────────────────

    def _build_system_prompt(self) -> str:
        """Compose the full system prompt for the active persona.

        Priority: role card > preset > world book > base_prompt.
        Conversation memory is injected per group at call time (see
        ``message_handler._system_prompt_for_group``), not baked in here.
        """
        persona = self.active_persona
        if persona is None:
            return self._base_system_prompt or "你是一个简洁、可靠的中文语音助手。"

        parts: list[str] = []

        # Base prompt (lowest priority)
        base = persona.base_prompt or self._base_system_prompt
        if base:
            parts.append(base)

        # World book (supplementary)
        if persona.world_book_path:
            world_text = _load_context_text(persona.world_book_path)
            if world_text:
                parts.append(
                    "[world-book]\n"
                    "以下内容用于补充世界观、地点、组织、术语等背景信息。\n"
                    "当与角色卡冲突时，必须遵循角色卡。"
                    f"\n\n{world_text}"
                )

        # Preset JSON (SillyTavern-style prompt collection)
        if persona.preset_json_path:
            preset_text = _load_preset_prompts(persona.preset_json_path)
            if preset_text:
                parts.append(
                    "[preset-reference]\n"
                    "以下内容仅作辅助参考，不能覆盖角色卡中的身份、关系、语气和行为边界。\n"
                    "当与角色卡冲突时，必须忽略预设并遵循角色卡。"
                    f"\n\n{preset_text}"
                )

        # Role card (highest priority — added last so it dominates)
        if persona.role_card_path:
            role_text = _load_context_text(persona.role_card_path)
            if role_text:
                parts.append(
                    "[primary-role-card]\n"
                    "以下角色卡是最高优先级设定。任何与其冲突的预设/补充信息都必须忽略。"
                    f"\n\n{role_text}"
                )

        return "\n\n".join(parts).strip()

    # ── reply cleaning (per-persona regex profile) ─────────

    def clean_reply(self, raw_text: str) -> str:
        """Apply persona-specific regex cleaning to an LLM reply."""
        persona = self.active_persona
        if persona is None or not persona.reply_regex_path:
            return raw_text

        rules = _load_regex_rules(persona.reply_regex_path)
        if not rules:
            return raw_text

        text = raw_text
        for pattern, replacement, flags in rules:
            try:
                text = re.sub(pattern, replacement, text, flags=flags)
            except re.error:
                pass  # skip broken patterns
        return text.strip()

    # ── manifest persistence ──────────────────────────────

    def _save_manifest(self) -> None:
        """Write active persona back to manifest.json."""
        try:
            if self._manifest_path.exists():
                manifest = json.loads(
                    self._manifest_path.read_text(encoding="utf-8")
                )
            else:
                manifest = {}
            manifest["active"] = self._active_id
            self._manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[人设] 保存 manifest 失败: {exc}")

    # ── external command watching (for launcher hot-switch) ──

    async def watch_commands(self, interval: float = 2.0) -> None:
        """Poll ``runtime/bot_commands.jsonl`` for external switch commands.

        Runs as a background task alongside the WebSocket and processor loops.
        """
        cmd_file = Path("runtime/bot_commands.jsonl")
        # Flush stale commands from previous sessions
        cmd_file.parent.mkdir(parents=True, exist_ok=True)
        cmd_file.write_text("", encoding="utf-8")
        last_size = 0
        print("[人设] 命令监听已启动（已清空旧命令）。")

        while True:
            await asyncio.sleep(interval)
            try:
                if not cmd_file.exists():
                    continue
                current_size = cmd_file.stat().st_size
                if current_size <= last_size:
                    continue

                # Read new lines only
                with cmd_file.open("r", encoding="utf-8") as f:
                    f.seek(last_size)
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            cmd = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if cmd.get("command") == "switch_persona":
                            pid = cmd.get("persona_id", "")
                            if pid:
                                self.switch(pid)

                last_size = current_size
            except Exception:
                pass  # don't crash the watcher on transient I/O errors
