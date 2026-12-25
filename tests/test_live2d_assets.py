import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIBS = ROOT / "ui" / "libs"
HTML = (ROOT / "ui" / "live2d.html").read_text(encoding="utf-8")


class Live2DAssetsTests(unittest.TestCase):
    def test_libs_exist(self):
        for name in (
            "pixi.min.js",
            "live2d.min.js",
            "live2d.runtime.min.js",
            "cubism2.min.js",
            "cubism4.min.js",
            "live2dcubismcore.min.js",
        ):
            path = LIBS / name
            self.assertTrue(path.is_file(), name)
            self.assertGreater(path.stat().st_size, 2048, name)

    def test_html_references_libs(self):
        for name in (
            "pixi.min.js",
            "live2d.min.js",
            "live2d.runtime.min.js",
            "cubism2.min.js",
            "cubism4.min.js",
            "live2dcubismcore.min.js",
        ):
            self.assertIn(name, HTML)

    def test_html_exposes_js_api(self):
        for api in (
            "initChars",
            "setLive2DStatus",
            "setLive2DEmotion",
            "setLive2DMotion",
            "setLive2DLipEnvelope",
            "setLive2DGaze",
            "focusChar",
            "__LEAF_CHARS__",
        ):
            self.assertIn(api, HTML)

    def test_html_multi_model_options(self):
        self.assertIn("idleMotionGroup", HTML)
        self.assertIn("autoInteract", HTML)


if __name__ == "__main__":
    unittest.main()
