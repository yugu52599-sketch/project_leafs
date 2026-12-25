import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import config, personality
from src.characters import CharacterPack


class VoiceKeywordTests(unittest.TestCase):
    KW = {"mortis": ["小莫", "墨提斯"], "mutsumi": ["小睦", "黄瓜"]}

    def test_detect_with_custom_keywords(self):
        self.assertEqual(personality.detect_voice_request("小莫在吗", self.KW), "mortis")
        self.assertEqual(personality.detect_voice_request("小睦在吗", self.KW), "mutsumi")
        self.assertIsNone(personality.detect_voice_request("今天天气不错", self.KW))

    def test_detect_default_keywords_backward_compatible(self):
        self.assertEqual(personality.detect_voice_request("小睦"), "mutsumi")
        self.assertEqual(personality.detect_voice_request("小莫"), "mortis")
        self.assertIsNone(personality.detect_voice_request("随便说点什么"))


class LoadCharacterSettingsTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self._old_cwd = os.getcwd()
        os.chdir(self.dir)
        (self.dir / "role_card.json").write_text(json.dumps({"content": "CARD"}), encoding="utf-8")
        (self.dir / "world_book.json").write_text(json.dumps({"content": "WB"}), encoding="utf-8")
        preset = {"prompts": [{"role": "system", "name": "P", "enabled": True, "content": "PRESET"}]}
        (self.dir / "presets").mkdir()
        (self.dir / "presets" / "preset_clean.json").write_text(json.dumps(preset), encoding="utf-8")

    def tearDown(self):
        os.chdir(self._old_cwd)
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_override_from_pack_and_missing_preset(self):
        env = {
            "OPENAI_API_KEY": "sk-test",
            "ROLE_CARD_PATH": "",
            "PRESET_JSON_PATH": "",
            "WORLD_BOOK_PATH": "",
            "L2D_MODEL_PATH": "",
            "TTS_PROVIDER": "pyttsx3",
            "GPT_SOVITS_REF_WAV": "",
            "MORTIS_REF_WAV": "",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            os.environ["PATH"] = os.environ.get("PATH", "")
            settings = config.load_settings()
        pack = CharacterPack(
            id="mutsumi",
            name="若叶睦",
            desktop={
                "role_card_path": "role_card.json",
                "world_book_path": "world_book.json",
                "preset_json_path": "presets/preset_clean.json",
                "live2d": {"model_path": "missing/model.json"},
            },
        )
        with mock.patch.dict(os.environ, env, clear=True):
            new = config.load_character_settings(settings, pack)
        self.assertIn("CARD", new.system_prompt)
        self.assertIn("WB", new.system_prompt)
        self.assertIn("PRESET", new.system_prompt)
        self.assertTrue(new.role_card_path.endswith("role_card.json"))
        self.assertTrue(new.preset_json_path.endswith("preset_clean.json"))
        pack2 = CharacterPack(
            id="mutsumi",
            name="若叶睦",
            desktop={"role_card_path": "role_card.json", "preset_json_path": "presets/nope.json"},
        )
        with mock.patch.dict(os.environ, env, clear=True):
            new2 = config.load_character_settings(settings, pack2)
        self.assertEqual(new2.preset_json_path, "")
        self.assertNotIn("PRESET", new2.system_prompt)


if __name__ == "__main__":
    unittest.main()
