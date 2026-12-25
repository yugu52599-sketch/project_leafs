import base64
import io
from pathlib import Path

import pyttsx3
import requests
import sounddevice as sd
import soundfile as sf


class Speaker:
    def __init__(self) -> None:
        self._engine = pyttsx3.init()
        self._engine.setProperty("rate", 190)

    def speak(self, text: str) -> None:
        self._engine.say(text)
        self._engine.runAndWait()


class GPTSoVITSSpeaker:
    def __init__(
        self,
        url: str,
        text_lang: str = "zh",
        prompt_lang: str = "",
        prompt_text: str = "",
        ref_wav: str = "",
        speed: float = 1.0,
        timeout: int = 60,
        split_text: bool = False,
    ) -> None:
        self._url = url.rstrip("/")
        self._text_lang = text_lang
        self._prompt_lang = prompt_lang
        self._prompt_text = prompt_text
        self._ref_wav = ref_wav
        self._speed = speed
        self._timeout = timeout
        self._split_text_enabled = split_text
        self._current_emotion = "normal"

    def update_emotion(self, emotion_config: dict) -> None:
        """Switch reference audio to match a detected emotion.

        Args:
            emotion_config: dict with keys ref_wav, prompt_text, prompt_lang, emotion.
        """
        ref = emotion_config.get("ref_wav", "")
        text = emotion_config.get("prompt_text", "")
        lang = emotion_config.get("prompt_lang", "")
        if ref:
            self._ref_wav = ref
        if text:
            self._prompt_text = text
        if lang:
            self._prompt_lang = lang
        self._current_emotion = emotion_config.get("emotion", "normal")

    def _split_text(self, text: str, max_chunk_len: int = 80) -> list[str]:
        cleaned = " ".join(text.split())
        if not cleaned:
            return []

        chunks: list[str] = []
        buf = ""
        split_chars = "。！？!?；;，,\n"
        for ch in cleaned:
            buf += ch
            should_split = (ch in split_chars and len(buf) >= 20) or len(buf) >= max_chunk_len
            if should_split:
                chunk = buf.strip()
                if chunk:
                    chunks.append(chunk)
                buf = ""
        if buf.strip():
            chunks.append(buf.strip())
        return chunks if chunks else [cleaned]

    def _candidate_urls(self) -> list[str]:
        urls = [self._url]
        if self._url.endswith("/tts"):
            urls.append(self._url[: -len("/tts")])
        else:
            urls.append(f"{self._url}/tts")
        return list(dict.fromkeys(url for url in urls if url))

    def _payload(self, text: str) -> dict:
        payload = {
            "text": text,
            "text_lang": self._text_lang,
            "text_language": self._text_lang,
            "speed": self._speed,
        }
        if self._prompt_text:
            payload["prompt_text"] = self._prompt_text
        if self._prompt_lang:
            payload["prompt_lang"] = self._prompt_lang
            payload["prompt_language"] = self._prompt_lang
        if self._ref_wav:
            payload["ref_audio_path"] = self._ref_wav
            payload["refer_wav_path"] = self._ref_wav
        return payload

    def _extract_audio_from_json(self, data: dict) -> bytes | None:
        for key in ("audio", "audio_base64", "wav_base64"):
            value = data.get(key)
            if isinstance(value, str) and value:
                return base64.b64decode(value)

        nested = data.get("data")
        if isinstance(nested, dict):
            for key in ("audio", "audio_base64", "wav_base64"):
                value = nested.get(key)
                if isinstance(value, str) and value:
                    return base64.b64decode(value)

        for key in ("audio_path", "wav_path", "output_path"):
            value = data.get(key)
            if isinstance(value, str) and value:
                p = Path(value)
                if p.exists():
                    return p.read_bytes()

        for key in ("audio_url", "wav_url", "output_url"):
            value = data.get(key)
            if isinstance(value, str) and value:
                resp = requests.get(value, timeout=self._timeout)
                resp.raise_for_status()
                return resp.content
        return None

    def _request_audio(self, text: str) -> bytes:
        payload = self._payload(text)
        errors: list[str] = []
        for url in self._candidate_urls():
            try:
                resp = requests.post(url, json=payload, timeout=self._timeout)
                if resp.status_code in {404, 405}:
                    resp = requests.get(url, params=payload, timeout=self._timeout)
            except requests.RequestException as exc:
                errors.append(f"{url} -> {exc}")
                continue

            if resp.status_code >= 400:
                detail = resp.text[:300].strip()
                errors.append(f"{url} -> HTTP {resp.status_code} {detail}")
                continue

            content_type = resp.headers.get("Content-Type", "").lower()
            if "audio" in content_type or "octet-stream" in content_type:
                return resp.content

            if "json" in content_type:
                data = resp.json()
                audio = self._extract_audio_from_json(data if isinstance(data, dict) else {})
                if audio:
                    return audio
                errors.append(f"{url} -> 返回 JSON，但未找到音频字段")
                continue

            if resp.content:
                return resp.content
            errors.append(f"{url} -> 返回为空")

        detail = "；".join(errors) if errors else "未获得任何响应。"
        raise RuntimeError(f"GPT-SoVITS 请求失败：{detail}")

    def synthesize(self, text: str):
        """Return (float32 float32 ndarray, sample_rate) for one chunk."""
        audio_bytes = self._request_audio(text)
        audio_data, sample_rate = sf.read(io.BytesIO(audio_bytes), dtype="float32")
        return audio_data, int(sample_rate)

    def speak(self, text: str) -> None:
        chunks = self._split_text(text) if self._split_text_enabled else [text.strip()]
        for chunk in chunks:
            if not chunk:
                continue
            audio_bytes = self._request_audio(chunk)
            audio_data, sample_rate = sf.read(io.BytesIO(audio_bytes), dtype="float32")
            sd.play(audio_data, sample_rate)
            sd.wait()


def create_speaker(settings) -> Speaker | GPTSoVITSSpeaker:
    if settings.tts_provider == "gpt_sovits":
        return GPTSoVITSSpeaker(
            url=settings.gpt_sovits_url,
            text_lang=settings.gpt_sovits_text_lang,
            prompt_lang=settings.gpt_sovits_prompt_lang,
            prompt_text=settings.gpt_sovits_prompt_text,
            ref_wav=settings.gpt_sovits_ref_wav,
            speed=settings.gpt_sovits_speed,
            timeout=settings.gpt_sovits_timeout,
            split_text=settings.gpt_sovits_split_text,
        )
    return Speaker()


def create_mortis_speaker(settings) -> GPTSoVITSSpeaker | None:
    """Create a Mortis TTS speaker if Mortis ref audio is configured.
    Falls back to the primary speaker if no Mortis-specific config is set.
    """
    if settings.tts_provider != "gpt_sovits":
        return None
    ref_wav = settings.mortis_ref_wav or settings.gpt_sovits_ref_wav
    if not ref_wav:
        return None
    return GPTSoVITSSpeaker(
        url=settings.gpt_sovits_url,
        text_lang=settings.gpt_sovits_text_lang,
        prompt_lang=settings.mortis_prompt_lang or settings.gpt_sovits_prompt_lang,
        prompt_text=settings.mortis_prompt_text or settings.gpt_sovits_prompt_text,
        ref_wav=ref_wav,
        speed=settings.gpt_sovits_speed,
        timeout=settings.gpt_sovits_timeout,
        split_text=settings.gpt_sovits_split_text,
    )
