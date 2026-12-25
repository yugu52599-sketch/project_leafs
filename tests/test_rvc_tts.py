import base64
import io
import os
import unittest
from unittest import mock

import numpy as np
import soundfile as sf

from src.rvc_tts import (
    RVCSpeaker,
    build_convert_payload,
    emotion_prosody,
    to_wav_bytes,
)


def _wav_bytes(seconds=0.25, sr=24000):
    buf = io.BytesIO()
    sf.write(buf, np.zeros(int(seconds * sr), dtype="float32"), sr, format="WAV")
    return buf.getvalue()


class EmotionProsodyTests(unittest.TestCase):
    base = {"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "pitch": "+0Hz", "volume": "+0%"}

    def test_normal_and_unknown_use_base(self):
        self.assertEqual(emotion_prosody("normal", self.base), self.base)
        self.assertEqual(emotion_prosody("weird", self.base), self.base)

    def test_offsets(self):
        self.assertEqual(emotion_prosody("excited", self.base)["rate"], "+8%")
        self.assertEqual(emotion_prosody("excited", self.base)["pitch"], "+4Hz")
        self.assertEqual(emotion_prosody("cold", self.base)["rate"], "-6%")
        self.assertEqual(emotion_prosody("cold", self.base)["pitch"], "-3Hz")
        self.assertEqual(emotion_prosody("doubt", self.base)["rate"], "-2%")
        self.assertEqual(emotion_prosody("doubt", self.base)["pitch"], "+5Hz")

    def test_offsets_add_to_configured_base(self):
        base = dict(self.base, rate="+5%", pitch="-2Hz")
        self.assertEqual(emotion_prosody("excited", base)["rate"], "+13%")
        self.assertEqual(emotion_prosody("excited", base)["pitch"], "+2Hz")


class ConvertPayloadTests(unittest.TestCase):
    def test_payload_fields_and_defaults(self):
        payload = build_convert_payload(
            b"wav",
            {
                "model_path": "characters/mutsumi/rvc/mutsumi.pth",
                "index_path": "characters/mutsumi/rvc/mutsumi.index",
                "f0_up_key": -2,
            },
        )
        self.assertEqual(base64.b64decode(payload["audio_wav_b64"]), b"wav")
        self.assertTrue(os.path.isabs(payload["model_path"]))
        self.assertTrue(payload["model_path"].endswith("mutsumi.pth"))
        self.assertTrue(payload["index_path"].endswith("mutsumi.index"))
        self.assertEqual(payload["pitch"], -2)
        self.assertEqual(payload["f0_method"], "rmvpe")
        self.assertEqual(payload["speaker_id"], 0)
        self.assertEqual(payload["index_rate"], 0.75)
        self.assertEqual(payload["rms_mix_rate"], 0.25)
        self.assertEqual(payload["protect"], 0.33)
        self.assertEqual(payload["filter_radius"], 3)

    def test_missing_index_is_empty(self):
        payload = build_convert_payload(b"wav", {"model_path": "m.pth"})
        self.assertEqual(payload["index_path"], "")


class ToWavBytesTests(unittest.TestCase):
    def test_wav_roundtrip(self):
        out = to_wav_bytes(_wav_bytes())
        data, sr = sf.read(io.BytesIO(out), dtype="float32")
        self.assertEqual(sr, 24000)
        self.assertGreater(len(data), 0)

    def test_non_audio_without_ffmpeg_raises_runtime_error(self):
        with mock.patch("src.rvc_tts._ffmpeg_to_wav", side_effect=RuntimeError("no ffmpeg")):
            with self.assertRaises(RuntimeError):
                to_wav_bytes(b"not audio")


class RVCSpeakerTests(unittest.TestCase):
    RVC = {
        "model_path": "characters/mutsumi/rvc/mutsumi.pth",
        "index_path": "",
        "f0_up_key": 0,
        "base_tts": {"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "pitch": "+0Hz", "volume": "+0%"},
    }

    def _speaker(self):
        return RVCSpeaker(
            rvc=dict(self.RVC),
            server_url="http://127.0.0.1:9890",
            timeout=30,
            edge_defaults={"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "pitch": "+0Hz", "volume": "+0%"},
        )

    def test_synthesize_edge_then_convert(self):
        wav = _wav_bytes()
        resp = mock.Mock(status_code=200, content=wav, text="")
        with mock.patch("src.rvc_tts._edge_synthesize", return_value=wav) as edge, \
             mock.patch("src.rvc_tts.requests.post", return_value=resp) as post:
            data, sr = self._speaker().synthesize("晚上好。")
        self.assertEqual(sr, 24000)
        self.assertEqual(edge.call_args[0][0], "晚上好。")
        self.assertEqual(edge.call_args[0][1]["rate"], "+0%")
        self.assertEqual(post.call_args[0][0], "http://127.0.0.1:9890/convert")
        self.assertIn("model_path", post.call_args[1]["json"])
        self.assertEqual(post.call_args[1]["timeout"], 30)

    def test_update_emotion_changes_prosody(self):
        wav = _wav_bytes()
        speaker = self._speaker()
        speaker.update_emotion({"emotion": "excited"})
        with mock.patch("src.rvc_tts._edge_synthesize", return_value=wav) as edge, \
             mock.patch("src.rvc_tts.requests.post", return_value=mock.Mock(status_code=200, content=wav, text="")):
            speaker.synthesize("太好了！")
        self.assertEqual(edge.call_args[0][1]["rate"], "+8%")
        self.assertEqual(edge.call_args[0][1]["pitch"], "+4Hz")

    def test_server_error_raises_runtime_error(self):
        resp = mock.Mock(status_code=500, content=b"", text='{"error":"boom"}')
        with mock.patch("src.rvc_tts._edge_synthesize", return_value=_wav_bytes()), \
             mock.patch("src.rvc_tts.requests.post", return_value=resp):
            with self.assertRaises(RuntimeError) as ctx:
                self._speaker().synthesize("你好")
        self.assertIn("RVC", str(ctx.exception))

    def test_edge_failure_raises_runtime_error(self):
        with mock.patch("src.rvc_tts._edge_synthesize", side_effect=OSError("offline")):
            with self.assertRaises(RuntimeError):
                self._speaker().synthesize("你好")

    def test_base_tts_overrides_edge_defaults(self):
        rvc = dict(self.RVC, base_tts={"voice": "zh-CN-XiaoyiNeural", "rate": "+3%"})
        speaker = RVCSpeaker(
            rvc=rvc, server_url="http://127.0.0.1:9890", timeout=30,
            edge_defaults={"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "pitch": "+0Hz", "volume": "+0%"},
        )
        wav = _wav_bytes()
        with mock.patch("src.rvc_tts._edge_synthesize", return_value=wav) as edge, \
             mock.patch("src.rvc_tts.requests.post", return_value=mock.Mock(status_code=200, content=wav, text="")):
            speaker.synthesize("你好")
        prosody = edge.call_args[0][1]
        self.assertEqual(prosody["voice"], "zh-CN-XiaoyiNeural")
        self.assertEqual(prosody["rate"], "+3%")
        self.assertEqual(prosody["pitch"], "+0Hz")

    def test_flag(self):
        self.assertTrue(RVCSpeaker.emotion_without_ref)


if __name__ == "__main__":
    unittest.main()
