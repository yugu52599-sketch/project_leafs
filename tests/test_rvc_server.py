import base64
import io
import tempfile
import threading
import unittest
from pathlib import Path

import numpy as np
import requests
import soundfile as sf

from src.rvc_server import (
    RVCEngine,
    encode_wav_int16,
    extract_vc_audio,
    make_server,
    resolve_allowed_path,
    validate_convert_payload,
)


def _wav(sr=24000):
    buf = io.BytesIO()
    sf.write(buf, np.zeros(sr // 4, dtype="float32"), sr, format="WAV")
    return buf.getvalue()


class PureHelperTests(unittest.TestCase):
    def test_encode_wav_int16(self):
        out = encode_wav_int16(np.array([0.0, 0.5, -0.5], dtype="float32"), 24000)
        data, sr = sf.read(io.BytesIO(out), dtype="float32")
        self.assertEqual(sr, 24000)
        self.assertEqual(len(data), 3)
        self.assertAlmostEqual(float(data[1]), 0.5, places=2)

    def test_extract_vc_audio_shapes(self):
        arr = np.zeros(8, dtype="float32")
        audio, sr = extract_vc_audio(("Success.", (32000, arr)))
        self.assertEqual(sr, 32000)
        self.assertEqual(audio.shape, (8,))
        self.assertEqual(extract_vc_audio((32000, arr))[1], 32000)
        self.assertEqual(extract_vc_audio((arr, 32000))[1], 32000)
        self.assertEqual(extract_vc_audio(("Success.", arr, 32000))[1], 32000)
        with self.assertRaises(RuntimeError):
            extract_vc_audio(("Success.",))

    def test_validate_payload(self):
        with self.assertRaises(ValueError):
            validate_convert_payload([])
        with self.assertRaises(ValueError):
            validate_convert_payload({})
        with self.assertRaises(ValueError):
            validate_convert_payload({"audio_wav_b64": "x"})
        validate_convert_payload({"audio_wav_b64": "x", "model_path": "m.pth"})


class PathAllowlistTests(unittest.TestCase):
    def test_resolve_allowed_path(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "characters"
            good = root / "a" / "rvc" / "a.pth"
            good.parent.mkdir(parents=True)
            good.write_bytes(b"x")
            self.assertEqual(resolve_allowed_path(str(good), [root], suffix=".pth"), good.resolve())
            self.assertIsNone(resolve_allowed_path(str(Path(td) / "evil.pth"), [root], suffix=".pth"))
            self.assertIsNone(
                resolve_allowed_path(str(root / ".." / "evil.pth"), [root], suffix=".pth")
            )
            self.assertIsNone(resolve_allowed_path(str(good), [root], suffix=".index"))
            self.assertIsNone(resolve_allowed_path("relative/missing.pth", [root], suffix=".pth"))

    def test_engine_convert_rejects_outside_paths(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "characters"
            root.mkdir()
            engine = RVCEngine("RVC", device="cpu", tmp_dir=td, allowed_roots=[root])
            with self.assertRaises(ValueError):
                engine.convert({"audio_wav_b64": "eA==", "model_path": str(Path(td) / "evil.pth")})
            good = root / "a.pth"
            good.write_bytes(b"x")
            with self.assertRaises(RuntimeError):  # allowed path, but engine not loaded yet
                engine.convert({"audio_wav_b64": "eA==", "model_path": str(good)})


class FakeEngine:
    def __init__(self):
        self.calls = []

    def health(self):
        return {"ok": True, "device": "cpu", "models": ["m.pth"]}

    def convert(self, payload):
        self.calls.append(payload)
        if payload.get("model_path") == "boom":
            raise RuntimeError("boom")
        if payload.get("model_path") == "missing":
            raise ValueError("模型文件不存在")
        return _wav()


class HttpServerTests(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.server = make_server("127.0.0.1", 0, self.engine, log=lambda msg: None)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_health(self):
        r = requests.get(f"{self.base}/health", timeout=5)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    def test_unknown_route_404(self):
        self.assertEqual(requests.get(f"{self.base}/nope", timeout=5).status_code, 404)
        self.assertEqual(requests.post(f"{self.base}/nope", json={}, timeout=5).status_code, 404)

    def test_convert_ok(self):
        payload = {"audio_wav_b64": base64.b64encode(_wav()).decode(), "model_path": "m.pth"}
        r = requests.post(f"{self.base}/convert", json=payload, timeout=5)
        self.assertEqual(r.status_code, 200)
        self.assertIn("audio", r.headers.get("Content-Type", ""))
        self.assertEqual(len(self.engine.calls), 1)

    def test_convert_errors(self):
        r = requests.post(f"{self.base}/convert", json={}, timeout=5)
        self.assertEqual(r.status_code, 400)
        self.assertIn("error", r.json())
        payload = {"audio_wav_b64": base64.b64encode(_wav()).decode(), "model_path": "boom"}
        r = requests.post(f"{self.base}/convert", json=payload, timeout=5)
        self.assertEqual(r.status_code, 500)
        self.assertIn("boom", r.json()["error"])
        payload = {"audio_wav_b64": base64.b64encode(_wav()).decode(), "model_path": "missing"}
        r = requests.post(f"{self.base}/convert", json=payload, timeout=5)
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
