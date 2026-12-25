import unittest
from types import SimpleNamespace

from src.app_helpers import parse_input, parse_work_prefix, should_auto_selfchat


class AppHelpersTests(unittest.TestCase):
    def _settings(self):
        return SimpleNamespace(group_chat_trigger_keywords=["你们聊聊"])

    def test_parse_work_prefix(self):
        self.assertEqual(parse_work_prefix("/w 帮我整理文件"), (True, "帮我整理文件"))
        self.assertEqual(parse_work_prefix("/w"), (False, "/w"))
        self.assertEqual(parse_work_prefix("帮我看看"), (False, "帮我看看"))

    def test_parse_input(self):
        s = self._settings()
        self.assertEqual(parse_input("q", s), ("quit", ""))
        self.assertEqual(parse_input("t 你好", s), ("text", "你好"))
        self.assertEqual(parse_input("text 你好", s), ("text", "你好"))
        self.assertEqual(parse_input("/w 做个事", s), ("work", "做个事"))
        self.assertEqual(parse_input("随便聊聊", s), ("text", "随便聊聊"))

    def test_should_auto_selfchat(self):
        self.assertTrue(should_auto_selfchat(now=100, next_at=90, n_chars=2))
        self.assertFalse(should_auto_selfchat(now=80, next_at=90, n_chars=2))
        self.assertFalse(should_auto_selfchat(now=100, next_at=90, n_chars=1))
        self.assertFalse(should_auto_selfchat(now=100, next_at=None, n_chars=2))


if __name__ == "__main__":
    unittest.main()
