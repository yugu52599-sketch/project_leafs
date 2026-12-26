"""Human-like multi-character group chat: shared transcript, routing, [PASS] chimes, self-chat."""

from __future__ import annotations

import random
import re
import time
from collections import deque
from dataclasses import dataclass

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


_SELF_CHAT_HINTS = (
    "聊聊他吧：比如他今天累不累、有没有好好吃饭睡觉，或者他哪个小习惯让你觉得可爱",
    "像两个都爱着他的女朋友那样闲聊，自然地提到他，可以小小吃醋、比一比谁更想他",
    "可以说一件你自己最近的小事，再很自然地聊到他、想到他，别把话头又绕回刚才的话题",
    "可以商量怎么对他好、想给他什么小惊喜，或者吐槽他某个让人操心的小毛病",
    "换个新鲜话题：关于他的、或者你们自己的都行，别在刚才那个话题上继续打转了",
)

# 自聊时偶尔插入的「瞟一眼用户」标记：orchestrator 生成指令时带上它，
# app.reply_fn 看到这个标记才把屏幕感知注入这一轮，避免每句都在分析屏幕。
GLANCE_MARKER = "【这次可以瞟一眼用户】"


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
        text = has_other_speaker_line((raw or "").strip(), self._display(cid), self._other_names(cid))
        return text.strip()

    def _deliver(self, cid: str, text: str, stop_event) -> None:
        self._transcript.append(cid, text, time.time())
        print(f"[群聊] {self._display(cid)}：{text}")
        if not stop_event.is_set() and not self._stopped:
            try:
                self._speak_fn(cid, text, stop_event)
            except Exception as exc:  # noqa: BLE001
                print(f"[群聊] {cid} 播报失败：{exc}")

    def _chime_instruction(self, last_cid: str) -> str:
        return (
            f"上一条是{self._display(last_cid)}说的。"
            "可以像真人一样自然接一句，也可以说说你自己的看法或联想到的事；"
            "不想说就只回复 [PASS]。"
            "只输出你自己的台词，不要替别人说话，不要分析或复述用户的屏幕内容。"
        )

    def _self_chat_instruction(self, last_cid: str, glance: bool = False) -> str:
        """她们之间闲聊时的引导：赛博女友/妻子之间的聊天——常提起他、话题发散、不刷屏分析屏幕。"""
        hint = _SELF_CHAT_HINTS[self._hint_i % len(_SELF_CHAT_HINTS)]
        self._hint_i += 1
        text = (
            f"这是你们之间的自然闲聊，上一条是{self._display(last_cid)}说的。"
            f"像平时朋友聊天一样，用你自己的角色语气自然接一句：{hint}。"
            "你们都是他的恋人（赛博女友／妻子），聊天时把他放在心上、很自然地把他挂在嘴边，"
            "用「他」或你平时对他的称呼来提他；想他了、担心他了就直说。"
            "不要只补充上一位说的话，不要重复前面已经说过的意思；"
            "同一个话题最多来回两句，别揪着一个话题不放，该换就换个新话题或新角度。"
            "不要分析他的电脑屏幕内容。"
        )
        if glance:
            text += (
                f"{GLANCE_MARKER}这一轮可以顺带瞟一眼他此刻在做什么，"
                "像不经意瞥到一样顺口关心或调侃一句，别细究屏幕上的东西。"
            )
        text += "不想说就只回复 [PASS]。只输出你自己的台词，不要替别人说话。"
        return text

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

    def _next_speakers(self, last_id: str) -> list[CharacterPack]:
        """Everyone except the last speaker, in random order (no fixed rotation)."""
        others = [c for c in self._chars if c.id != last_id]
        order: list[CharacterPack] = []
        pool = list(others)
        while pool:
            c = self._pick(pool)
            if c is None:
                break
            pool.remove(c)
            order.append(c)
        return order

    def start_self_chat(self, stop_event) -> None:
        self._stopped = False
        if not self._chars or stop_event.is_set():
            return
        opener = self._pick(self._chars) or self._chars[0]
        instruction = (
            "你是这次闲聊的开场者。像平常女朋友之间聊天那样，随手开启一个自然的话题："
            "可以聊你自己最近的小事、练习或演出的片段、学校、吃的，"
            "也可以从关于他的一件小事或念头开始（你们都是他的恋人，记得把他放在心上）。"
            "简短口语，直接一个话题就好。不要分析他的电脑屏幕。"
            "只输出你自己的台词，不要替别人说话。"
        )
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
        # 随机挑下一位（不按固定顺序轮流）；被挑到的人用 [PASS] 表示不接，
        # 再随机问剩下的人；所有人都 PASS 就自然结束。
        while not stop_event.is_set() and not self._stopped and spoken < self._max_rounds:
            if need_gap:
                if not self._pause(stop_event):
                    break
                need_gap = False
            # 聊上几句之后，偶尔让这一轮的人「瞟一眼」用户在干嘛（不连续两轮，
            # 也不在开场头两句就提用户），保持「聊着聊着突然想起来」的感觉。
            glance = (
                spoken >= 2
                and not last_was_glance
                and self._glance_probability > 0
                and self._rng() < self._glance_probability
            )
            spoke = False
            for c in self._next_speakers(last):
                if stop_event.is_set() or self._stopped:
                    break
                reply = self._get_reply(
                    c.id, self._self_chat_instruction(last, glance=glance), stop_event
                )
                if not reply or is_pass_reply(reply):
                    continue
                self._deliver(c.id, reply, stop_event)
                spoken += 1
                last = c.id
                need_gap = True
                spoke = True
                last_was_glance = glance
                break
            if not spoke:
                break       # everyone else passed → the chat winds down
