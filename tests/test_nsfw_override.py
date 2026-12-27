import os
import unittest
from pathlib import Path
from unittest import mock

from src import config
from src.bot.persona_manager import PersonaManager
from src.nsfw_prompt import finalize_system_prompt, load_nsfw_override

ROOT = Path(__file__).resolve().parent.parent
FULL_MARKER = "[NSFW 覆盖层 · 最高优先级]"


class NsfwOverrideTests(unittest.TestCase):
    def _compose(self):
        return config._compose_system_prompt(
            "默认提示",
            "角色卡内容",
            str(ROOT / "presets" / "preset_clean.json"),
            "世界书",
        )

    def test_override_file_has_required_directives(self):
        text = (ROOT / "prompts" / "nsfw_override.txt").read_text(encoding="utf-8")
        for needle in (
            FULL_MARKER,
            "不回避",
            "主动迎合",
            "不切黑场",
            "不承认自己是 AI",
            "第一人称",
            "保持角色身份",
            "不要只回",
            "4-8 句",
            "【用词与器官描写（成人文学向）】",
            "花穴",
            "花核",
            "肉棒",
            "巨根",
            "紧致",
            "泥泞",
            "成人文学",
            "粗俗俚语",
            "临床解剖词",
            "「我」和「你」",
            "第三人称",
        ):
            self.assertIn(needle, text)

    def test_composer_puts_override_last(self):
        with mock.patch.dict(os.environ, {"NSFW_MODE": "true"}):
            text = self._compose()
            override = load_nsfw_override()
        self.assertTrue(text.endswith(override))
        self.assertEqual(text.count(FULL_MARKER), 1)

    def test_composer_can_disable_override(self):
        with mock.patch.dict(os.environ, {"NSFW_MODE": "false"}):
            text = self._compose()
        self.assertNotIn(FULL_MARKER, text)

    def test_finalize_is_idempotent(self):
        with mock.patch.dict(os.environ, {"NSFW_MODE": "true"}):
            once = finalize_system_prompt("base")
            twice = finalize_system_prompt(once)
        self.assertEqual(once, twice)
        self.assertEqual(twice.count(FULL_MARKER), 1)

    def test_override_stays_last_after_memory_is_appended(self):
        with mock.patch.dict(os.environ, {"NSFW_MODE": "true"}):
            base = finalize_system_prompt("base")
            extended = finalize_system_prompt(base + "\n\n[memory]\nremembered")
            override = load_nsfw_override()
        self.assertTrue(extended.endswith(override))
        self.assertEqual(extended.count(FULL_MARKER), 1)
        self.assertLess(extended.index("[memory]"), extended.index(FULL_MARKER))

    def test_bot_persona_prompt_ends_with_override(self):
        with mock.patch.dict(os.environ, {"NSFW_MODE": "true"}):
            pm = PersonaManager(ROOT / "characters")
            pm.load()
            prompt = pm._build_system_prompt()
            override = load_nsfw_override()
        self.assertTrue(prompt.endswith(override))


if __name__ == "__main__":
    unittest.main()
