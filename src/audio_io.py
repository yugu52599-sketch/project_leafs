from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf


def record_wav(output_path: Path, seconds: int, sample_rate: int, audio_input_device_index: int = -1) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(seconds * sample_rate)
    print(f"[录音] 开始录音 {seconds} 秒...")
    audio = sd.rec(
        frames,
        samplerate=sample_rate,
        channels=1,
        dtype=np.float32,
        device=_mic_device_arg(audio_input_device_index),
    )
    sd.wait()
    sf.write(output_path.as_posix(), audio, sample_rate)
    print("[录音] 已保存。")
    return output_path


def _mic_device_arg(audio_input_device_index: int) -> int | None:
    if audio_input_device_index >= 0:
        return audio_input_device_index
    return None


def record_wav_with_voice_trigger(
    output_path: Path,
    sample_rate: int,
    trigger_threshold: float,
    silence_threshold: float,
    silence_seconds: float,
    max_record_seconds: int,
    listen_timeout_seconds: int,
    audio_input_device_index: int = -1,
    voice_level_debug: bool = True,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    chunk_seconds = 0.2
    chunk_frames = int(sample_rate * chunk_seconds)
    silence_chunks_limit = max(1, int(silence_seconds / chunk_seconds))
    max_chunks = max(1, int(max_record_seconds / chunk_seconds))
    timeout_chunks = max(1, int(listen_timeout_seconds / chunk_seconds))

    print("[监听] 等待你说话...")
    chunks: list[np.ndarray] = []
    speaking_started = False
    silence_chunks = 0
    waited_chunks = 0
    device_arg = _mic_device_arg(audio_input_device_index)

    while True:
        chunk = sd.rec(
            chunk_frames,
            samplerate=sample_rate,
            channels=1,
            dtype=np.float32,
            device=device_arg,
        )
        sd.wait()
        rms = float(np.sqrt(np.mean(np.square(chunk))))

        if not speaking_started:
            waited_chunks += 1
            if voice_level_debug and waited_chunks % 25 == 0:
                print(f"[监听] 当前音量={rms:.4f}，触发阈值={trigger_threshold:.4f}")
            if rms >= trigger_threshold:
                speaking_started = True
                chunks.append(chunk.copy())
                print("[监听] 检测到语音，开始录音...")
            elif waited_chunks >= timeout_chunks:
                raise TimeoutError("长时间未检测到语音输入。")
            continue

        chunks.append(chunk.copy())
        if rms < silence_threshold:
            silence_chunks += 1
        else:
            silence_chunks = 0

        if silence_chunks >= silence_chunks_limit:
            break
        if len(chunks) >= max_chunks:
            break

    audio = np.concatenate(chunks, axis=0)
    sf.write(output_path.as_posix(), audio, sample_rate)
    print("[录音] 已保存。")
    return output_path
