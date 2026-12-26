"""Character packs: one folder per character under characters/<id>/character.json."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class VoiceConfig:
    id: str
    display_name: str = ""
    default: bool = False
    trigger_keywords: list[str] = field(default_factory=list)
    gpt_sovits: dict | None = None
    emotion_ref_dir: str | None = None
    rvc: dict | None = None


@dataclass
class CharacterPack:
    id: str
    name: str
    aliases: list[str] = field(default_factory=list)
    accent_color: str = "#5F7355"
    self_description: str = ""
    desktop: dict | None = None
    bot: dict | None = None
    agent: dict = field(default_factory=dict)
    root: Path | None = None


def load_characters(base_dir: Path) -> dict[str, CharacterPack]:
    base_dir = Path(base_dir)
    packs: dict[str, CharacterPack] = {}
    if not base_dir.is_dir():
        return packs
    for path in sorted(base_dir.glob("*/character.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[角色] 跳过无效角色包 {path}: {exc}")
            continue
        if not isinstance(data, dict):
            continue
        cid = str(data.get("id", "")).strip()
        if not cid or cid != path.parent.name:
            print(f"[角色] 跳过 id 与目录不匹配的角色包: {path}")
            continue
        raw_aliases = data.get("aliases")
        aliases = [str(a) for a in raw_aliases] if isinstance(raw_aliases, list) else []
        raw_agent = data.get("agent")
        agent = dict(raw_agent) if isinstance(raw_agent, dict) else {}
        packs[cid] = CharacterPack(
            id=cid,
            name=str(data.get("name") or cid),
            aliases=aliases,
            accent_color=str(data.get("accent_color") or "#5F7355"),
            self_description=str(data.get("self_description") or ""),
            desktop=data.get("desktop") if isinstance(data.get("desktop"), dict) else None,
            bot=data.get("bot") if isinstance(data.get("bot"), dict) else None,
            agent=agent,
            root=path.parent,
        )
    return packs


def active_packs(base_dir: Path, ids: list[str]) -> list[CharacterPack]:
    all_packs = load_characters(base_dir)
    out: list[CharacterPack] = []
    seen: set[str] = set()
    for cid in ids or []:
        if cid in seen:
            continue
        seen.add(cid)
        pack = all_packs.get(cid)
        if pack is None:
            print(f"[角色] 找不到角色包: {cid}（已跳过）")
            continue
        out.append(pack)
    return out


def voice_configs(pack: CharacterPack) -> list[VoiceConfig]:
    if not pack.desktop:
        return []
    raw = pack.desktop.get("voices") or []
    out: list[VoiceConfig] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        out.append(
            VoiceConfig(
                id=str(item["id"]),
                display_name=str(item.get("display_name") or item["id"]),
                default=bool(item.get("default", False)),
                trigger_keywords=[str(k) for k in (item.get("trigger_keywords") or [])],
                gpt_sovits=item.get("gpt_sovits") if isinstance(item.get("gpt_sovits"), dict) else None,
                emotion_ref_dir=item.get("emotion_ref_dir"),
                rvc=item.get("rvc") if isinstance(item.get("rvc"), dict) else None,
            )
        )
    return out


def build_self_recognition(chars: list[CharacterPack], self_id: str | None = None) -> str:
    """Describe who's on screen from the perspective of ``self_id`` (default: first/primary)."""
    if not chars:
        return ""
    parts: list[str] = []
    for i, pack in enumerate(chars):
        desc = pack.self_description or pack.name
        is_self = pack.id == self_id if self_id else i == 0
        if is_self:
            parts.append(f"屏幕上出现的{desc}是你自己（{pack.name}）")
        else:
            parts.append(f"{desc}是{pack.name}，你的同伴")
    return "；".join(parts) + "。"


def voice_keyword_map(packs: list[CharacterPack]) -> dict[str, list[str]]:
    """Map voice id -> trigger keywords across active character packs."""
    out: dict[str, list[str]] = {}
    for pack in packs:
        for voice in voice_configs(pack):
            if voice.trigger_keywords:
                out.setdefault(voice.id, []).extend(
                    k for k in voice.trigger_keywords if k not in out.get(voice.id, [])
                )
    return out


def memory_path(runtime_dir: Path, char_id: str) -> Path:
    return Path(runtime_dir) / "memories" / f"{char_id}.json"
