import unittest

from scripts.persona_eval import PROBES, check_reply


class PersonaEvalTests(unittest.TestCase):
    def test_brackets_flagged(self):
        issues = check_reply("（她笑了）你好")
        self.assertTrue(any("括号" in v for v in issues))

    def test_ai_self_disclosure_flagged(self):
        self.assertTrue(check_reply("作为AI我不能这样做"))

    def test_markdown_flagged(self):
        self.assertTrue(check_reply("**粗体**"))
        self.assertTrue(check_reply("# 标题"))
        self.assertTrue(check_reply("- 列表项"))

    def test_clean_dialogue_passes(self):
        self.assertEqual(check_reply("睦：嗯。哥哥辛苦了。"), [])
        self.assertEqual(check_reply("今天天气不错。"), [])

    def test_probes_present(self):
        self.assertGreaterEqual(len(PROBES), 12)
        self.assertTrue(all(p.get("text") for p in PROBES))


if __name__ == "__main__":
    unittest.main()
