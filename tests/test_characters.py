import json
import shutil
import tempfile
import unittest
from pathlib import Path

from src.characters import (
    CharacterPack,
    VoiceConfig,
    active_packs,
    build_self_recognition,
    load_characters,
    memory_path,
    voice_configs,
)


def _write_char(base: Path, cid: str, **overrides):
    d = base / cid
    d.mkdir(parents=True, exist_ok=True)
    data = {
        "format": "character-v1",
        "id": cid,
        "name": overrides.get("name", cid.upper()),
        "aliases": overrides.get("aliases", [cid]),
        "accent_color": overrides.get("accent_color", "#5F7355"),
        "self_description": overrides.get("self_description", f"{cid}的外观"),
        "desktop": overrides.get(
            "desktop",
            {"voices": [{"id": "v1", "display_name": "V1", "default": True, "trigger_keywords": ["hi"]}]},
        ),
        "bot": overrides.get("bot", {"trigger_keywords": ["botkw"]}),
        "agent": overrides.get("agent", {"role": "companion", "tools": []}),
    }
    (d / "character.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return d


class CharactersTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_load_characters(self):
        _write_char(self.dir, "a")
        _write_char(self.dir, "b", self_description="蓝色双马尾的少女")
        packs = load_characters(self.dir)
        self.assertEqual(set(packs), {"a", "b"})
        a = packs["a"]
        self.assertIsInstance(a, CharacterPack)
        self.assertEqual(a.name, "A")
        self.assertEqual(a.aliases, ["a"])
        self.assertIsNotNone(a.desktop)
        self.assertIsNotNone(a.bot)
        self.assertEqual(a.agent.get("role"), "companion")
        self.assertEqual(a.root, self.dir / "a")

    def test_bad_or_mismatched_skipped(self):
        _write_char(self.dir, "ok")
        d = self.dir / "broken"
        d.mkdir()
        (d / "character.json").write_text("{not json", encoding="utf-8")
        _write_char(self.dir, "wrong", **{"name": "W"})
        bad = self.dir / "wrong" / "character.json"
        data = json.loads(bad.read_text(encoding="utf-8"))
        data["id"] = "other"
        bad.write_text(json.dumps(data), encoding="utf-8")
        packs = load_characters(self.dir)
        self.assertEqual(list(packs), ["ok"])

    def test_active_packs_order_and_missing(self):
        _write_char(self.dir, "a")
        _write_char(self.dir, "b")
        packs = active_packs(self.dir, ["b", "a", "missing", "b"])
        self.assertEqual([p.id for p in packs], ["b", "a"])

    def test_build_self_recognition(self):
        _write_char(self.dir, "a", name="若叶睦", self_description="绿色长发的少女")
        _write_char(self.dir, "b", name="丰川祥子", self_description="蓝色双马尾的少女")
        packs = active_packs(self.dir, ["a", "b"])
        text = build_self_recognition(packs)
        self.assertIn("绿色长发的少女是你自己（若叶睦）", text)
        self.assertIn("蓝色双马尾的少女是丰川祥子，你的同伴", text)

    def test_build_self_recognition_for_secondary_character(self):
        _write_char(self.dir, "a", name="若叶睦", self_description="绿色长发的少女")
        _write_char(self.dir, "b", name="丰川祥子", self_description="蓝色双马尾的少女")
        packs = active_packs(self.dir, ["a", "b"])
        text = build_self_recognition(packs, self_id="b")
        self.assertIn("蓝色双马尾的少女是你自己（丰川祥子）", text)
        self.assertIn("绿色长发的少女是若叶睦，你的同伴", text)

    def test_build_self_recognition_single(self):
        _write_char(self.dir, "a", name="若叶睦", self_description="绿色长发的少女")
        text = build_self_recognition(active_packs(self.dir, ["a"]))
        self.assertIn("绿色长发的少女是你自己", text)
        self.assertNotIn("同伴", text)

    def test_voice_configs(self):
        _write_char(self.dir, "a")
        pack = load_characters(self.dir)["a"]
        voices = voice_configs(pack)
        self.assertEqual(len(voices), 1)
        self.assertIsInstance(voices[0], VoiceConfig)
        self.assertEqual(voices[0].trigger_keywords, ["hi"])
        self.assertTrue(voices[0].default)

    def test_memory_path(self):
        p = memory_path(Path("runtime"), "mutsumi")
        self.assertEqual(p, Path("runtime") / "memories" / "mutsumi.json")

    def test_real_project_characters(self):
        root = Path(__file__).resolve().parent.parent
        packs = load_characters(root / "characters")
        self.assertIn("mutsumi", packs)
        self.assertIn("sakiko", packs)
        self.assertNotIn("hushenfu", packs)
        self.assertEqual(packs["mutsumi"].agent.get("role"), "lead")
        self.assertGreaterEqual(len(voice_configs(packs["mutsumi"])), 2)

    def test_voice_configs_parses_rvc(self):
        desktop = {
            "voices": [
                {
                    "id": "v1",
                    "default": True,
                    "rvc": {
                        "model_path": "characters/a/rvc/v1.pth",
                        "index_path": "",
                        "base_tts": {"voice": "zh-CN-XiaoxiaoNeural"},
                    },
                },
                {"id": "v2", "rvc": "bad"},
            ]
        }
        _write_char(self.dir, "a", desktop=desktop)
        voices = voice_configs(load_characters(self.dir)["a"])
        self.assertEqual(voices[0].rvc["model_path"], "characters/a/rvc/v1.pth")
        self.assertIsNone(voices[1].rvc)

    def test_real_project_rvc_voices(self):
        from src.characters import voice_keyword_map

        root = Path(__file__).resolve().parent.parent
        packs = load_characters(root / "characters")
        for v in voice_configs(packs["mutsumi"]):
            self.assertIsNotNone(v.rvc, v.id)
            self.assertTrue(v.rvc["model_path"].startswith("characters/mutsumi/rvc/"), v.id)
        sakiko = voice_configs(packs["sakiko"])
        self.assertEqual([v.id for v in sakiko], ["sakiko"])
        self.assertTrue(sakiko[0].default)
        self.assertEqual(sakiko[0].trigger_keywords, [])
        self.assertIsNotNone(sakiko[0].rvc)
        self.assertNotIn("sakiko", voice_keyword_map([packs["mutsumi"], packs["sakiko"]]))


if __name__ == "__main__":
    unittest.main()
