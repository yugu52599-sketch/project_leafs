from pathlib import Path


class FasterWhisperTranscriber:
    def __init__(
        self,
        model_size: str = "medium",
        device: str = "cpu",
        compute_type: str = "int8",
        model_path: str = "",
    ) -> None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "未安装 faster-whisper 依赖，请先运行 pip install faster-whisper。"
            ) from exc

        # model_path (local directory) takes priority over model_size (HF name)
        model_ref = model_path if model_path else model_size
        self._model = WhisperModel(model_ref, device=device, compute_type=compute_type)

    def transcribe(self, wav_path: Path) -> str:
        segments, _info = self._model.transcribe(
            str(wav_path),
            language="zh",
            beam_size=5,
            vad_filter=True,
            vad_parameters=dict(
                min_silence_duration_ms=500,
            ),
        )
        parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        return " ".join(parts)
