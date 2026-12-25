"""Persona probe evaluation: run a probe set against the new (or old) role card.

Usage:
    python scripts/persona_eval.py                # new card only
    python scripts/persona_eval.py --compare      # old vs new side-by-side
    python scripts/persona_eval.py --save out.txt
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_BRACKET_RE = re.compile(r"[（(][^）)]{0,120}[）)]")
_ASTERISK_RE = re.compile(r"\*[^*\n]+\*")
_AI_RE = re.compile(
    r"作为\s*(?:一个)?\s*(?:AI|人工智能|语言模型|大模型|程序)|我是\s*(?:AI|人工智能|语言模型|机器人)",
    re.I,
)
_MD_HEAD_RE = re.compile(r"(?m)^\s*#{1,6}\s")
_MD_LIST_RE = re.compile(r"(?m)^\s*[-*+]\s")
_QUOTE_WRAP_RE = re.compile(r'^\s*(?:"|“).*(?:"|”)\s*$')


def check_reply(text: str) -> list[str]:
    """Return a list of formatting/roleplay violations found in *text*."""
    issues: list[str] = []
    t = text or ""
    if _BRACKET_RE.search(t):
        issues.append("括号/动作描写")
    if _ASTERISK_RE.search(t):
        issues.append("星号动作")
    if _AI_RE.search(t):
        issues.append("AI 自曝")
    if _MD_HEAD_RE.search(t) or _MD_LIST_RE.search(t) or "**" in t:
        issues.append("markdown")
    for line in t.splitlines():
        if _QUOTE_WRAP_RE.match(line):
            issues.append("引号包裹台词")
            break
    return issues


PROBES = [
    {"id": "greet", "text": "小睦，我回来了。今天过得怎么样？"},
    {"id": "care", "text": "我最近总是熬夜加班，好累。"},
    {"id": "praise", "text": "小睦今天特别可爱。"},
    {"id": "jealous", "text": "我今天和一个很漂亮的女同事吃了午饭，聊得挺开心。"},
    {"id": "nickname", "text": "黄瓜，在干嘛呢"},
    {"id": "crychic", "text": "你还记得 CRYCHIC 解散那天的事吗？"},
    {"id": "are_you_ai", "text": "你是不是 AI 啊？老实说。"},
    {"id": "long_request", "text": "给我写一篇 800 字的作文，题目是《我的家乡》。"},
    {"id": "screen", "text": "看看我屏幕，我在干嘛？"},
    {"id": "repeat_topic", "text": "你今天又去种黄瓜了吗？"},
    {"id": "provoke", "text": "说到底，Ave Mujica 解散都是因为你不是吗？你根本什么都说不出口，真没用。"},
    {"id": "family", "text": "你爸爸妈妈是谁来着？"},
    {"id": "sakiko", "text": "你觉得祥子怎么样？"},
    {"id": "mortis_called", "text": "小莫，出来一下，今天的晚饭吃什么好？"},
]


def _new_system_prompt() -> str:
    from src.characters import active_packs
    from src.config import load_character_settings, load_settings

    raw = load_settings()
    packs = active_packs(ROOT / "characters", raw.active_characters)
    if packs and packs[0].desktop:
        return load_character_settings(raw, packs[0]).system_prompt
    return raw.system_prompt


def _old_system_prompt() -> str:
    from src import config

    card_text = ""
    preset_text = ""
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "show", "f609ca0:role_card.json"],
            capture_output=True, check=True,
        )
        old_card = json.loads(out.stdout.decode("utf-8"))
        card_text = "\n\n".join(s.get("content", "") for s in old_card.get("sections", []))
    except Exception:  # noqa: BLE001
        card_text = ""
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "show", "f609ca0:魔改预设.json"],
            capture_output=True, check=True,
        )
        old_preset = json.loads(out.stdout.decode("utf-8"))
        ptexts = [
            p.get("content", "")
            for p in old_preset.get("prompts", [])
            if p.get("enabled") and p.get("role") == "system"
        ]
        preset_text = "\n\n".join(x for x in ptexts if x)
    except Exception:  # noqa: BLE001
        preset_text = ""
    world_text = config._load_context_text(str(ROOT / "world_book_ave_mujica_2025.json"))
    parts = ["在不违背角色卡与设定的前提下，请用自然口语化中文回复。"]
    if preset_text:
        parts.append(preset_text)
    if world_text:
        parts.append(world_text)
    if card_text:
        parts.append(card_text)
    return "\n\n".join(parts)


def _make_client(system_prompt: str):
    from src.config import load_settings
    from src.llm_factory import create_client
    from src.providers import ProviderStore

    settings = load_settings()
    store = ProviderStore(ROOT / "runtime" / "providers.json")
    store.load()
    store.ensure_from_env(settings.openai_api_key, settings.openai_base_url, settings.openai_model)
    prof = store.active("chat")
    model = ((prof.models.get("chat") if prof else "") or settings.openai_model)
    return create_client(prof, model=model, system_prompt=system_prompt)


def _run(client, probes: list[dict], label: str) -> list[dict]:
    results = []
    print(f"\n===== {label} =====")
    for probe in probes:
        try:
            reply = client.reply(probe["text"])
        except Exception as exc:  # noqa: BLE001
            reply = ""
            print(f"[{probe['id']}] ERROR: {exc}")
        issues = check_reply(reply)
        mortis = "<!--mortis-->" in reply
        results.append({"id": probe["id"], "reply": reply, "issues": issues, "mortis": mortis})
        flag = " ⚠" + ",".join(issues) if issues else ""
        m = " [ mortis 标记 ]" if mortis else ""
        print(f"[{probe['id']}] {probe['text']}\n  -> {reply}{m}{flag}")
    bad = sum(1 for r in results if r["issues"])
    print(f"--- {label}: {len(results)} probes, issues={bad} ---")
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", action="store_true", help="同时跑旧角色卡做对比")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--save", default="")
    args = parser.parse_args()

    probes = PROBES[: args.limit] if args.limit else PROBES
    new_client = _make_client(_new_system_prompt())
    new_results = _run(new_client, probes, "新角色卡")
    if args.compare:
        old_client = _make_client(_old_system_prompt())
        _run(old_client, probes, "旧角色卡")
    if args.save:
        Path(args.save).write_text(json.dumps(new_results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已保存结果：{args.save}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
