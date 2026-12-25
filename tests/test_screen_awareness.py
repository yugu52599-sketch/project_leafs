import unittest

from src.screen_awareness import (
    AdaptiveBackoff,
    AwarenessState,
    SCREEN_AWARENESS_PROMPT,
    ScreenAwareness,
    build_injection,
    parse_awareness_response,
)


class ParseTests(unittest.TestCase):
    def test_parse_json_in_code_fence(self):
        text = '```json\n{"activity":"写代码","app":"VS Code","details":"在改 Python","mood_hint":"专注","notable":true}\n```'
        state = parse_awareness_response(text, now=100.0)
        self.assertIsNotNone(state)
        self.assertEqual(state.activity, "写代码")
        self.assertEqual(state.app, "VS Code")
        self.assertEqual(state.details, "在改 Python")
        self.assertEqual(state.mood_hint, "专注")
        self.assertTrue(state.notable)
        self.assertEqual(state.ts, 100.0)

    def test_parse_plain_text_fallback(self):
        state = parse_awareness_response("用户在写代码", now=5.0)
        self.assertIsNotNone(state)
        self.assertEqual(state.activity, "用户在写代码")
        self.assertEqual(state.app, "")

    def test_parse_empty_is_none(self):
        self.assertIsNone(parse_awareness_response("", now=1.0))
        self.assertIsNone(parse_awareness_response("   ", now=1.0))

    def test_prompt_mentions_json_fields(self):
        for word in ("activity", "app", "details", "mood_hint", "notable", "JSON"):
            self.assertIn(word, SCREEN_AWARENESS_PROMPT)


class InjectionTests(unittest.TestCase):
    def test_build_injection_none(self):
        self.assertEqual(build_injection(None, now=10.0), "")

    def test_build_injection_contains_age_and_activity(self):
        state = AwarenessState(ts=100.0, activity="写代码", app="VS Code", details="在改 Python")
        text = build_injection(state, now=145.0)
        self.assertIn("约 45 秒前", text)
        self.assertIn("写代码", text)
        self.assertIn("VS Code", text)
        self.assertIn("[你在旁边看到的]", text)

    def test_awareness_update_inject_and_clear(self):
        aw = ScreenAwareness(max_history=5)
        ok = aw.update_from_text(
            '{"activity":"写代码","app":"VS Code","details":"在改 Python","mood_hint":"专注","notable":true}',
            now=100.0,
        )
        self.assertTrue(ok)
        text = aw.inject_text(now=145.0)
        self.assertIn("约 45 秒前", text)
        self.assertIn("写代码", text)
        aw.clear()
        self.assertIsNone(aw.current)
        self.assertEqual(aw.inject_text(now=150.0), "")
        self.assertEqual(aw.history(), [])

    def test_history_capped(self):
        aw = ScreenAwareness(max_history=3)
        for i in range(5):
            aw.update(AwarenessState(ts=float(i), activity=f"act{i}"))
        hist = aw.history()
        self.assertEqual(len(hist), 3)
        self.assertEqual([h.activity for h in hist], ["act2", "act3", "act4"])


class BackoffTests(unittest.TestCase):
    def test_doubles_and_resets(self):
        b = AdaptiveBackoff(45.0)
        self.assertEqual(b.interval(), 45.0)
        b.record(True)
        self.assertEqual(b.interval(), 90.0)
        b.record(True)
        self.assertEqual(b.interval(), 180.0)
        b.record(True)
        self.assertEqual(b.interval(), 300.0)
        b.record(False)
        self.assertEqual(b.interval(), 45.0)


if __name__ == "__main__":
    unittest.main()
