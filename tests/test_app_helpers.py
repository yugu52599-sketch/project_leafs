import unittest
from pathlib import Path
from types import SimpleNamespace

from src.app_helpers import parse_input, route_user_input, should_auto_selfchat


class AppHelpersTests(unittest.TestCase):
    def _settings(self):
        return SimpleNamespace(group_chat_trigger_keywords=["你们聊聊"])

    def test_parse_input(self):
        s = self._settings()
        self.assertEqual(parse_input("q", s), ("quit", ""))
        self.assertEqual(parse_input("t 你好", s), ("text", "你好"))
        self.assertEqual(parse_input("text 你好", s), ("text", "你好"))
        self.assertEqual(parse_input("随便聊聊", s), ("text", "随便聊聊"))
        # Chat text is never turned into an agent task; the desktop 「帮忙」
        # button is the only way to arm agent mode.
        self.assertEqual(parse_input("/w 做个事", s), ("text", "/w 做个事"))
        self.assertEqual(parse_input("帮我整理文件", s), ("text", "帮我整理文件"))

    def test_route_user_input_only_uses_agent_when_armed(self):
        # Ordinary chat containing 帮我/帮忙 must stay chat when not armed.
        self.assertEqual(
            route_user_input("帮我整理文件", armed=False, agent_enabled=True),
            ("text", "帮我整理文件"),
        )
        # Clicking 帮忙 arms exactly one following input as the task.
        self.assertEqual(
            route_user_input("整理下载文件夹", armed=True, agent_enabled=True),
            ("work", "整理下载文件夹"),
        )
        self.assertEqual(
            route_user_input("/w 整理下载文件夹", armed=True, agent_enabled=True),
            ("work", "整理下载文件夹"),
        )
        # Disabled agent never arms; empty input is ignored.
        self.assertEqual(
            route_user_input("整理下载文件夹", armed=True, agent_enabled=False),
            ("text", "整理下载文件夹"),
        )
        self.assertEqual(
            route_user_input("   ", armed=True, agent_enabled=True), ("ignore", "")
        )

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

    def test_agent_is_button_armed_not_keyword_triggered(self):
        src = (Path(__file__).resolve().parent.parent / "src" / "app.py").read_text(encoding="utf-8")
        self.assertIn("_arm_agent", src)
        self.assertIn("_route_user_input", src)
        self.assertNotIn("_is_work_intent", src)
        self.assertNotIn("agent_trigger_keywords", src)


if __name__ == "__main__":
    unittest.main()
