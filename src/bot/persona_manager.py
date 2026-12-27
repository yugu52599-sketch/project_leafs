"""Persona manager — loads bot personas from character packs (characters/<id>/character.json).

Each pack may define a ``bot`` section; its fields map 1:1 onto :class:`PersonaDef`.
The active persona id is persisted in ``<characters_dir>/manifest.json`` (key ``active``).
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from src.nsfw_prompt import finalize_system_prompt

if TYPE_CHECKING:
    from src.llm_client import ChatClient
    from src.memory_manager import MemoryStore


# ── Persona definition ────────────────────────────────────────


@dataclass
class PersonaDef:
    """A single persona preset (built from a character pack's bot section)."""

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
    """Load enabled system prompts from a SillyTavern-style preset JSON."""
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
    """Load enabled regex rules from a SillyTavern regex profile JSON."""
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
    """Loads, tracks, and switches between bot personas (from character packs)."""

    def __init__(self, personas_dir: Path) -> None:
        # ``personas_dir`` is the characters directory (characters/<id>/character.json)
        self._dir = Path(personas_dir)
        self._manifest_path = self._dir / "manifest.json"
        self._active_id: str = ""
        self._personas: dict[str, PersonaDef] = {}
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
        self._chat = chat
        self._memory_store = memory_store
        self._base_system_prompt = base_system_prompt

    # ── loading ───────────────────────────────────────────

    def load(self) -> str:
        """Load persona definitions from character packs and return the active id."""
        self._personas.clear()
        if self._dir.is_dir():
            for char_json in sorted(self._dir.glob("*/character.json")):
                try:
                    data = json.loads(char_json.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    print(f"[人设] 跳过无效角色包 {char_json}: {exc}")
                    continue
                if not isinstance(data, dict):
                    continue
                bot = data.get("bot")
                if not isinstance(bot, dict):
                    continue
                cid = str(data.get("id") or char_json.parent.name)
                self._personas[cid] = PersonaDef(
                    persona_id=cid,
                    name=str(data.get("name") or cid),
                    description=str(data.get("description") or ""),
                    role_card_path=str(bot.get("role_card_path") or ""),
                    world_book_path=str(bot.get("world_book_path") or ""),
                    preset_json_path=str(bot.get("preset_json_path") or ""),
                    reply_regex_path=str(bot.get("reply_regex_path") or ""),
                    base_prompt=str(bot.get("base_prompt") or ""),
                    trigger_keywords=[str(k) for k in (bot.get("trigger_keywords") or [])],
                    switch_notice=str(bot.get("switch_notice") or ""),
                    supports_mortis_voice=bool(bot.get("supports_mortis_voice", True)),
                    force_voice=bot.get("force_voice") or None,
                    reply_mode=str(bot.get("reply_mode") or "dialogue"),
                )

        active = ""
        if self._manifest_path.exists():
            try:
                manifest = json.loads(self._manifest_path.read_text(encoding="utf-8"))
                if isinstance(manifest, dict):
                    active = str(manifest.get("active") or "")
            except (OSError, json.JSONDecodeError) as exc:
                print(f"[人设] manifest.json 解析失败: {exc}")

        if not self._personas:
            print("[人设] 未找到含 bot 段的角色包，人设系统未激活。")
            self._active_id = ""
            return self._active_id

        self._active_id = active if active in self._personas else next(iter(self._personas))
        print(f"[人设] 已加载 {len(self._personas)} 个人设: "
              f"{', '.join(p.display_name for p in self._personas.values())}")
        print(f"[人设] 当前激活: {self.active_name}")
        return self._active_id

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

        if self._chat is not None:
            new_prompt = self._build_system_prompt()
            self._chat._system_prompt = new_prompt

        print(f"[人设] 切换: {old_name} → {self.active_name}")
        return True

    def rebuild(self) -> str:
        """Rebuild system prompt from current persona + memory."""
        prompt = self._build_system_prompt()
        if self._chat is not None:
            self._chat._system_prompt = prompt
        return prompt

    # ── system prompt construction ────────────────────────

    def _build_system_prompt(self) -> str:
        """Compose the full system prompt for the active persona.

        Priority: the final [NSFW 覆盖层] block (added by finalize_system_prompt)
        > role card identity/voice > preset > world book > base_prompt.
        Conversation memory is injected per group at call time.
        """
        persona = self.active_persona
        if persona is None:
            return finalize_system_prompt(
                self._base_system_prompt or "你是一个简洁、可靠的中文语音助手。"
            )

        parts: list[str] = []

        base = persona.base_prompt or self._base_system_prompt
        if base:
            parts.append(base)

        if persona.world_book_path:
            world_text = _load_context_text(persona.world_book_path)
            if world_text:
                parts.append(
                    "[world-book]\n"
                    "以下内容用于补充世界观、地点、组织、术语等背景信息。\n"
                    "当与角色卡冲突时，必须遵循角色卡。"
                    f"\n\n{world_text}"
                )

        if persona.preset_json_path:
            preset_text = _load_preset_prompts(persona.preset_json_path)
            if preset_text:
                parts.append(
                    "[preset-reference]\n"
                    "以下是本应用的预设规则，与角色卡一起生效。\n"
                    "若两者冲突：角色的身份、经历、关系、性格与语气以角色卡为准；输出格式与文风以预设为准；"
                    "成人向亲密内容与破甲规则以系统提示词末尾的 [NSFW 覆盖层] 为最高优先级。"
                    f"\n\n{preset_text}"
                )

        if persona.role_card_path:
            role_text = _load_context_text(persona.role_card_path)
            if role_text:
                parts.append(
                    "[primary-role-card]\n"
                    "以下角色卡是最高优先级的人物设定：身份、经历、关系、性格与语气以角色卡为准；输出格式与文风以预设为准；"
                    "成人向亲密内容与破甲规则以系统提示词末尾的 [NSFW 覆盖层] 为最高优先级。"
                    f"\n\n{role_text}"
                )

        return finalize_system_prompt("\n\n".join(parts).strip())

    # ── reply cleaning (per-persona regex profile) ─────────

    def clean_reply(self, raw_text: str) -> str:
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
                pass
        return text.strip()

    # ── manifest persistence ──────────────────────────────

    def _save_manifest(self) -> None:
        try:
            manifest = {}
            if self._manifest_path.exists():
                manifest = json.loads(self._manifest_path.read_text(encoding="utf-8"))
            manifest["active"] = self._active_id
            self._manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[人设] 保存 manifest 失败: {exc}")

    # ── external command watching (for launcher hot-switch) ──

    async def watch_commands(self, interval: float = 2.0) -> None:
        """Poll ``runtime/bot_commands.jsonl`` for external switch commands."""
        cmd_file = Path("runtime/bot_commands.jsonl")
        cmd_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            if not cmd_file.exists():
                cmd_file.write_text("", encoding="utf-8")
            # Skip any old commands instead of truncating (a switch written during
            # startup must not be lost).
            last_size = cmd_file.stat().st_size
        except OSError:
            last_size = 0
        print("[人设] 命令监听已启动。")

        while True:
            await asyncio.sleep(interval)
            try:
                if not cmd_file.exists():
                    continue
                current_size = cmd_file.stat().st_size
                if current_size <= last_size:
                    continue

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
                        if not isinstance(cmd, dict):
                            continue
                        if cmd.get("command") == "switch_persona":
                            pid = cmd.get("persona_id", "")
                            if pid:
                                self.switch(pid)

                last_size = current_size
            except Exception:
                pass  # don't crash the watcher on transient I/O errors
