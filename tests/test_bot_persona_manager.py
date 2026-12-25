import json
import shutil
import tempfile
import unittest
from pathlib import Path

from src.bot.persona_manager import PersonaManager


class BotPersonaManagerTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self._write("mutsumi", {
            "trigger_keywords": ["若叶睦"],
            "switch_notice": "……嗯。是我。",
            "role_card_path": "characters/mutsumi/role_card_bot.json",
            "base_prompt": "bp",
            "reply_mode": "dialogue",
            "supports_mortis_voice": True,
        })
        self._write("sakiko", {
            "trigger_keywords": ["小祥"],
            "base_prompt": "sp",
            "supports_mortis_voice": False,
        })
        nobot = self.base / "nobot"
        nobot.mkdir()
        (nobot / "character.json").write_text(
            json.dumps({"id": "nobot", "name": "N"}), encoding="utf-8"
        )
        (self.base / "manifest.json").write_text(json.dumps({"active": "mutsumi"}), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def _write(self, cid, bot):
        d = self.base / cid
        d.mkdir(parents=True)
        (d / "character.json").write_text(
            json.dumps({"id": cid, "name": cid.title(), "bot": bot, "agent": {}}, ensure_ascii=False),
            encoding="utf-8",
        )

    def test_load_and_switch(self):
        pm = PersonaManager(self.base)
        active = pm.load()
        self.assertEqual(active, "mutsumi")
        self.assertIn("mutsumi", pm.all_personas)
        self.assertIn("sakiko", pm.all_personas)
        self.assertNotIn("nobot", pm.all_personas)
        self.assertEqual(pm.active_persona.base_prompt, "bp")
        self.assertEqual(pm.active_persona.switch_notice, "……嗯。是我。")
        self.assertEqual(pm.active_persona.trigger_keywords, ["若叶睦"])
        self.assertTrue(pm.switch("sakiko"))
        manifest = json.loads((self.base / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["active"], "sakiko")
        pm2 = PersonaManager(self.base)
        self.assertEqual(pm2.load(), "sakiko")
        self.assertIsNone(pm2.active_persona.force_voice)
        self.assertFalse(pm2.switch("missing"))

    def test_build_system_prompt_uses_base_prompt(self):
        pm = PersonaManager(self.base)
        pm.load()
        prompt = pm._build_system_prompt()
        self.assertIn("bp", prompt)

    def test_real_project_characters_dir(self):
        root = Path(__file__).resolve().parent.parent
        pm = PersonaManager(root / "characters")
        active = pm.load()
        self.assertEqual(active, "mutsumi")
        self.assertTrue({"mutsumi", "sakiko"} <= set(pm.all_personas))
        self.assertNotIn("hushenfu", pm.all_personas)


if __name__ == "__main__":
    unittest.main()
