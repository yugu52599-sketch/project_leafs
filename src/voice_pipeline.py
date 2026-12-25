"""Streaming voice pipeline: reply stream -> sanitize -> split -> TTS prefetch -> playback."""

from __future__ import annotations

import queue
import threading
from typing import Callable, Iterator

import sounddevice as sd

from src.emotion_detector import detect_emotion_for_voice
from src.personality import detect_mortis_prefix, extract_visible_reply, strip_mortis_prefix
from src.text_stream import SentenceSplitter, StreamSanitizer


def _default_player(data, sr: int, stop_event: threading.Event) -> None:
    if stop_event.is_set():
        return
    sd.play(data, sr)
    sd.wait()


class VoicePipeline:
    """Consume a streaming reply, speak it chunk-by-chunk (prefetch), and return visible text."""

    def __init__(
        self,
        speaker,
        *,
        voice_mode: str = "mutsumi",
        emotion_enabled: bool = True,
        on_text: Callable[[str], None] | None = None,
        player: Callable | None = None,
    ) -> None:
        self._speaker = speaker
        self._voice_mode = voice_mode
        self._emotion_enabled = emotion_enabled
        self._on_text = on_text
        self._player = player or _default_player

    # ── workers ──────────────────────────────────────────────
    def _apply_emotion(self, text: str, voice_mode: str) -> None:
        if not self._emotion_enabled or not hasattr(self._speaker, "update_emotion"):
            return
        try:
            emo = detect_emotion_for_voice(text, voice_mode)
            if emo.get("ref_wav") or getattr(self._speaker, "emotion_without_ref", False):
                self._speaker.update_emotion(emo)
        except Exception:  # noqa: BLE001
            pass

    def _synth_worker(self, synth_q: queue.Queue, play_q: queue.Queue, stop_event: threading.Event) -> None:
        while True:
            chunk = synth_q.get()
            if chunk is None:
                break
            if stop_event.is_set():
                continue
            try:
                data, sr = self._speaker.synthesize(chunk)
            except Exception as exc:  # noqa: BLE001
                print(f"[TTS] 合成失败：{exc}")
                continue
            if stop_event.is_set():
                continue
            play_q.put((data, sr))
        play_q.put(None)

    def _play_worker(self, play_q: queue.Queue, stop_event: threading.Event) -> None:
        while True:
            item = play_q.get()
            if item is None:
                break
            if stop_event.is_set():
                continue
            data, sr = item
            try:
                self._player(data, sr, stop_event)
            except Exception as exc:  # noqa: BLE001
                print(f"[TTS] 播放失败：{exc}")

    # ── main entry ───────────────────────────────────────────
    def run(
        self,
        stream: Iterator[str],
        stop_event: threading.Event,
        on_mortis_switch: Callable[[], None] | None = None,
    ) -> str:
        sanitizer = StreamSanitizer()
        splitter = SentenceSplitter()
        voice_mode = self._voice_mode
        prefix_decided = False
        prefix_buf = ""
        pieces: list[str] = []
        emotion_done = False

        use_tts = self._speaker is not None and hasattr(self._speaker, "synthesize")
        synth_q: queue.Queue | None = queue.Queue(maxsize=2) if use_tts else None
        play_q: queue.Queue | None = queue.Queue(maxsize=2) if use_tts else None
        synth_thread = play_thread = None
        if use_tts:
            synth_thread = threading.Thread(
                target=self._synth_worker, args=(synth_q, play_q, stop_event), daemon=True
            )
            play_thread = threading.Thread(
                target=self._play_worker, args=(play_q, stop_event), daemon=True
            )
            synth_thread.start()
            play_thread.start()

        def emit_text(piece: str) -> None:
            nonlocal emotion_done
            if not piece:
                return
            pieces.append(piece)
            if self._on_text is not None:
                try:
                    self._on_text(piece)
                except Exception:  # noqa: BLE001
                    pass
            if not use_tts:
                return
            for chunk in splitter.feed(piece):
                if not emotion_done:
                    emotion_done = True
                    self._apply_emotion(chunk, voice_mode)
                synth_q.put(chunk)

        try:
            for raw in stream:
                if stop_event.is_set():
                    break
                raw = raw or ""
                if not prefix_decided:
                    prefix_buf += raw
                    status = detect_mortis_prefix(prefix_buf)
                    if status == "match":
                        _is_m, rest = strip_mortis_prefix(prefix_buf)
                        prefix_decided = True
                        prefix_buf = ""
                        voice_mode = "mortis"
                        if on_mortis_switch is not None:
                            try:
                                on_mortis_switch()
                            except Exception:  # noqa: BLE001
                                pass
                        emit_text(sanitizer.feed(rest))
                    elif status == "possible":
                        continue
                    else:
                        prefix_decided = True
                        buf, prefix_buf = prefix_buf, ""
                        emit_text(sanitizer.feed(buf))
                else:
                    emit_text(sanitizer.feed(raw))
            if not prefix_decided and prefix_buf:
                emit_text(sanitizer.feed(prefix_buf))
            tail = sanitizer.flush()
            if tail:
                emit_text(tail)
            if use_tts:
                for chunk in splitter.flush():
                    if stop_event.is_set():
                        break
                    if not emotion_done:
                        emotion_done = True
                        self._apply_emotion(chunk, voice_mode)
                    synth_q.put(chunk)
        finally:
            if use_tts:
                synth_q.put(None)
                synth_thread.join(timeout=5.0)
                # Wait until playback has really finished: the next speaker must not
                # start (sd.play cuts the previous sound) while this audio is playing.
                # On stop_event (user interrupt) only wait briefly — sd.stop() already
                # silenced the output and the play worker drains skipped chunks.
                while play_thread.is_alive():
                    if stop_event.is_set():
                        play_thread.join(timeout=1.0)
                        break
                    play_thread.join(timeout=0.25)

        visible = "".join(pieces).strip()
        try:
            final = extract_visible_reply(visible, dialogue_only=False)
        except Exception:  # noqa: BLE001
            final = visible
        return final or visible
