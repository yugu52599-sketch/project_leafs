import threading
import time
import unittest
from types import SimpleNamespace

from src.prompt_helpers import build_user_text
from src.screen_awareness import AwarenessLoop, AwarenessState, ScreenAwareness

URL = "data:image/jpeg;base64,AAA"


def _settings(**overrides):
    base = dict(
        screen_awareness_enabled=True,
        screen_awareness_interval_seconds=45,
        screen_awareness_refresh_seconds=300,
        screen_awareness_stale_seconds=90,
        screen_awareness_diff_threshold=8,
        screen_awareness_max_history=5,
        screen_awareness_pause_fullscreen=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


class FakeVision:
    def __init__(self, text='{"activity":"写代码","app":"VS Code","details":"改 Python"}', fail=False, delay=0.0):
        self.text = text
        self.fail = fail
        self.delay = delay
        self.calls = []

    def reply(self, user_text, image_data_url=None, history=None, system_prompt=None):
        self.calls.append((user_text, image_data_url))
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise RuntimeError("vision down")
        return self.text


class LoopTests(unittest.TestCase):
    def _loop(self, vision, dhash_box, **setting_overrides):
        aw = ScreenAwareness(max_history=5)
        loop = AwarenessLoop(
            aw,
            vision,
            _settings(**setting_overrides),
            capture_dhash=lambda: dhash_box["v"],
            capture_data_url=lambda: URL,
        )
        return aw, loop

    def test_refresh_now_updates_awareness(self):
        vision = FakeVision()
        aw, loop = self._loop(vision, {"v": 0})
        self.assertTrue(loop.refresh_now())
        self.assertEqual(aw.current.activity, "写代码")
        self.assertEqual(aw.current.app, "VS Code")
        self.assertEqual(vision.calls[0][1], URL)

    def test_refresh_now_failure_keeps_old_state(self):
        vision = FakeVision()
        aw, loop = self._loop(vision, {"v": 0})
        loop.refresh_now()
        old = aw.current
        vision.fail = True
        self.assertFalse(loop.refresh_now())
        self.assertIs(aw.current, old)

    def test_poll_skips_unchanged_screen(self):
        vision = FakeVision()
        box = {"v": 0}
        aw, loop = self._loop(vision, box)
        self.assertTrue(loop.poll_once(now=1000.0))
        self.assertEqual(len(vision.calls), 1)
        self.assertFalse(loop.poll_once(now=1001.0))  # same dhash, no refresh due
        self.assertEqual(len(vision.calls), 1)

    def test_adaptive_backoff_delays_next_call(self):
        vision = FakeVision()
        box = {"v": 0}
        aw, loop = self._loop(vision, box)
        self.assertTrue(loop.poll_once(now=1000.0))
        self.assertEqual(loop.interval(), 90.0)  # same-activity backoff doubled
        box["v"] = 0xFFFF  # big change
        self.assertFalse(loop.poll_once(now=1050.0))  # too soon under backoff
        self.assertEqual(len(vision.calls), 1)
        self.assertTrue(loop.poll_once(now=1100.0))  # still changed, now due
        self.assertEqual(len(vision.calls), 2)

    def test_forced_refresh_when_unchanged(self):
        vision = FakeVision()
        aw, loop = self._loop(vision, {"v": 0})
        loop.poll_once(now=1000.0)
        self.assertTrue(loop.poll_once(now=1400.0))  # > refresh_seconds
        self.assertEqual(len(vision.calls), 2)

    def test_pause_blocks_calls(self):
        vision = FakeVision()
        aw, loop = self._loop(vision, {"v": 0})
        loop.pause()
        self.assertTrue(loop.paused)
        self.assertFalse(loop.refresh_now())
        self.assertFalse(loop.poll_once(now=1000.0))
        self.assertEqual(len(vision.calls), 0)
        loop.resume()
        self.assertFalse(loop.paused)
        self.assertTrue(loop.refresh_now())

    def test_refresh_now_timeout_keeps_old_state(self):
        vision = FakeVision(delay=1.5)
        aw, loop = self._loop(vision, {"v": 0})
        t0 = time.monotonic()
        self.assertFalse(loop.refresh_now(timeout=0.15))
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertIsNone(aw.current)

    def test_start_stop(self):
        vision = FakeVision()
        aw, loop = self._loop(vision, {"v": 0})
        loop.start()
        time.sleep(0.1)
        loop.stop()
        self.assertTrue(loop._thread is None or not loop._thread.is_alive())


class PromptHelpersTests(unittest.TestCase):
    def test_build_user_text_combines_parts(self):
        text = build_user_text("你好", "[你在旁边看到的]\n用户在写代码")
        self.assertIn("你好", text)
        self.assertIn("[你在旁边看到的]", text)

    def test_build_user_text_attached_and_self(self):
        text = build_user_text(
            "看看我屏幕",
            "",
            screen_attached=True,
            self_and_peers="屏幕上的绿色长发少女是你自己。",
        )
        self.assertIn("[附：你当前的屏幕截图]", text)
        self.assertIn("绿色长发少女", text)

    def test_build_user_text_plain(self):
        self.assertEqual(build_user_text("hi", ""), "hi")


if __name__ == "__main__":
    unittest.main()
