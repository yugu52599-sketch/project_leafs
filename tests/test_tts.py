import io
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np
import soundfile as sf

from src.tts_engine import GPTSoVITSSpeaker
from src.tts_manager import TTSManager


from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def _abs_path(rel: str) -> str:
    return str((_ROOT / rel).resolve())


def _wav_bytes(seconds=1.0, sr=16000):
    buf = io.BytesIO()
    sf.write(buf, np.zeros(int(seconds * sr), dtype="float32"), sr, format="WAV")
    return buf.getvalue()


def _settings(**overrides):
    base = dict(
        tts_provider="gpt_sovits",
        tts_enabled=True,
        gpt_sovits_url="http://127.0.0.1:9880",
        gpt_sovits_text_lang="zh",
        gpt_sovits_speed=1.0,
        gpt_sovits_timeout=180,
        gpt_sovits_split_text=False,
        gpt_sovits_api_dir="api_dir",
        gpt_sovits_runtime_python="python.exe",
        gpt_sovits_model_pth="m.pth",
        gpt_sovits_model_ckpt="m.ckpt",
        tts_idle_stop_seconds=600,
        tts_keep_alive=False,
        rvc_url="http://127.0.0.1:9890",
        rvc_dir="RVC",
        rvc_runtime_python="RVC/.venv/Scripts/python.exe",
        rvc_device="cuda:0",
        rvc_timeout=120,
        edge_tts_voice="zh-CN-XiaoxiaoNeural",
        edge_tts_rate="+0%",
        edge_tts_pitch="+0Hz",
        edge_tts_volume="+0%",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


class FakeProc:
    def __init__(self):
        self.terminated = False

    def terminate(self):
        self.terminated = True


class FakeResp:
    def __init__(self, ok=True):
        self.ok = ok

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError("HTTP 500")


class SynthesizeTests(unittest.TestCase):
    def test_synthesize_returns_array_and_sr(self):
        sp = GPTSoVITSSpeaker(url="http://127.0.0.1:9880")
        with mock.patch.object(sp, "_request_audio", return_value=_wav_bytes()):
            data, sr = sp.synthesize("你好")
        self.assertEqual(sr, 16000)
        self.assertEqual(data.shape, (16000,))


class TTSManagerTests(unittest.TestCase):
    def test_ensure_running_launches_when_port_closed(self):
        state = {"open": False}
        launched = []

        def launcher(settings):
            launched.append(settings)
            state["open"] = True
            return FakeProc()

        m = TTSManager(_settings(), process_launcher=launcher, port_checker=lambda h, p: state["open"])
        self.assertTrue(m.ensure_running(timeout=2.0))
        self.assertEqual(len(launched), 1)

    def test_ensure_running_skips_launch_when_open(self):
        launched = []
        m = TTSManager(
            _settings(),
            process_launcher=lambda s: launched.append(s),
            port_checker=lambda h, p: True,
        )
        self.assertTrue(m.ensure_running())
        self.assertEqual(launched, [])

    def test_ensure_running_gives_up(self):
        m = TTSManager(
            _settings(),
            process_launcher=lambda s: FakeProc(),
            port_checker=lambda h, p: False,
        )
        self.assertFalse(m.ensure_running(timeout=0.25))

    def test_switch_model_dedupes_and_posts(self):
        m = TTSManager(_settings(), port_checker=lambda h, p: True)
        with mock.patch("requests.post", return_value=FakeResp()) as post:
            self.assertTrue(m.switch_model("a.pth", "a.ckpt"))
            self.assertTrue(m.switch_model("a.pth", "a.ckpt"))
            self.assertEqual(post.call_count, 1)
            self.assertTrue(post.call_args.args[0].endswith("/set_model"))
            self.assertEqual(
                post.call_args.kwargs["json"],
                {"gpt_model_path": _abs_path("a.pth"), "sovits_model_path": _abs_path("a.ckpt")},
            )
            self.assertTrue(m.switch_model("b.pth", "b.ckpt"))
            self.assertEqual(post.call_count, 2)

    def test_switch_model_failure(self):
        m = TTSManager(_settings(), port_checker=lambda h, p: True)
        with mock.patch("requests.post", side_effect=RuntimeError("down")):
            self.assertFalse(m.switch_model("a.pth", "a.ckpt"))

    def test_stop_if_idle(self):
        proc = FakeProc()
        state = {"open": False}

        def launcher(s):
            state["open"] = True
            return proc

        m = TTSManager(_settings(), process_launcher=launcher, port_checker=lambda h, p: state["open"])
        self.assertTrue(m.ensure_running(timeout=2.0))
        m.note_activity(now=1000.0)
        self.assertFalse(m.stop_if_idle(now=1500.0))
        self.assertFalse(proc.terminated)
        self.assertTrue(m.stop_if_idle(now=1700.0))
        self.assertTrue(proc.terminated)

    def test_keep_alive_never_stops(self):
        proc = FakeProc()
        state = {"open": False}

        def launcher(s):
            state["open"] = True
            return proc

        m = TTSManager(
            _settings(tts_keep_alive=True),
            process_launcher=launcher,
            port_checker=lambda h, p: state["open"],
        )
        self.assertTrue(m.ensure_running(timeout=2.0))
        m.note_activity(now=0.0)
        self.assertFalse(m.stop_if_idle(now=100000.0))
        self.assertFalse(proc.terminated)

    def test_default_launch_gpt_sovits_command(self):
        m = TTSManager(_settings())
        with mock.patch("src.tts_manager.subprocess.Popen") as popen:
            m._default_launch(m._settings)
        cmd = popen.call_args[0][0]
        self.assertEqual(cmd[0], _abs_path("python.exe"))
        self.assertEqual(cmd[1], "api.py")
        self.assertEqual(cmd[cmd.index("-s") + 1], _abs_path("m.pth"))
        self.assertEqual(cmd[cmd.index("-g") + 1], _abs_path("m.ckpt"))
        # per-voice reference audio/text is sent with each request, not at launch
        self.assertNotIn("-dr", cmd)
        self.assertNotIn("-dt", cmd)
        self.assertNotIn("-dl", cmd)
        # no console window when the app runs without one
        self.assertIn("creationflags", popen.call_args.kwargs)

    def test_speaker_for_voice_and_missing(self):
        m = TTSManager(_settings(), port_checker=lambda h, p: True)
        voice = {
            "id": "mutsumi",
            "gpt_sovits": {
                "gpt_model_path": "m.pth",
                "sovits_model_path": "m.ckpt",
                "ref_wav": "voice/x.wav",
                "prompt_text": "hello",
                "prompt_lang": "ja",
            },
        }
        with mock.patch("requests.post", return_value=FakeResp()):
            sp = m.speaker_for(voice)
        self.assertIsInstance(sp, GPTSoVITSSpeaker)
        self.assertEqual(sp._ref_wav, _abs_path("voice/x.wav"))
        self.assertEqual(sp._prompt_text, "hello")
        self.assertIsNone(m.speaker_for({"id": "sakiko", "gpt_sovits": None}))

    def test_speaker_for_switches_weights_between_voices(self):
        m = TTSManager(_settings(), port_checker=lambda h, p: True)
        mutsumi = {
            "id": "mutsumi",
            "gpt_sovits": {"gpt_model_path": "a.pth", "sovits_model_path": "a.ckpt", "ref_wav": "a.wav"},
        }
        mortis = {
            "id": "mortis",
            "gpt_sovits": {"gpt_model_path": "b.pth", "sovits_model_path": "b.ckpt", "ref_wav": "b.wav"},
        }
        with mock.patch("requests.post", return_value=FakeResp()) as post:
            m.speaker_for(mutsumi)
            m.speaker_for(mortis)
            m.speaker_for(mortis)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[1].kwargs["json"]["gpt_model_path"], _abs_path("b.pth"))


