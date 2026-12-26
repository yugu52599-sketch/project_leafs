import unittest

from src.desktop_ui import webview_chromium_flags


class WebviewFlagsTests(unittest.TestCase):
    def test_flags(self):
        flags = webview_chromium_flags()
        for token in (
            "--process-per-site",
            "--renderer-process-limit=1",
            "--max-old-space-size=128",
            "--disable-gpu-compositing",
            "--disable-backgrounding-occluded-windows",
            "--disable-features=CalculateNativeWinOcclusion",
        ):
            self.assertIn(token, flags)
        # WebGL must stay GPU-accelerated: no bare --disable-gpu,
        # and low-end device mode (memory pressure) is no longer forced on.
        self.assertNotIn("--disable-gpu ", flags + " ")
        self.assertNotIn("--enable-low-end-device-mode", flags)


if __name__ == "__main__":
    unittest.main()
