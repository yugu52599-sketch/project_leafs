import unittest

from src.desktop_ui import webview_chromium_flags


class WebviewFlagsTests(unittest.TestCase):
    def test_flags(self):
        flags = webview_chromium_flags()
        for token in (
            "--enable-low-end-device-mode",
            "--process-per-site",
            "--renderer-process-limit=1",
            "--max-old-space-size=64",
        ):
            self.assertIn(token, flags)
        self.assertNotIn("--disable-gpu", flags)


if __name__ == "__main__":
    unittest.main()