class TTSManagerRvcTests(unittest.TestCase):
    def test_ensure_running_rvc_uses_health_checker(self):
        calls = []

        def health(url):
            calls.append(url)
            return len(calls) >= 2  # first check fails, after launch succeeds

        launched = []
        m = TTSManager(
            _settings(tts_provider="rvc"),
            process_launcher=lambda s: launched.append(s) or FakeProc(),
            health_checker=health,
        )
        self.assertTrue(m.ensure_running(timeout=1.0))
        self.assertEqual(len(launched), 1)
        self.assertEqual(calls[0], "http://127.0.0.1:9890")

    def test_ensure_running_rvc_skips_launch_when_healthy(self):
        launched = []
        m = TTSManager(
            _settings(tts_provider="rvc"),
            process_launcher=lambda s: launched.append(s) or FakeProc(),
            health_checker=lambda url: True,
        )
        self.assertTrue(m.ensure_running())
        self.assertEqual(launched, [])

    def test_ensure_running_rvc_missing_runtime_returns_false(self):
        launched = []
        m = TTSManager(
            _settings(tts_provider="rvc", rvc_runtime_python=""),
            process_launcher=lambda s: launched.append(s) or FakeProc(),
            health_checker=lambda url: False,
        )
        self.assertFalse(m.ensure_running(timeout=0.1))
        self.assertEqual(launched, [])

    def test_speaker_for_rvc(self):
        from src.rvc_tts import RVCSpeaker

        voice = {
            "id": "v",
            "rvc": {"model_path": "characters/mutsumi/rvc/mutsumi.pth", "base_tts": {"rate": "+2%"}},
        }
        m = TTSManager(_settings(tts_provider="rvc"))
        sp = m.speaker_for(voice)
        self.assertIsInstance(sp, RVCSpeaker)
        self.assertEqual(sp._base_tts["rate"], "+2%")
        self.assertEqual(sp._base_tts["voice"], "zh-CN-XiaoxiaoNeural")
        self.assertEqual(sp._server_url, "http://127.0.0.1:9890")
        self.assertIsNone(m.speaker_for({"id": "v", "rvc": None}))
        self.assertIsNone(m.speaker_for({"id": "v"}))

    def test_speaker_for_rvc_ignores_gpt_voices(self):
        m = TTSManager(_settings(tts_provider="rvc"))
        self.assertIsNone(m.speaker_for({"id": "v", "gpt_sovits": {"ref_wav": "a.wav"}}))

    def test_default_launch_rvc_command(self):
        m = TTSManager(_settings(tts_provider="rvc"))
        with mock.patch("src.tts_manager.subprocess.Popen") as popen:
            m._default_launch(m._settings)
        cmd = popen.call_args[0][0]
        self.assertEqual(cmd[0], _abs_path("RVC/.venv/Scripts/python.exe"))
        self.assertTrue(cmd[1].endswith("rvc_server.py"))
        self.assertEqual(cmd[cmd.index("--port") + 1], "9890")
        self.assertEqual(cmd[cmd.index("--device") + 1], "cuda:0")
        self.assertEqual(cmd[cmd.index("--rvc-dir") + 1], _abs_path("RVC"))
        self.assertIn("creationflags", popen.call_args.kwargs)

    def test_rvc_stop_if_idle(self):
        proc = FakeProc()
        state = {"ok": False}

        def launcher(s):
            state["ok"] = True
            return proc

        m = TTSManager(
            _settings(tts_provider="rvc"),
            process_launcher=launcher,
            health_checker=lambda url: state["ok"],
        )
        self.assertTrue(m.ensure_running(timeout=0.05))
        m.note_activity(now=1000.0)
        self.assertFalse(m.stop_if_idle(now=1500.0))
        self.assertTrue(m.stop_if_idle(now=1700.0))
        self.assertTrue(proc.terminated)

    def test_rvc_ensure_running_timeout_terminates_spawned_proc(self):
        proc = FakeProc()
        m = TTSManager(
            _settings(tts_provider="rvc"),
            process_launcher=lambda s: proc,
            health_checker=lambda url: False,
        )
        self.assertFalse(m.ensure_running(timeout=0.05))
        self.assertTrue(proc.terminated)
        self.assertIsNone(m._proc)


if __name__ == "__main__":
    unittest.main()
