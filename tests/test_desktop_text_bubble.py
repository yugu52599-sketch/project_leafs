import shutil
import tempfile
import unittest
from pathlib import Path

from src.desktop_ui import DesktopController


class FakeWindow:
    def __init__(self, char_ids, x=0, y=0, w=360, h=500):
        self.char_ids = list(char_ids)
        self.scripts = []
        self._x, self._y, self._w, self._h = x, y, w, h

    def run_js(self, script):
        self.scripts.append(script)

    def x(self):
        return self._x

    def y(self):
        return self._y

    def width(self):
        return self._w

    def height(self):
        return self._h


class FakeInputBar:
    def __init__(self):
        self.placeholder = None
        self.shown_at = None
        self.stop_mode = None

    def set_stop_mode(self, mode):
        self.stop_mode = mode

    def set_placeholder(self, text):
        self.placeholder = text

    def show_for(self, cx, cy):
        self.shown_at = (cx, cy)


class ControllerBubbleTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.win = FakeWindow(["mutsumi", "sakiko"], x=100, y=50, w=680, h=500)
        c = DesktopController.__new__(DesktopController)
        c._last_timestamp = -1
        c._chatting = False
        c._last_state = {}
        c._order = ["mutsumi", "sakiko"]
        c._windows = {"main": self.win}
        c._char_defs = {
            "mutsumi": {"id": "mutsumi", "name": "若叶睦"},
            "sakiko": {"id": "sakiko", "name": "丰川祥子"},
        }
        c._detached = set()
        c._command_path = self.dir / "commands.jsonl"
        c._cmd_read_pos = 0
        c._input_bar = FakeInputBar()
        c._max_detached = 0
        self.c = c

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _payload(self, ts, mutsumi, **extra):
        return {
            "timestamp": ts,
            "chatting": extra.get("chatting", False),
            "characters": {
                "mutsumi": mutsumi,
                "sakiko": {"status": "idle", "emotion": "", "voice": "sakiko"},
            },
        }

    def test_bubble_dispatched_on_new_text_id(self):
        self.c._apply_state_payload(
            self._payload(
                1, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "晚上好。", "text_id": 1}
            )
        )
        joined = "\n".join(self.win.scripts)
        self.assertIn('setLive2DBubble("mutsumi", "晚上好。")', joined)
        self.assertIn('setLive2DStatus("mutsumi", "speaking")', joined)

    def test_same_text_id_not_redispatched(self):
        self.c._apply_state_payload(
            self._payload(
                1, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "晚上好。", "text_id": 1}
            )
        )
        self.win.scripts.clear()
        self.c._apply_state_payload(
            self._payload(
                2, {"status": "idle", "emotion": "", "voice": "mutsumi", "text": "晚上好。", "text_id": 1}
            )
        )
        joined = "\n".join(self.win.scripts)
        self.assertNotIn("setLive2DBubble", joined)
        self.assertIn('setLive2DStatus("mutsumi", "idle")', joined)

    def test_new_text_id_replaces_bubble(self):
        self.c._apply_state_payload(
            self._payload(1, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "一", "text_id": 1})
        )
        self.win.scripts.clear()
        self.c._apply_state_payload(
            self._payload(2, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "二", "text_id": 2})
        )
        self.assertIn('setLive2DBubble("mutsumi", "二")', "\n".join(self.win.scripts))

    def test_chatting_flag_synced_only_on_change(self):
        self.c._apply_state_payload(
            self._payload(1, {"status": "idle", "emotion": "", "voice": "mutsumi"}, chatting=True)
        )
        self.assertIn("setLive2DChatting(true)", "\n".join(self.win.scripts))
        self.win.scripts.clear()
        self.c._apply_state_payload(
            self._payload(2, {"status": "idle", "emotion": "", "voice": "mutsumi"}, chatting=True)
        )
        self.assertNotIn("setLive2DChatting", "\n".join(self.win.scripts))

    def test_stale_timestamp_ignored(self):
        self.c._apply_state_payload(
            self._payload(5, {"status": "speaking", "emotion": "", "voice": "mutsumi", "text": "hi", "text_id": 1})
        )
        self.win.scripts.clear()
        self.c._apply_state_payload(
            self._payload(3, {"status": "idle", "emotion": "", "voice": "mutsumi", "text": "x", "text_id": 2})
        )
        self.assertEqual(self.win.scripts, [])

    def test_interrupt_clears_bubbles_for_all_chars(self):
        self.c._command_path.write_text('{"type":"interrupt"}\n', encoding="utf-8")
        self.c._apply_window_commands()
        joined = "\n".join(self.win.scripts)
        self.assertIn('clearLive2DBubble("mutsumi")', joined)
        self.assertIn('clearLive2DBubble("sakiko")', joined)

    def test_other_commands_still_work_without_interrupt(self):
        self.c._command_path.write_text('{"type":"toggle_awareness"}\n', encoding="utf-8")
        self.c._apply_window_commands()
        self.assertEqual(self.win.scripts, [])

    def test_char_click_anchors_input_to_slot(self):
        self.c._on_char_click("sakiko")
        self.assertEqual(self.c._input_bar.placeholder, "对 丰川祥子 说…")
        # slot 2 of 2 in a 680px window at x=100 → cx = 100 + 680*1.5/2 = 610; cy = 50 + 500 - 54 = 496
        self.assertEqual(self.c._input_bar.shown_at, (610, 496))
        self.assertEqual(self.c._input_bar.stop_mode, False)

    def test_char_click_text_input_action_reuses_slot_anchor(self):
        self.c._last_state = {"mutsumi": {"status": "speaking"}}
        self.c._handle_action("text_input", "mutsumi")
        self.assertEqual(self.c._input_bar.placeholder, "对 若叶睦 说…")
        self.assertEqual(self.c._input_bar.stop_mode, True)
        # slot 1 of 2 → cx = 100 + 680*0.5/2 = 270; cy = 496
        self.assertEqual(self.c._input_bar.shown_at, (270, 496))

    def test_replay_window_resends_full_state(self):
        self.c._last_state = {
            "mutsumi": {
                "status": "speaking",
                "emotion": "excited",
                "voice": "mutsumi",
                "text": "晚上好。",
                "text_id": 3,
            },
            "sakiko": {"status": "idle", "emotion": "", "voice": "sakiko", "text": "", "text_id": 0},
        }
        self.c._chatting = True
        self.c._replay_window(self.win)
        joined = "\n".join(self.win.scripts)
        self.assertIn('setLive2DStatus("mutsumi", "speaking")', joined)
        self.assertIn('setLive2DEmotion("mutsumi", "excited", "mutsumi")', joined)
        self.assertIn('setLive2DBubble("mutsumi", "晚上好。")', joined)
        self.assertIn("setLive2DChatting(true)", joined)
        self.assertNotIn('setLive2DBubble("sakiko"', joined)


if __name__ == "__main__":
    unittest.main()
