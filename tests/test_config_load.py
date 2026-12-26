import os
import unittest
from unittest import mock

from src import config


BASE_ENV = {
    "OPENAI_API_KEY": "sk-test",
    "ACTIVE_CHARACTERS": "",
    "OPENAI_BASE_URL": "https://api.deepseek.com",
    "OPENAI_MODEL": "deepseek-flash",
    "ROLE_CARD_PATH": "",
    "PRESET_JSON_PATH": "world_book_template.json",
    "WORLD_BOOK_PATH": "",
    "TTS_PROVIDER": "pyttsx3",
    "GPT_SOVITS_REF_WAV": "",
    "MORTIS_REF_WAV": "",
    "L2D_MODEL_PATH": "",
    "ENABLE_DESKTOP_UI": "false",
}


class ConfigLoadTests(unittest.TestCase):
    def _load(self, extra=None):
        env = dict(BASE_ENV)
        env.update(extra or {})
        # neutralize the developer's local .env so assertions test pure defaults
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(config, "load_dotenv"):
            # clear=True removes PATH; keep a sane PATH for Path operations
            os.environ["PATH"] = os.environ.get("PATH", "")
            return config.load_settings()

    def test_defaults(self):
        s = self._load()
        self.assertEqual(s.llm_reasoning_effort, "none")
        self.assertEqual(s.active_characters, ["mutsumi", "sakiko"])
        self.assertIs(s.agent_enabled, False)
        self.assertEqual(s.screen_awareness_interval_seconds, 45)
        self.assertIs(s.screen_awareness_enabled, True)
        self.assertEqual(s.group_chime_probability, 0.35)
        self.assertEqual(s.group_chat_turn_gap, 0.8)
        self.assertEqual(s.tts_idle_stop_seconds, 600)
        self.assertEqual(s.max_onscreen_characters, 3)
        self.assertEqual(s.max_detached_windows, 1)
        self.assertIs(s.agent_require_approval, True)
        self.assertIs(s.tts_keep_alive, False)
        self.assertEqual(s.group_chat_trigger_keywords, ["你们聊聊", "你们说说话", "你们互相聊聊"])
        self.assertEqual(s.rvc_url, "http://127.0.0.1:9890")
        self.assertEqual(s.rvc_dir, "RVC")
        self.assertEqual(s.rvc_runtime_python, "RVC/.venv/Scripts/python.exe")
        self.assertEqual(s.rvc_device, "cuda:0")
        self.assertEqual(s.rvc_timeout, 120)
        self.assertEqual(s.edge_tts_voice, "zh-CN-XiaoxiaoNeural")
        self.assertEqual(s.edge_tts_rate, "+0%")
        self.assertEqual(s.edge_tts_pitch, "+0Hz")
        self.assertEqual(s.edge_tts_volume, "+0%")
        self.assertEqual(s.pet_scale, 1.0)

    def test_rvc_provider_default_and_custom(self):
        env = dict(BASE_ENV)
        env.pop("TTS_PROVIDER")
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(config, "load_dotenv"):
            os.environ["PATH"] = os.environ.get("PATH", "")
            self.assertEqual(config.load_settings().tts_provider, "rvc")
        with mock.patch.dict(os.environ, dict(BASE_ENV, TTS_PROVIDER="bogus"), clear=True), mock.patch.object(
            config, "load_dotenv"
        ):
            os.environ["PATH"] = os.environ.get("PATH", "")
            with self.assertRaises(ValueError):
                config.load_settings()
        s = self._load(
            {
                "TTS_PROVIDER": "rvc",
                "RVC_URL": "127.0.0.1:9890/",
                "PET_SCALE": "1.5",
            }
        )
        self.assertEqual(s.tts_provider, "rvc")
        self.assertEqual(s.rvc_url, "http://127.0.0.1:9890")
        self.assertEqual(s.pet_scale, 1.5)
        self.assertEqual(self._load({"PET_SCALE": "9"}) .pet_scale, 1.8)
        self.assertEqual(self._load({"PET_SCALE": "bad"}).pet_scale, 1.0)

    def test_removed_fields_absent(self):
        s = self._load()
        for attr in (
            "screen_vision_api_key",
            "stt_provider",
            "faster_whisper_device",
            "record_seconds",
            "gpt_sovits_prompt_lang",
            "gpt_sovits_prompt_text",
            "gpt_sovits_ref_wav",
            "mortis_ref_wav",
            "mortis_prompt_text",
            "mortis_prompt_lang",
        ):
            self.assertFalse(hasattr(s, attr), attr)

    def test_custom_values(self):
        s = self._load(
            {
                "ACTIVE_CHARACTERS": "mutsumi, sakiko",
                "LLM_REASONING_EFFORT": "low",
                "AGENT_ENABLED": "true",
                "AGENT_TRIGGER_KEYWORDS": "帮我, 干活",
                "GROUP_CHAT_TRIGGER_KEYWORDS": "聊聊吧",
                "SCREEN_AWARENESS_INTERVAL_SECONDS": "30",
                "TTS_KEEP_ALIVE": "1",
            }
        )
        self.assertEqual(s.active_characters, ["mutsumi", "sakiko"])
        self.assertEqual(s.llm_reasoning_effort, "low")
        self.assertIs(s.agent_enabled, True)
        self.assertEqual(s.agent_trigger_keywords, ["帮我", "干活"])
        self.assertEqual(s.group_chat_trigger_keywords, ["聊聊吧"])
        self.assertEqual(s.screen_awareness_interval_seconds, 30)
        self.assertIs(s.tts_keep_alive, True)

    def test_bot_settings_still_load(self):
        with mock.patch.dict(os.environ, BASE_ENV, clear=True), mock.patch.object(config, "load_dotenv"):
            b = config.load_bot_settings()
        self.assertEqual(b.ws_url, "ws://127.0.0.1:3001")
        self.assertIn(b.auto_reply_mode, ("chance", "continuous"))

    def test_invalid_numbers_fall_back_to_defaults(self):
        s = self._load(
            {
                "L2D_WINDOW_WIDTH": "abc",
                "L2D_WINDOW_HEIGHT": "",
                "L2D_WINDOW_X": "x",
                "MEMORY_TURNS": "many",
                "TTS_IDLE_STOP_SECONDS": "bad",
                "GROUP_CHAT_TURN_GAP": "oops",
                "GROUP_CHAT_MAX_ROUNDS": "",
                "RVC_TIMEOUT": "long",
            }
        )
        self.assertEqual(s.l2d_window_width, 360)
        self.assertEqual(s.l2d_window_height, 500)
        self.assertEqual(s.l2d_window_x, -1)
        self.assertEqual(s.memory_turns, 40)
        self.assertEqual(s.tts_idle_stop_seconds, 600)
        self.assertEqual(s.group_chat_turn_gap, 0.8)
        self.assertEqual(s.group_chat_max_rounds, 6)
        self.assertEqual(s.rvc_timeout, 120)

    def test_missing_optional_files_and_key_do_not_raise(self):
        env = dict(BASE_ENV)
        env.pop("OPENAI_API_KEY")
        env["L2D_MODEL_PATH"] = "characters/nope/live2d/missing/model.json"
        env["WORLD_BOOK_PATH"] = "missing_worldbook.json"
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(config, "load_dotenv"):
            s = config.load_settings()
        self.assertEqual(s.openai_api_key, "")
        # L2D_MODEL_PATH 是已移除的旧键：环境变量里的值不再生效
        self.assertNotIn("nope", s.l2d_model_path)
        self.assertEqual(s.world_book_path, "")


if __name__ == "__main__":
    unittest.main()
