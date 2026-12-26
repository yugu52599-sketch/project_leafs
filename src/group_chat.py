"""Human-like multi-character group chat: shared transcript, routing, [PASS] chimes, self-chat."""

from __future__ import annotations

import json
import random
import re
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from src.characters import CharacterPack, voice_configs


@dataclass
class TranscriptEntry:
    speaker: str
    text: str
    ts: float


class Transcript:
    def __init__(self, max_entries: int = 40, names: dict[str, str] | None = None) -> None:
        self._entries: deque[TranscriptEntry] = deque(maxlen=max(2, int(max_entries)))
        self.names: dict[str, str] = {"user": "用户"}
        if names:
            self.names.update(names)

    def ensure_names(self, mapping: dict[str, str]) -> None:
        for k, v in mapping.items():
            self.names.setdefault(k, v)

    def append(self, speaker: str, text: str, ts: float | None = None) -> None:
        text = (text or "").strip()
        if not text:
            return
        self._entries.append(TranscriptEntry(speaker=speaker, text=text, ts=ts if ts is not None else time.time()))

    def recent(self, limit: int) -> list[TranscriptEntry]:
        entries = list(self._entries)
        return entries[-limit:] if limit > 0 else []

    def render(self, limit: int = 20) -> str:
        lines = []
        for e in self.recent(limit):
            name = self.names.get(e.speaker, e.speaker)
            lines.append(f"[{name}]: {e.text}")
        return "\n".join(lines)

    def clear(self) -> None:
        self._entries.clear()


def route_user_message(text: str, chars: list[CharacterPack]) -> str:
    if not chars:
        return ""
    lower = (text or "").lower()
    best_len = 0
    best_id: str | None = None
    for c in chars:
        kws = list(c.aliases)
        for v in voice_configs(c):
            kws.extend(v.trigger_keywords)
        for kw in kws:
            k = (kw or "").lower()
            if k and k in lower and len(k) > best_len:
                best_len = len(k)
                best_id = c.id
    return best_id or chars[0].id


def is_pass_reply(text: str) -> bool:
    t = re.sub(r"[\[\]\(\)（）「」【】\"'“”]", "", text or "").strip()
    t = t.strip("。.!！?？~～… ").upper()
    return t == "PASS"


def has_other_speaker_line(text: str, self_name: str, others: list[str]) -> str:
    prefixes = []
    for o in others:
        if o:
            prefixes.append(f"[{o}]:")
            prefixes.append(f"[{o}]：")
    kept = []
    for line in (text or "").splitlines():
        stripped = line.lstrip()
        if any(stripped.startswith(p) for p in prefixes):
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def is_self_chat_trigger(text: str, keywords: list[str]) -> bool:
    lower = (text or "").lower()
    return any(k and k.lower() in lower for k in keywords or [])


# 群聊提示词（「她们聊聊」/接话的指令）放在 prompts/group_chat.json，方便手动查看与修改。
PROMPTS_PATH = Path(__file__).resolve().parent.parent / "prompts" / "group_chat.json"

