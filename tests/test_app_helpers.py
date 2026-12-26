import unittest
from pathlib import Path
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


class GroupChatAwarenessGuardTests(unittest.TestCase):
    def test_screen_awareness_only_reaches_primary_and_glance_turns(self):
        # 屏幕感知：主回应者总是带；她们闲聊只在带 GLANCE_MARKER 的那一轮带，
        # 其余闲聊/接话轮不带，避免每句都在分析屏幕。
        src = (Path(__file__).resolve().parent.parent / "src" / "app.py").read_text(encoding="utf-8")
        self.assertIn('turn_ctx["awareness"] = False', src)
        self.assertIn("GLANCE_MARKER", src)
        self.assertIn("cid == primary_cid", src)
        self.assertIn("awareness_on", src)


if __name__ == "__main__":
    unittest.main()
