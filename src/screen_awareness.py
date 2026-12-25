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


class AwarenessLoop:
    """Background heartbeat: capture screen diff, call the vision model only when needed."""

    def __init__(
        self,
        awareness: ScreenAwareness,
        vision_client,
        settings,
        *,
        capture_dhash=None,
        capture_data_url=None,
        stop_event: threading.Event | None = None,
    ) -> None:
        from src.screen_capture import (
            capture_screen_data_url,
            capture_small_dhash,
            hamming_distance,
        )

        self._awareness = awareness
        self._vision = vision_client
        self._settings = settings
        self._capture_dhash = capture_dhash or capture_small_dhash
        self._capture_data_url = capture_data_url or (
            lambda: capture_screen_data_url(max_edge=1280, quality=80)
        )
        self._hamming = hamming_distance
        self._stop_event = stop_event or threading.Event()
        self._paused = False
        self._thread: threading.Thread | None = None
        self._last_dhash: int | None = None
        self._last_call_ts = 0.0
        self._last_activity_key: tuple[str, str] | None = None
        self._backoff = AdaptiveBackoff(settings.screen_awareness_interval_seconds)

    # ── lifecycle ────────────────────────────────────────────
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="awareness-loop", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        th = self._thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=2.0)
        self._thread = None

    @property
    def paused(self) -> bool:
        return self._paused

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def interval(self) -> float:
        return self._backoff.interval()

    # ── work ─────────────────────────────────────────────────
    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                if not self._paused:
                    self.poll_once(time.time())
            except Exception as exc:  # noqa: BLE001
                print(f"[屏幕感知] 循环异常：{exc}")
            self._stop_event.wait(timeout=self._backoff.interval())

    def _analyze(self, url: str, now: float, timeout: float = 30.0) -> bool:
        box: dict = {}

        def _call() -> None:
            try:
                box["text"] = self._vision.reply(
                    SCREEN_AWARENESS_PROMPT, image_data_url=url, system_prompt=""
                )
            except Exception as exc:  # noqa: BLE001
                box["error"] = exc

        th = threading.Thread(target=_call, daemon=True)
        th.start()
        th.join(max(0.05, timeout))
        if th.is_alive():
            print("[屏幕感知] 视觉调用超时，保留旧状态")
            return False
        if "error" in box:
            print(f"[屏幕感知] 视觉调用失败：{box['error']}")
            return False
        text = box.get("text")
        if not text:
            return False
        state = parse_awareness_response(text, now)
        if state is None:
            return False
        key = (state.app, state.activity)
        same = self._last_activity_key is None or key == self._last_activity_key
        self._awareness.update(state)
        self._last_call_ts = now
        self._backoff.record(same)
        self._last_activity_key = key
        return True

    def refresh_now(self, timeout: float = 20.0) -> bool:
        """Force one capture + vision analysis synchronously."""
        if self._paused:
            return False
        try:
            url = self._capture_data_url()
        except Exception as exc:  # noqa: BLE001
            print(f"[屏幕感知] 截屏失败：{exc}")
            return False
        return self._analyze(url, time.time(), timeout=timeout)

    def poll_once(self, now: float) -> bool:
        """One heartbeat: capture a small frame and analyze only if it changed or is due."""
        if self._paused:
            return False
        try:
            dhash = self._capture_dhash()
        except Exception:  # noqa: BLE001
            return False
        if self._last_dhash is None:
            changed = True
        else:
            changed = self._hamming(dhash, self._last_dhash) > self._settings.screen_awareness_diff_threshold
        forced = (now - self._last_call_ts) >= self._settings.screen_awareness_refresh_seconds
        if not changed and not forced:
            return False
        if self._last_call_ts and (now - self._last_call_ts) < self._backoff.interval():
            return False
        try:
            url = self._capture_data_url()
        except Exception:  # noqa: BLE001
            return False
        ok = self._analyze(url, now)
        if ok:
            self._last_dhash = dhash
        return ok