DEFAULT_GROUP_CHAT_PROMPTS: dict = {
    "note": (
        "「她们聊聊」与群聊接话时发给模型的系统指令，位于 prompts/group_chat.json，"
        "可直接手动修改本文件，保存后重启桌面版生效。"
        "占位符：{name} = 上一位发言的角色名，{hint} = 从 followup_hints 里轮换出来的一条提示。"
        "只有 {name} / {hint} 会被替换；其他花括号原样保留。"
    ),
    "opener": (
        "你是这次闲聊的开场者。像平常女朋友之间聊天那样，随手开启一个自然的话题："
        "可以聊你自己最近的小事、练习或演出的片段、学校、吃的，"
        "也可以直接对身边的用户说话、从关于他的一件小事或念头开始"
        "（用户就坐在你们身边，你们都是他的恋人；称呼他要像当面见到一样用「你」或你平时对他的称呼，"
        "例如哥哥、亲爱的，不要用「他」）。简短口语，直接一个话题就好。"
        "不要分析他的电脑屏幕。只输出你自己的台词，不要替别人说话。"
    ),
    "followup": (
        "这是你们之间的自然闲聊，上一条是{name}说的。像平时朋友聊天一样，用你自己的角色语气自然接一句：{hint}。"
        "用户就在你们身边，你们是当着他的面在聊天，他也是你们共同的恋人（赛博女友／妻子）；"
        "聊天时要把他放在心上、很自然地把他带进对话，称呼他要像当面见到一样用「你」或你平时对他的称呼"
        "（例如哥哥、亲爱的），不要用「他」。"
        "不要只补充上一位说的话，不要重复前面说过的意思；同一个话题最多来回两句，"
        "别揪着一个话题不放，该换就换个新话题或新角度。不要分析他的电脑屏幕内容。"
        "不想说就只回复 [PASS]。只输出你自己的台词，不要替别人说话。"
    ),
    "followup_hints": [
        "关心一下就在身边的用户：问问他今天累不累、有没有好好吃饭睡觉，或者说说他哪个小习惯让你觉得可爱",
        "像两个都爱着他的女朋友那样闲聊，自然地把话递给他：可以小小吃醋、比一比谁更想他，直接对着他说「你」",
        "可以说一件你自己最近的小事，再很自然地转头跟他说话、问问他怎么看",
        "可以商量怎么对他好、想给他什么小惊喜，或者当面吐槽他某个让人操心的小毛病",
        "换个新鲜话题：关于他的、或者你们自己的都行，别在刚才那个话题上打转了；提到他时当面叫「你」",
    ],
    "addressed": (
        "上一条是{name}说的，她是在问你、等你回应。请先直接回答或回应她，再自然展开；"
        "用户就在旁边，提到他时像当面见到一样称呼「你」。"
    ),
    "glance": (
        "【这次可以瞟一眼用户】这一轮可以顺带看一眼身边的用户此刻在做什么，"
        "像不经意瞥到一样顺口关心或调侃他一句（当面称呼「你」），别细究屏幕上的东西。"
    ),
    "chime": (
        "上一条是{name}说的。可以像真人一样自然接一句，也可以说说你自己的看法或联想到的事；"
        "不想说就只回复 [PASS]。只输出你自己的台词，不要替别人说话，不要分析或复述用户的屏幕内容。"
    ),
}


def load_group_chat_prompts(path: Path | None = None) -> dict:
    """读取 prompts/group_chat.json（可手动编辑）；缺失或损坏时退回内置默认值。"""
    prompts = dict(DEFAULT_GROUP_CHAT_PROMPTS)
    prompts["followup_hints"] = list(DEFAULT_GROUP_CHAT_PROMPTS["followup_hints"])
    p = Path(path) if path is not None else PROMPTS_PATH
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return prompts
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[群聊] 提示词文件读取失败（{p}）：{exc}；使用内置默认提示词。")
        return prompts
    if not isinstance(raw, dict):
        print(f"[群聊] 提示词文件格式不对（{p}）：应为 JSON 对象；使用内置默认提示词。")
        return prompts
    for key in ("note", "opener", "followup", "addressed", "glance", "chime"):
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            prompts[key] = val.strip()
    hints = raw.get("followup_hints")
    if isinstance(hints, list):
        cleaned = [str(h).strip() for h in hints if str(h).strip()]
        if cleaned:
            prompts["followup_hints"] = cleaned
    return prompts


# 自聊时偶尔插入的「瞟一眼用户」标记：orchestrator 生成指令时带上它，
# app.reply_fn 看到这个标记才把屏幕感知注入这一轮，避免每句都在分析屏幕。
GLANCE_MARKER = "【这次可以瞟一眼用户】"

_QUESTION_TAIL = re.compile(r"(吗|呢|嘛|么)[。.!！~～…\s]*$")
_QUESTION_WORDS = (
    "是不是", "好不好", "怎么样", "你觉得", "你怎么看", "你说呢",
    "对不对", "有没有", "要不要", "会不会", "喜不喜欢",
)


