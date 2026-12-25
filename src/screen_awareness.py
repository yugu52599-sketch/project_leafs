"""Ambient screen awareness: structured state, prompt injection, adaptive backoff."""

from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from dataclasses import dataclass

SCREEN_AWARENESS_PROMPT = (
    "你正在看用户的电脑屏幕截图。请只输出一个 JSON 对象（不要额外文字），字段：\n"
    '{"activity": "用户在做什么（一句话）", "app": "当前应用或窗口名", '
    '"details": "关键内容细节（1-2 句，可空）", "mood_hint": "专注/摸鱼/卡住/放松/熬夜 等", '
    '"notable": true 或 false（是否有值得主动关心的事）}\n'
    "用简洁中文填写。"
)


@dataclass
class AwarenessState:
    ts: float = 0.0
    activity: str = ""
    app: str = ""
    details: str = ""
    mood_hint: str = ""
    notable: bool = False


def _extract_json_object(text: str) -> dict | None:
    m = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S | re.I)
    candidates = [m.group(1)] if m else []
    candidates.append(text)
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        candidates.append(text[start : end + 1])
    for cand in candidates:
        cand = cand.strip()
        if not cand:
            continue
        try:
            data = json.loads(cand)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, dict):
            return data
    return None


def _first_sentence(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""
    for line in raw.splitlines():
        line = line.strip()
        if line:
            raw = line
            break
    return re.split(r"[。！？!?\n]", raw)[0].strip()


def parse_awareness_response(text: str, now: float) -> AwarenessState | None:
    if not text or not text.strip():
        return None
    data = _extract_json_object(text)
    if data is not None:
        activity = str(data.get("activity") or "").strip() or _first_sentence(text)
        if not activity:
            return None
        return AwarenessState(
            ts=now,
            activity=activity,
            app=str(data.get("app") or "").strip(),
            details=str(data.get("details") or "").strip(),
            mood_hint=str(data.get("mood_hint") or "").strip(),
            notable=bool(data.get("notable", False)),
        )
    activity = _first_sentence(text)
    if not activity:
        return None
    return AwarenessState(ts=now, activity=activity)


def build_injection(state: AwarenessState | None, now: float) -> str:
    if state is None:
        return ""
    age = int(max(0.0, now - state.ts))
    app_part = f"（{state.app}）" if state.app else ""
    detail_part = state.details or ""
    return (
        "[你在旁边看到的]\n"
        f"用户现在（约 {age} 秒前看到）：{state.activity}{app_part}。{detail_part}\n"
        "（这是你自己看到的，不是用户告诉你的；自然地体现你懂他，不必复述，也不必每次都提到屏幕。）"
    )


class ScreenAwareness:
    """Thread-safe holder of the current/last-N screen-activity states."""

    def __init__(self, max_history: int = 5) -> None:
        self._lock = threading.Lock()
        self._current: AwarenessState | None = None
        self._history: deque[AwarenessState] = deque(maxlen=max(1, int(max_history)))

    @property
    def current(self) -> AwarenessState | None:
        with self._lock:
            return self._current

    def history(self) -> list[AwarenessState]:
        with self._lock:
            return list(self._history)

    def update(self, state: AwarenessState) -> None:
        with self._lock:
            self._current = state
            self._history.append(state)

    def update_from_text(self, text: str, now: float | None = None) -> bool:
        state = parse_awareness_response(text, now if now is not None else time.time())
        if state is None:
            return False
        self.update(state)
        return True

    def inject_text(self, now: float | None = None) -> str:
        return build_injection(self.current, now if now is not None else time.time())

    def clear(self) -> None:
        with self._lock:
            self._current = None
            self._history.clear()


class AdaptiveBackoff:
    """Double the polling interval while the same activity repeats; reset on change."""

    def __init__(self, base: float, max_interval: float = 300.0) -> None:
        self._base = float(base)
        self._max = float(max_interval)
        self._interval = float(base)

    def interval(self) -> float:
        return self._interval

    def record(self, same: bool) -> None:
        if same:
            self._interval = min(self._interval * 2.0, self._max)
        else:
            self._interval = self._base
