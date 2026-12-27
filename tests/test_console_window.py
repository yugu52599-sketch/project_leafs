import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from src import console_window as cw


class ConsoleHelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_command_payload_and_line(self):
        self.assertIsNone(cw.console_command_payload("   "))
        self.assertIsNone(cw.format_command_line(""))
        self.assertEqual(
            cw.console_command_payload(" 你们聊聊 "),
            {"type": "console_input", "text": "你们聊聊"},
        )
        line = cw.format_command_line("整理桌面")
        self.assertEqual(json.loads(line), {"type": "console_input", "text": "整理桌面"})

    def test_guide_covers_core_commands(self):
        text = cw.guide_html()
        for needle in ("打字", "你们聊聊", "帮忙", "双击气泡", "退出"):
            self.assertIn(needle, text)
        self.assertIn("<table", text)

    def test_log_tail_incremental(self):
        path = self.tmp / "app.log"
        path.write_text("first\n", encoding="utf-8")
        tail = cw.LogTail()
        self.assertEqual(tail.read_new(path), "first\n")
        self.assertEqual(tail.read_new(path), "")
        with path.open("a", encoding="utf-8") as fp:
            fp.write("second\n")
        self.assertEqual(tail.read_new(path), "second\n")

    def test_log_tail_resets_on_truncate(self):
        path = self.tmp / "app.log"
        path.write_text("a long first line\n", encoding="utf-8")
        tail = cw.LogTail()
        tail.read_new(path)
        path.write_text("x\n", encoding="utf-8")
        self.assertEqual(tail.read_new(path), "x\n")

    def test_log_tail_handles_split_utf8(self):
        path = self.tmp / "app.log"
        raw = "你好".encode("utf-8")
        path.write_bytes(raw[:2])
        tail = cw.LogTail()
        self.assertEqual(tail.read_new(path), "")
        with path.open("ab") as fp:
            fp.write(raw[2:])
        self.assertEqual(tail.read_new(path), "你好")

    def test_log_tail_seek_end_skips_existing(self):
        path = self.tmp / "app.log"
        path.write_text("old\n", encoding="utf-8")
        tail = cw.LogTail()
        tail.seek_end(path)
        self.assertEqual(tail.read_new(path), "")
        with path.open("a", encoding="utf-8") as fp:
            fp.write("new\n")
        self.assertEqual(tail.read_new(path), "new\n")

    def test_log_tail_missing_file(self):
        self.assertEqual(cw.LogTail().read_new(self.tmp / "nope.log"), "")

    def test_read_log_tail(self):
        path = self.tmp / "app.log"
        path.write_text("\n".join(f"line-{i}" for i in range(200)) + "\n", encoding="utf-8")
        full = cw.read_log_tail(path, max_bytes=64_000)
        self.assertIn("line-0", full)
        small = cw.read_log_tail(path, max_bytes=40)
        self.assertNotIn("line-0", small)
        self.assertIn("line-199", small)
        # partial first line after slicing is dropped
        for line in small.splitlines():
            self.assertTrue(line.startswith("line-"), line)
        self.assertEqual(cw.read_log_tail(self.tmp / "nope.log"), "")

    def test_heartbeat_fresh(self):
        hb = self.tmp / "app_heartbeat"
        self.assertFalse(cw.heartbeat_fresh(hb, now=1000.0))
        hb.write_text("1000", encoding="utf-8")
        self.assertTrue(cw.heartbeat_fresh(hb, now=1005.0))
        self.assertFalse(cw.heartbeat_fresh(hb, now=1060.0))
        hb.write_text("not-a-number", encoding="utf-8")
        os.utime(hb, (1000.0, 1000.0))
        self.assertTrue(cw.heartbeat_fresh(hb, now=1001.0))
        self.assertFalse(cw.heartbeat_fresh(hb, now=1030.0))

    def test_geometry_roundtrip_and_validation(self):
        rect = (100, 200, 560, 620)
        self.assertEqual(cw.parse_geometry(cw.format_geometry(rect)), rect)
        self.assertIsNone(cw.parse_geometry("garbage"))
        self.assertIsNone(cw.parse_geometry("[1,2,3,4]"))
        self.assertIsNone(cw.parse_geometry('{"x":0,"y":0,"w":10,"h":10}'))

    def test_clamp_console_rect(self):
        screens = [(0, 0, 1920, 1080)]
        self.assertEqual(cw.clamp_console_rect((-500, -100, 560, 620), screens), (0, 0, 560, 620))
        self.assertEqual(cw.clamp_console_rect((1800, 900, 560, 620), screens), (1360, 460, 560, 620))
        self.assertEqual(cw.clamp_console_rect((5000, 5000, 560, 620), screens), (680, 230, 560, 620))
        # too small is bumped to the minimum
        self.assertEqual(cw.clamp_console_rect((0, 0, 100, 100), screens)[2:], cw.CONSOLE_MIN_SIZE)

    def test_console_target_rect(self):
        screens = [(0, 0, 1920, 1080)]
        near = cw.console_target_rect((500, 300), screens)
        self.assertEqual(near, (220, 83, 560, 620))
        saved = (100, 120, 700, 500)
        self.assertEqual(cw.console_target_rect((500, 300), screens, saved=saved), saved)
        # saved geometry off-screen is pulled back in
        pulled = cw.console_target_rect((500, 300), screens, saved=(5000, 5000, 700, 500))
        self.assertEqual(pulled, (610, 290, 700, 500))

    def test_expand_start_rect_centres_on_anchor_inside_target(self):
        target = (100, 100, 560, 620)
        start = cw.expand_start_rect(target, (380, 400))
        self.assertEqual(start, (226, 229, 308, 341))
        edge = cw.expand_start_rect(target, (0, 0))
        self.assertEqual(edge[:2], (100, 100))
        # start rect always stays inside the target rect
        sx, sy, sw, sh = start
        self.assertGreaterEqual(sx, 100)
        self.assertGreaterEqual(sy, 100)
        self.assertLessEqual(sx + sw, 100 + 560)
        self.assertLessEqual(sy + sh, 100 + 620)


if __name__ == "__main__":
    unittest.main()
