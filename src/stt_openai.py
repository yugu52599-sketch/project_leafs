from pathlib import Path

import requests


class OpenAITranscriber:
    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self._api_key = api_key
        self._base_url = base_url
        self._model = model

    def transcribe(self, wav_path: Path) -> str:
        url = f"{self._base_url}/v1/audio/transcriptions"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        with wav_path.open("rb") as audio_file:
            files = {"file": (wav_path.name, audio_file, "audio/wav")}
            data = {"model": self._model, "language": "zh"}
            response = requests.post(url, headers=headers, data=data, files=files, timeout=120)
        response.raise_for_status()
        payload = response.json()
        text = payload.get("text", "").strip()
        return text
