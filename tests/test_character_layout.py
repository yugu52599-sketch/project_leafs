import json
import unittest
from pathlib import Path

from src.characters import load_characters, voice_configs
from src.emotion_detector import detect_emotion_for_voice

ROOT = Path(__file__).resolve().parent.parent
CHARS = ROOT / "characters"


class CharacterLayoutTests(unittest.TestCase):
    def test_all_character_asset_paths_exist(self):
        packs = load_characters(CHARS)
        self.assertTrue({"mutsumi", "sakiko"} <= set(packs))
        self.assertNotIn("hushenfu", packs)
        for pack in packs.values():
            desktop = pack.desktop or {}
            for key in ("role_card_path", "world_book_path", "preset_json_path"):
                rel = desktop.get(key)
                if rel:
                    self.assertTrue((ROOT / rel).is_file(), f"{pack.id}.desktop.{key} -> {rel}")
            l2d_path = (desktop.get("live2d") or {}).get("model_path")
            if l2d_path:
                self.assertTrue(l2d_path.startswith(f"characters/{pack.id}/live2d/"), f"{pack.id}: {l2d_path}")
                self.assertTrue((ROOT / l2d_path).is_file(), f"{pack.id} live2d -> {l2d_path}")
            for voice in voice_configs(pack):
                gs = voice.gpt_sovits or {}
                for key in ("gpt_model_path", "sovits_model_path", "ref_wav"):
                    rel = gs.get(key)
                    if rel:
                        self.assertTrue((ROOT / rel).is_file(), f"{pack.id}.{voice.id}.{key} -> {rel}")
                if voice.emotion_ref_dir:
                    self.assertTrue((ROOT / voice.emotion_ref_dir).is_dir(), voice.emotion_ref_dir)
            bot = pack.bot or {}
            for key in ("role_card_path", "world_book_path", "preset_json_path"):
                rel = bot.get(key)
                if rel:
                    self.assertTrue((ROOT / rel).is_file(), f"{pack.id}.bot.{key} -> {rel}")

    def test_mutsumi_weights_layout(self):
        data = json.loads((CHARS / "mutsumi" / "character.json").read_text(encoding="utf-8"))
        voices = {v["id"]: v for v in data["desktop"]["voices"]}
        for vid in ("mutsumi", "mortis"):
            gs = voices[vid]["gpt_sovits"]
            self.assertIn(f"characters/mutsumi/tts/{vid}/", gs["gpt_model_path"])
            self.assertTrue(gs["gpt_model_path"].endswith(".ckpt"))
            self.assertTrue(gs["sovits_model_path"].endswith(".pth"))
            self.assertTrue(gs["ref_wav"].startswith(f"characters/mutsumi/tts/{vid}/"))
            self.assertEqual(voices[vid]["emotion_ref_dir"], f"characters/mutsumi/emotions/{vid}")

    def test_sakiko_has_desktop_and_bot_cards(self):
        data = json.loads((CHARS / "sakiko" / "character.json").read_text(encoding="utf-8"))
        self.assertEqual(data["desktop"]["role_card_path"], "characters/sakiko/role_card.json")
        self.assertEqual(data["bot"]["role_card_path"], "characters/sakiko/role_card_bot.json")
        desktop_card = json.loads((CHARS / "sakiko" / "role_card.json").read_text(encoding="utf-8"))
        titles = [s["title"] for s in desktop_card["sections"]]
        self.assertIn("与用户的关系", titles)
        self.assertIn("示例对话", titles)
        bot_card = json.loads((CHARS / "sakiko" / "role_card_bot.json").read_text(encoding="utf-8"))
        self.assertIn("群聊表现", [s["title"] for s in bot_card["sections"]])

    def test_emotion_refs_resolve_under_character_pack(self):
        for voice_mode in ("mutsumi", "mortis"):
            res = detect_emotion_for_voice("ありがとう、うれしい！", voice_mode)
            self.assertTrue(res["ref_wav"], voice_mode)
            self.assertIn(f"characters{chr(92)}mutsumi{chr(92)}emotions", str(Path(res["ref_wav"])))
            self.assertTrue(Path(res["ref_wav"]).is_file(), res["ref_wav"])

    def test_reference_texts_all_files_exist(self):
        base = CHARS / "mutsumi" / "emotions"
        entries = json.loads((base / "reference_texts.json").read_text(encoding="utf-8"))
        self.assertTrue(entries)
        for e in entries:
            self.assertTrue((base / e["file"].replace("\\", "/")).is_file(), e["file"])


if __name__ == "__main__":
    unittest.main()
