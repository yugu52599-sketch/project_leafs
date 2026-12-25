"""RVC voice speaker: edge-tts base speech -> local RVC server timbre conversion."""

from __future__ import annotations

import asyncio
import base64
import io
import subprocess
import tempfile
from pathlib import Path

import requests
import soundfile as sf

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

_DEFAULT_EDGE = {
    "voice": "zh-CN-XiaoxiaoNeural",
    "rate": "+0%",
    "pitch": "+0Hz",
    "volume": "+0%",
}

# (rate percent delta, pitch Hz delta) per detected emotion
_EMOTION_OFFSETS = {
    "excited": (8, 4),
    "cold": (-6, -3),
    "doubt": (-2, 5),
}


def _parse_signed(value, suffix: str) -> int:
    raw = str(value or "").strip()
    if suffix and raw.endswith(suffix):
        raw = raw[: -len(suffix)]
    try:
        return int(raw)
    except ValueError:
        return 0


def emotion_prosody(emotion: str, base: dict) -> dict:
    """Adjust edge-tts prosody for the detected emotion on top of the configured base."""
    rate0 = _parse_signed(base.get("rate", "+0%"), "%")
    pitch0 = _parse_signed(base.get("pitch", "+0Hz"), "Hz")
    dr, dp = _EMOTION_OFFSETS.get(emotion, (0, 0))
    return {
        "voice": base.get("voice", "") or _DEFAULT_EDGE["voice"],
        "rate": f"{rate0 + dr:+d}%",
        "pitch": f"{pitch0 + dp:+d}Hz",
        "volume": base.get("volume", "+0%") or "+0%",
    }


def _abs(path: str) -> str:
    p = Path(str(path)).expanduser()
    if not p.is_absolute():
        p = (_PROJECT_ROOT / p).resolve()
    return str(p)


def build_convert_payload(wav_bytes: bytes, rvc: dict) -> dict:
    """Build the /convert JSON body from a base wav and a voice's rvc config."""
    index_path = rvc.get("index_path") or ""
    return {
        "audio_wav_b64": base64.b64encode(wav_bytes).decode("ascii"),
        "model_path": _abs(rvc.get("model_path", "")),
        "index_path": _abs(index_path) if index_path else "",
        "speaker_id": int(rvc.get("speaker_id", 0)),
        "pitch": int(rvc.get("f0_up_key", 0)),
        "f0_method": str(rvc.get("f0_method", "rmvpe")),
        "index_rate": float(rvc.get("index_rate", 0.75)),
        "resample_sr": int(rvc.get("resample_sr", 0)),
        "rms_mix_rate": float(rvc.get("rms_mix_rate", 0.25)),
        "protect": float(rvc.get("protect", 0.33)),
        "filter_radius": int(rvc.get("filter_radius", 3)),
    }


def _ffmpeg_to_wav(audio_bytes: bytes, ffmpeg_path: str) -> bytes:
    ffmpeg = Path(ffmpeg_path)
    if not ffmpeg.is_file():
        raise RuntimeError(f"ffmpeg 不可用：{ffmpeg}")
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "in.bin"
        out = Path(td) / "out.wav"
        src.write_bytes(audio_bytes)
        proc = subprocess.run(
            [str(ffmpeg), "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-f", "wav", str(out)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0 or not out.is_file():
            raise RuntimeError(f"ffmpeg 转码失败：{(proc.stderr or '').strip()[:200]}")
        return out.read_bytes()


def to_wav_bytes(audio_bytes: bytes, ffmpeg_path: str = "") -> bytes:
    """Decode arbitrary audio bytes (e.g. mp3) into PCM wav bytes."""
    try:
        data, sr = sf.read(io.BytesIO(audio_bytes), dtype="float32")
    except Exception:  # noqa: BLE001 - fall back to ffmpeg
        data = None
    if data is not None:
        buf = io.BytesIO()
        sf.write(buf, data, sr, format="WAV")
        return buf.getvalue()
    ffmpeg = ffmpeg_path or str(_PROJECT_ROOT / "RVC" / "ffmpeg.exe")
    return _ffmpeg_to_wav(audio_bytes, ffmpeg)


def _edge_synthesize(text: str, prosody: dict) -> bytes:
    """Synthesize text with edge-tts and return the raw audio bytes (mp3)."""
    try:
        import edge_tts
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"edge-tts 未安装：{exc}") from exc

    async def _collect() -> bytes:
        communicate = edge_tts.Communicate(
            text,
            prosody.get("voice") or _DEFAULT_EDGE["voice"],
            rate=prosody.get("rate") or _DEFAULT_EDGE["rate"],
            pitch=prosody.get("pitch") or _DEFAULT_EDGE["pitch"],
            volume=prosody.get("volume") or _DEFAULT_EDGE["volume"],
        )
        chunks: list[bytes] = []
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                chunks.append(chunk["data"])
        return b"".join(chunks)

    data = asyncio.run(_collect())
    if not data:
        raise RuntimeError("edge-tts 返回空音频")
    return data


class RVCSpeaker:
    """synthesize(text) -> (float32 ndarray, sr) via edge-tts base + RVC convert."""

    emotion_without_ref = True

    def __init__(
        self,
        *,
        rvc: dict,
        server_url: str,
        timeout: int = 120,
        edge_defaults: dict | None = None,
    ) -> None:
        self._rvc = dict(rvc or {})
        self._server_url = (server_url or "http://127.0.0.1:9890").rstrip("/")
        self._timeout = int(timeout)
        base = dict(_DEFAULT_EDGE)
        if edge_defaults:
            base.update({k: v for k, v in edge_defaults.items() if v})
        base_tts = self._rvc.get("base_tts")
        if isinstance(base_tts, dict):
            base.update({k: v for k, v in base_tts.items() if v})
        self._base_tts = base
        self._emotion = "normal"

    def update_emotion(self, emotion_config: dict) -> None:
        self._emotion = str((emotion_config or {}).get("emotion") or "normal")

    def synthesize(self, text: str):
        try:
            prosody = emotion_prosody(self._emotion, self._base_tts)
            base_audio = _edge_synthesize(text, prosody)
            wav_bytes = to_wav_bytes(base_audio)
            payload = build_convert_payload(wav_bytes, self._rvc)
            resp = requests.post(f"{self._server_url}/convert", json=payload, timeout=self._timeout)
            if resp.status_code >= 400:
                detail = (resp.text or "")[:300]
                raise RuntimeError(f"RVC 服务返回 {resp.status_code}: {detail}")
            data, sr = sf.read(io.BytesIO(resp.content), dtype="float32")
            return data, int(sr)
        except RuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"RVC 合成失败：{exc}") from exc
