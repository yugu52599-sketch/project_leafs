import unittest

from src.ui_protocol import assign_windows, parse_command_line, window_size_for


class UiProtocolTests(unittest.TestCase):
    def test_assign_windows_none_detached(self):
        self.assertEqual(assign_windows(["a", "b"], set()), {"main": ["a", "b"]})

    def test_assign_windows_some_detached(self):
        self.assertEqual(
            assign_windows(["a", "b"], {"a"}),
            {"main": ["b"], "detached:a": ["a"]},
        )

    def test_assign_windows_all_detached(self):
        out = assign_windows(["a"], {"a"})
        self.assertNotIn("main", out)
        self.assertEqual(out, {"detached:a": ["a"]})

    def test_window_size_for(self):
        self.assertEqual(window_size_for(1), (360, 500))
        self.assertEqual(window_size_for(2), (680, 500))
        self.assertEqual(window_size_for(0), (360, 500))

    def test_parse_command_line(self):
        self.assertIsNone(parse_command_line("not json"))
        self.assertIsNone(parse_command_line(""))
        self.assertIsNone(parse_command_line("   "))
        self.assertEqual(
            parse_command_line('{"type":"text","text":"hi"}'),
            {"type": "text", "text": "hi"},
        )


if __name__ == "__main__":
    unittest.main()