def _is_question(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if "?" in t or "？" in t:
        return True
    if _QUESTION_TAIL.search(t):
        return True
    return any(k in t for k in _QUESTION_WORDS)


def find_addressed(text: str, speaker_id: str, chars: list[CharacterPack]) -> str | None:
    """如果 ``text`` 是在向另一位角色提问（「祥子，你觉得呢？」「小祥你呢」「问问若麦」），
    返回被问角色的 id；不然返回 None。用来让被问的人先回答，别被别人抢话。
    """
    t = (text or "").strip()
    if not t or len(chars) < 2 or not _is_question(t):
        return None
    names: list[tuple[str, str]] = []
    for c in chars:
        if c.id == speaker_id:
            continue
        for n in [c.name, *c.aliases]:
            n = (n or "").strip()
            if n:
                names.append((n, c.id))
    names.sort(key=lambda x: len(x[0]), reverse=True)
    lower = t.lower()
    used = [False] * len(t)
    hits: list[tuple[int, int, str]] = []
    for n, cid in names:
        nl = n.lower()
        start = 0
        while True:
            i = lower.find(nl, start)
            if i < 0:
                break
            if not any(used[i:i + len(nl)]):
                for k in range(i, i + len(nl)):
                    used[k] = True
                hits.append((i, i + len(nl), cid))
            start = i + len(nl)
    if not hits:
        return None
    hits.sort()
    for s, e, cid in hits:
        after = t[e:e + 1]
        before = t[:s]
        clause_start = (not before) or (before[-1] in "，,、。！!？?\n ")
        # 「祥子你觉得呢」「那祥子你怎么看」
        if after in ("你", "您"):
            return cid
        # 「祥子，你觉得呢？」「小祥——你呢」或句末单喊名字
        if clause_start and (
            after in ("，", ",", "、", "：", ":", "！", "!", "—", "…", "呢", "吗")
            or t[e:].strip() == ""
        ):
            return cid
        # 「祥子觉得呢？」「祥子怎么看？」
        if clause_start and t[e:].lstrip().startswith(("觉得", "怎么看", "你说")):
            return cid
        # 「我想问问祥子」「请问若麦」「问一下海铃」
        head = before.rstrip()
        if any(head.endswith(p) for p in ("问问", "问一下", "问下", "请问", "问问看", "叫", "喊")):
            return cid
    return None


def question_listener(text: str, listener_id: str | None, speaker_id: str) -> str | None:
    """没点名、但明显在对着上一位说话（问题里带「你」）时，返回上一位的 id。"""
    if not listener_id or listener_id == speaker_id:
        return None
    t = (text or "").strip()
    if not t or "你" not in t or not _is_question(t):
        return None
    return listener_id


class GroupChatOrchestrator:
    # 她们闲聊时，每一轮「瞟一眼用户在干嘛」的概率（中间线：偶尔提，不刷屏）。
    _DEFAULT_GLANCE_PROBABILITY = 0.3

    def __init__(
        self,
        chars: list[CharacterPack],
        transcript: Transcript,
        reply_fn,
        speak_fn,
        *,
        chime_probability: float = 0.35,
        max_chain: int = 2,
        max_rounds: int = 6,
        turn_gap: float = 0.0,
        glance_probability: float = _DEFAULT_GLANCE_PROBABILITY,
        prompts_path: Path | None = None,
        rng=random.random,
        sleep=time.sleep,
    ) -> None:
        self._chars = list(chars)
        self._by_id = {c.id: c for c in self._chars}
        self._transcript = transcript
        self._transcript.ensure_names({c.id: c.name for c in self._chars})
        self._reply_fn = reply_fn
        self._speak_fn = speak_fn
        self._chime_probability = float(chime_probability)
        self._max_chain = max(0, int(max_chain))
        self._max_rounds = max(1, int(max_rounds))
        self._turn_gap = max(0.0, float(turn_gap))
        self._glance_probability = max(0.0, min(1.0, float(glance_probability)))
        self._prompts = load_group_chat_prompts(prompts_path)
        self._rng = rng
        self._sleep = sleep
        self._stopped = False
        self._hint_i = 0

    def stop(self) -> None:
        self._stopped = True

    def _pause(self, stop_event) -> bool:
        """Silence between two consecutive speeches so the dialogue has a natural gap.

        Returns False if the chat was stopped while waiting.
        """
        if self._turn_gap > 0:
            end = time.monotonic() + self._turn_gap
            while True:
                if stop_event.is_set() or self._stopped:
                    return False
                left = end - time.monotonic()
                if left <= 0:
                    break
                self._sleep(min(0.05, left))
        return not (stop_event.is_set() or self._stopped)

    def _display(self, cid: str) -> str:
        c = self._by_id.get(cid)
        return c.name if c else self._transcript.names.get(cid, cid)

    def _other_names(self, cid: str) -> list[str]:
        return [c.name for c in self._chars if c.id != cid]

    def _pick(self, items):
        """随机选一个（用注入的 rng，方便测试）。"""
        items = list(items)
        if not items:
            return None
        idx = int(self._rng() * len(items))
        return items[min(len(items) - 1, max(0, idx))]

    def _shuffled(self, items) -> list:
        """用注入的 rng 做 Fisher-Yates 洗牌，返回随机顺序的副本。"""
        arr = list(items)
        for i in range(len(arr) - 1, 0, -1):
            j = int(self._rng() * (i + 1))
            j = min(i, max(0, j))
            arr[i], arr[j] = arr[j], arr[i]
        return arr

    def _get_reply(self, cid: str, instruction: str, stop_event) -> str:
        if stop_event.is_set() or self._stopped:
            return ""
        try:
            raw = self._reply_fn(cid, self._transcript.render(20), instruction, stop_event)
        except Exception as exc:  # noqa: BLE001
            print(f"[群聊] {cid} 回复失败：{exc}")
            return ""
        if stop_event.is_set() or self._stopped:
            return ""   # interrupted: discard partial/unsent replies
        text = has_other_speaker_line((raw or "").strip(), self._display(cid), self._other_names(cid))
        return text.strip()

    def _deliver(self, cid: str, text: str, stop_event) -> None:
        if stop_event.is_set() or self._stopped:
            return
        self._transcript.append(cid, text, time.time())
        print(f"[群聊] {self._display(cid)}：{text}")
        if not stop_event.is_set() and not self._stopped:
            try:
                self._speak_fn(cid, text, stop_event)
            except Exception as exc:  # noqa: BLE001
                print(f"[群聊] {cid} 播报失败：{exc}")

    def _chime_instruction(self, last_cid: str) -> str:
        return self._prompts["chime"].replace("{name}", self._display(last_cid))

    def _self_chat_instruction(
        self, last_cid: str, glance: bool = False, addressed: bool = False
    ) -> str:
        """她们之间闲聊时的引导（文案在 prompts/group_chat.json，可手动修改）。"""
        hints = self._prompts["followup_hints"]
        hint = hints[self._hint_i % len(hints)]
        self._hint_i += 1
        name = self._display(last_cid)
        text = self._prompts["followup"].replace("{name}", name).replace("{hint}", hint)
        if addressed:
            text += self._prompts["addressed"].replace("{name}", name)
        if glance:
            g = self._prompts["glance"]
            if GLANCE_MARKER not in g:
                g = GLANCE_MARKER + g
            text += g
        return text.strip()

    def _chime_loop(self, primary_id: str, stop_event, after_speech: bool = True) -> None:
        others = [c for c in self._chars if c.id != primary_id]
        if not others or self._max_chain <= 0:
            return
        chain = 0
        remaining = self._shuffled(others)
        last = primary_id
        need_gap = after_speech
        while remaining and chain < self._max_chain and not stop_event.is_set() and not self._stopped:
            if need_gap:
                if not self._pause(stop_event):
                    break
                need_gap = False
            c = remaining.pop(0)
            if self._rng() >= self._chime_probability:
                continue
            text = self._get_reply(c.id, self._chime_instruction(last), stop_event)
            if not text or is_pass_reply(text):
                continue
            self._deliver(c.id, text, stop_event)
            chain += 1
            last = c.id
            need_gap = True
            remaining = self._shuffled([o for o in others if o.id != c.id])

    def handle_user_message(self, text: str, stop_event, target: str | None = None) -> None:
        self._stopped = False
        if not self._chars:
            return
        self._transcript.append("user", text, time.time())
        # An explicit target (e.g. typed into a character's own input box) wins over
        # keyword routing so that character answers first.
        if target and str(target) in self._by_id:
            primary = str(target)
        else:
            primary = route_user_message(text, self._chars) or self._chars[0].id
        instruction = (
            "你是主回应角色。请结合上面的对话流，用你自己的角色语气直接回应用户。"
            "只输出你自己的台词，不要替别人说话。"
        )
        reply = self._get_reply(primary, instruction, stop_event)
        delivered = bool(reply and not is_pass_reply(reply))
        if delivered:
            self._deliver(primary, reply, stop_event)
        self._chime_loop(primary, stop_event, after_speech=delivered)

    def _next_speakers(self, last_id: str, prefer_id: str | None = None) -> list[CharacterPack]:
        """Everyone except the last speaker: the addressed character (if any) first,
        then the rest in random order (no fixed rotation)."""
        others = [c for c in self._chars if c.id != last_id]
        order: list[CharacterPack] = []
        if prefer_id:
            preferred = next((c for c in others if c.id == prefer_id), None)
            if preferred is not None:
                order.append(preferred)
                others = [c for c in others if c.id != prefer_id]
        pool = list(others)
        while pool:
            c = self._pick(pool)
            if c is None:
                break
            pool.remove(c)
            order.append(c)
        return order

    def _addressed_after(self, text: str, speaker_id: str, listener_id: str | None) -> str | None:
        """谁应该接这句：点名的角色优先；没点名但问题里带「你」就给上一位说话的人。"""
        addressed = find_addressed(text, speaker_id, self._chars)
        if addressed:
            return addressed
        return question_listener(text, listener_id, speaker_id)

    def start_self_chat(self, stop_event) -> None:
        self._stopped = False
        if not self._chars or stop_event.is_set():
            return
        opener = self._pick(self._chars) or self._chars[0]
        instruction = self._prompts["opener"]
        text = self._get_reply(opener.id, instruction, stop_event)
        if not text or is_pass_reply(text):
            return
        self._deliver(opener.id, text, stop_event)
        if len(self._chars) < 2:
            return
        spoken = 1
        last = opener.id
        need_gap = True     # audible pause between the opener and the next turn
        last_was_glance = False
        # 如果上一条是在问某位角色，下一位就优先让被问的人回答，避免被人抢话。
        pending_addressed = self._addressed_after(text, opener.id, None)
        # 随机挑下一位（不按固定顺序轮流）；被挑到的人用 [PASS] 表示不接，
        # 再随机问剩下的人；所有人都 PASS 就自然结束。
        while not stop_event.is_set() and not self._stopped and spoken < self._max_rounds:
            if need_gap:
                if not self._pause(stop_event):
                    break
                need_gap = False
            # 聊上几句之后，偶尔让这一轮的人「瞟一眼」用户在干嘛（不连续两轮，
            # 也不在开场头两句就瞟，被点名回答时不瞟），保持「聊着聊着突然想起他」的感觉。
            glance = (
                pending_addressed is None
                and spoken >= 2
                and not last_was_glance
                and self._glance_probability > 0
                and self._rng() < self._glance_probability
            )
            spoke = False
            for c in self._next_speakers(last, prefer_id=pending_addressed):
                if stop_event.is_set() or self._stopped:
                    break
                is_addressed = c.id == pending_addressed
                reply = self._get_reply(
                    c.id,
                    self._self_chat_instruction(
                        last, glance=glance and not is_addressed, addressed=is_addressed
                    ),
                    stop_event,
                )
                if not reply or is_pass_reply(reply):
                    continue
                listener = last       # c 这句话是在回应谁
                self._deliver(c.id, reply, stop_event)
                spoken += 1
                last = c.id
                need_gap = True
                spoke = True
                last_was_glance = glance and not is_addressed
                pending_addressed = self._addressed_after(reply, c.id, listener)
                break
            if not spoke:
                break       # everyone else passed → the chat winds down
