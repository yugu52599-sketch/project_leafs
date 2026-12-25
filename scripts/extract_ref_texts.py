#!/usr/bin/env python3
"""Transcribe all reference audio files in voice/ using faster-whisper.
Outputs reference texts for GPT-SoVITS prompt_text config.
"""
from __future__ import annotations

from pathlib import Path

from faster_whisper import WhisperModel


VOICE_DIR = Path(__file__).resolve().parent.parent / "voice"
MODEL_SIZE = "medium"
DEVICE = "cuda"  # change to "cpu" if no GPU
COMPUTE_TYPE = "float16"  # "int8" for CPU


def main() -> None:
    model = WhisperModel(MODEL_SIZE, device=DEVICE, compute_type=COMPUTE_TYPE)

    wav_files = sorted(VOICE_DIR.rglob("*.wav"))
    print(f"找到 {len(wav_files)} 个音频文件\n")

    results: list[dict] = []

    for wav in wav_files:
        rel = wav.relative_to(VOICE_DIR)
        print(f"[转录] {rel} ...", end=" ", flush=True)
        segments, _ = model.transcribe(str(wav), language="ja")
        text = "".join(seg.text for seg in segments).strip()
        print(text)

        # Parse: voice/{character}/{emotion}/{file}
        parts = rel.parts
        character = parts[0] if len(parts) >= 1 else "unknown"
        emotion = parts[1] if len(parts) >= 2 else "unknown"
        filename = parts[2] if len(parts) >= 3 else "unknown"

        results.append({
            "file": str(rel),
            "character": character,
            "emotion": emotion,
            "filename": filename,
            "text": text,
        })

    # ── Print summary ──────────────────────────────────────
    print("\n" + "=" * 60)
    print("转录结果汇总")
    print("=" * 60)

    for r in results:
        print(f"\n  [{r['character']}] [{r['emotion']}] {r['filename']}")
        print(f"  文本: {r['text']}")

    # ── Write to JSON for later use ─────────────────────────
    output_path = VOICE_DIR / "reference_texts.json"
    import json
    output_path.write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n已保存到: {output_path}")


if __name__ == "__main__":
    main()
