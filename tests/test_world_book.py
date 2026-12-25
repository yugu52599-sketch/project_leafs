import json
import unittest
from pathlib import Path

from src import config

ROOT = Path(__file__).resolve().parent.parent
WB = ROOT / "world_book_mygo_mujica.json"


class WorldBookTests(unittest.TestCase):
    def _data(self):
        return json.loads(WB.read_text(encoding="utf-8"))

    def test_structure(self):
        data = self._data()
        self.assertEqual(data["format"], "world-book-v2")
        secs = data["sections"]
        ids = [s["id"] for s in secs]
        self.assertEqual(len(ids), len(set(ids)))
        for s in secs:
            self.assertTrue(s["title"].strip(), s.get("id"))
            self.assertTrue(s["content"].strip(), s.get("id"))
            self.assertTrue(s.get("category"), s.get("id"))
        cats = {s["category"] for s in secs}
        self.assertTrue({"guide", "history", "mygo", "mujica", "character", "setting", "quote"} <= cats)

    def test_covers_both_series(self):
        data = self._data()
        ids = {s["id"] for s in data["sections"]}
        for i in range(1, 14):
            self.assertIn(f"mygo-{i:02d}", ids)
            self.assertIn(f"mujica-{i:02d}", ids)
        all_text = "\n".join(s["content"] for s in data["sections"])
        for name in (
            "高松灯", "千早爱音", "长崎爽世", "椎名立希", "要楽奈",
            "丰川祥子", "若叶睦", "三角初华", "八幡海铃", "祐天寺若麦",
            "CRYCHIC", "春日影", "迷子", "Mortis", "祝你幸福",
        ):
            self.assertIn(name, all_text)

    def test_known_facts_and_boundaries(self):
        secs = self._data()["sections"]
        by_id = {s["id"]: s["content"] for s in secs}
        titles = {s["id"]: s["title"] for s in secs}
        self.assertIn("我从来没觉得玩乐队开心过", by_id["crychic"])
        self.assertIn("我是来结束这支乐队的", by_id["mygo-10"])
        self.assertIn("春日影", by_id["mygo-07"])
        self.assertIn("睦从一开始就不存在", by_id["mujica-08"])
        self.assertIn("多头的野兽", titles["mujica-08"])
        self.assertIn("初音", by_id["mujica-11"])
        self.assertIn("不确定", titles["uncertain"])
        self.assertIn("未明确", by_id["uncertain"])
        self.assertIn("陽だまり", by_id["songs"])

    def test_loads_through_context_loader(self):
        text = config._load_context_text(str(WB))
        self.assertIn("高松灯", text)
        self.assertIn("Ave Mujica", text)
        self.assertLess(len(text), 40000)

    def test_template_loads(self):
        text = config._load_context_text(str(ROOT / "world_book_template.json"))
        self.assertIn("时间线", text)

    def test_character_packs_point_to_existing_world_book(self):
        for cid in ("mutsumi", "sakiko"):
            data = json.loads((ROOT / "characters" / cid / "character.json").read_text(encoding="utf-8"))
            for section in ("desktop", "bot"):
                block = data.get(section)
                if not isinstance(block, dict):
                    continue
                wb = block.get("world_book_path")
                if wb:
                    self.assertTrue((ROOT / wb).is_file(), f"{cid}.{section} -> {wb}")


if __name__ == "__main__":
    unittest.main()
