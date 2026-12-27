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

    def test_emotion_ref_dir_supports_other_characters(self):
        import shutil
        import tempfile

        d = Path(tempfile.mkdtemp())
        try:
            base = d / "emotions"
            (base / "uika" / "excited").mkdir(parents=True)
            wav = base / "uika" / "excited" / "excited1.wav"
            wav.write_bytes(b"RIFF0000WAVE")
            (base / "reference_texts.json").write_text(
                json.dumps(
                    [
                        {"character": "uika", "emotion": "excited", "file": "uika/excited/excited1.wav", "text": "うれしい！"},
                        {"character": "uika", "emotion": "normal", "file": "uika/normal/n1.wav", "text": "normal"},
                        {"bad": "entry"},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            res = detect_emotion_for_voice("ありがとう、うれしい！", "uika", emotion_ref_dir=str(base / "uika"))
            self.assertEqual(res["emotion"], "excited")
            self.assertTrue(res["ref_wav"].endswith("excited1.wav"))
            self.assertEqual(res["prompt_text"], "うれしい！")
        finally:
            shutil.rmtree(d, ignore_errors=True)


class ManaPackTests(unittest.TestCase):
    def test_mana_pack_has_cards_live2d_and_voice(self):
        packs = load_characters(CHARS)
        self.assertIn("mana", packs)
        data = json.loads((CHARS / "mana" / "character.json").read_text(encoding="utf-8"))
        self.assertEqual(data["id"], "mana")
        self.assertEqual(data["desktop"]["role_card_path"], "characters/mana/role_card.json")
        self.assertEqual(data["bot"]["role_card_path"], "characters/mana/role_card_bot.json")
        self.assertTrue((CHARS / "mana" / "live2d" / "018_sumimi" / "index.json").is_file())
        self.assertTrue((CHARS / "mana" / "live2d" / "018_general" / "motions" / "idle01.mtn").is_file())
        self.assertTrue((CHARS / "mana" / "live2d" / "018_general" / "expressions" / "mana_idle01.exp.json").is_file())
        voices = voice_configs(packs["mana"])
        self.assertEqual(len(voices), 1)
        self.assertEqual(voices[0].id, "mana")
        self.assertTrue(voices[0].default)
        self.assertTrue((ROOT / voices[0].gpt_sovits["gpt_model_path"]).is_file())
        self.assertTrue((ROOT / voices[0].gpt_sovits["sovits_model_path"]).is_file())
        self.assertTrue((ROOT / voices[0].gpt_sovits["ref_wav"]).is_file())
        desktop_titles = [
            s["title"]
            for s in json.loads((CHARS / "mana" / "role_card.json").read_text(encoding="utf-8"))["sections"]
        ]
        for title in (
            "核心身份", "原作背景", "性格与行为规则", "说话风格",
            "与用户的关系", "对重要人物的态度", "敏感话题", "示例对话",
            "行为边界与反 OOC", "亲密与迎合",
        ):
            self.assertIn(title, desktop_titles)
        bot_titles = [
            s["title"]
            for s in json.loads((CHARS / "mana" / "role_card_bot.json").read_text(encoding="utf-8"))["sections"]
        ]
        for title in ("核心身份", "经历", "性格", "说话风格", "与用户的关系", "人际关系", "敏感话题", "群聊表现", "行为边界", "亲密与迎合"):
            self.assertIn(title, bot_titles)


class MyGOPackTests(unittest.TestCase):
    NEW_IDS = ("anon", "tomori", "taki", "soyo", "rana")

    def test_mygo_packs_have_cards_live2d_and_rvc(self):
        packs = load_characters(CHARS)
        for cid in self.NEW_IDS:
            self.assertIn(cid, packs)
            data = json.loads((CHARS / cid / "character.json").read_text(encoding="utf-8"))
            self.assertEqual(data["id"], cid)
            self.assertEqual(data["desktop"]["role_card_path"], f"characters/{cid}/role_card.json")
            self.assertEqual(data["desktop"]["preset_json_path"], "presets/preset_clean.json")
            self.assertEqual(data["bot"]["role_card_path"], f"characters/{cid}/role_card_bot.json")
            l2d_path = data["desktop"]["live2d"]["model_path"]
            self.assertTrue(l2d_path.startswith(f"characters/{cid}/live2d/"), l2d_path)
            self.assertTrue((ROOT / l2d_path).is_file(), l2d_path)
            voices = voice_configs(packs[cid])
            self.assertEqual(len(voices), 1)
            self.assertTrue(voices[0].default)
            self.assertIsNotNone(voices[0].rvc)
            self.assertTrue((ROOT / voices[0].rvc["model_path"]).is_file())
            self.assertTrue((ROOT / voices[0].rvc["index_path"]).is_file())
            self.assertIsNotNone(voices[0].gpt_sovits)
            self.assertTrue((ROOT / voices[0].gpt_sovits["gpt_model_path"]).is_file())
            self.assertTrue((ROOT / voices[0].gpt_sovits["sovits_model_path"]).is_file())
            self.assertTrue((ROOT / voices[0].gpt_sovits["ref_wav"]).is_file())
            for card in ("role_card.json", "role_card_bot.json"):
                card_data = json.loads((CHARS / cid / card).read_text(encoding="utf-8"))
                self.assertEqual(card_data["format"], "role-card-v1")
                self.assertTrue(card_data["sections"])

    def test_mygo_desktop_cards_have_required_sections(self):
        for cid in self.NEW_IDS:
            card = json.loads((CHARS / cid / "role_card.json").read_text(encoding="utf-8"))
            sections = {s["title"]: s["content"] for s in card["sections"]}
            for title in (
                "核心身份", "原作背景", "性格与行为规则", "说话风格",
                "与用户的关系", "对重要人物的态度", "敏感话题", "示例对话",
                "行为边界与反 OOC", "亲密与迎合",
            ):
                self.assertIn(title, sections, f"{cid}.{title}")
            self.assertIn("恋人", sections["与用户的关系"])
            self.assertIn("用户", sections["与用户的关系"])

    def test_mygo_bot_cards_have_required_sections(self):
        for cid in self.NEW_IDS:
            card = json.loads((CHARS / cid / "role_card_bot.json").read_text(encoding="utf-8"))
            titles = [s["title"] for s in card["sections"]]
            for title in (
                "核心身份", "经历", "性格", "说话风格", "与用户的关系", "人际关系",
                "敏感话题", "群聊表现", "行为边界", "亲密与迎合",
            ):
                self.assertIn(title, titles, f"{cid}.{title}")


class MujicaLineupTests(unittest.TestCase):
    NEW_IDS = ("uika", "umiri", "nyamu")

    def test_new_packs_have_cards_and_gpt_sovits_voice(self):
        packs = load_characters(CHARS)
        for cid in self.NEW_IDS:
            self.assertIn(cid, packs)
            data = json.loads((CHARS / cid / "character.json").read_text(encoding="utf-8"))
            self.assertEqual(data["id"], cid)
            self.assertEqual(data["desktop"]["role_card_path"], f"characters/{cid}/role_card.json")
            self.assertEqual(data["desktop"]["preset_json_path"], "presets/preset_clean.json")
            self.assertEqual(data["bot"]["role_card_path"], f"characters/{cid}/role_card_bot.json")
            voices = voice_configs(packs[cid])
            self.assertEqual(len(voices), 1)
            self.assertTrue(voices[0].default)
            self.assertIsNotNone(voices[0].gpt_sovits)
            self.assertTrue(
                voices[0].gpt_sovits["gpt_model_path"].startswith(f"characters/{cid}/tts/{cid}/")
            )
            for card in ("role_card.json", "role_card_bot.json"):
                card_data = json.loads((CHARS / cid / card).read_text(encoding="utf-8"))
                self.assertEqual(card_data["format"], "role-card-v1")
                self.assertTrue(card_data["sections"])

    def test_all_new_desktop_cards_center_on_the_user(self):
        for cid in self.NEW_IDS:
            card = json.loads((CHARS / cid / "role_card.json").read_text(encoding="utf-8"))
            sections = {s["title"]: s["content"] for s in card["sections"]}
            for title in ("核心身份", "原作背景", "性格与行为规则", "说话风格", "与用户的关系", "示例对话", "行为边界与反 OOC"):
                self.assertIn(title, sections, f"{cid}.{title}")
            rel = sections["与用户的关系"]
            self.assertIn("恋人", rel)
            self.assertIn("用户", rel)

    def test_uika_prioritizes_user_over_sakiko(self):
        card = json.loads((CHARS / "uika" / "role_card.json").read_text(encoding="utf-8"))
        sections = {s["title"]: s["content"] for s in card["sections"]}
        rel = sections["与用户的关系"]
        self.assertIn("第一位永远是用户", rel)
        self.assertIn("第二位才是祥子", rel)
        self.assertIn("小祥", rel)
        self.assertLess(rel.index("第一位永远是用户"), rel.index("第二位才是祥子"))
        self.assertIn("用户 ＞ 祥子", sections["行为边界与反 OOC"])
        bot = json.loads((CHARS / "uika" / "role_card_bot.json").read_text(encoding="utf-8"))
        bot_rel = {s["title"]: s["content"] for s in bot["sections"]}["与用户的关系"]
        self.assertIn("最前面", bot_rel)
        self.assertIn("排在用户之后", bot_rel)

    def test_umiri_and_nyamu_put_user_first(self):
        for cid, phrase in (("umiri", "排在第一位"), ("nyamu", "排在第一位")):
            card = json.loads((CHARS / cid / "role_card.json").read_text(encoding="utf-8"))
            rel = {s["title"]: s["content"] for s in card["sections"]}["与用户的关系"]
            self.assertIn(phrase, rel, cid)
            self.assertIn("恋人", rel, cid)


if __name__ == "__main__":
    unittest.main()
