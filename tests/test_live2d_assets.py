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
            "live2dcubismcore.min.js",
            "qwebchannel.js",
        ):
            path = LIBS / name
            self.assertTrue(path.is_file(), name)
            self.assertGreater(path.stat().st_size, 2048, name)
        # standalone Cubism 2 / 4 bundles must not coexist with the index bundle
        self.assertFalse((LIBS / "cubism2.min.js").exists())
        self.assertFalse((LIBS / "cubism4.min.js").exists())

    def test_html_references_libs(self):
        for name in (
            "pixi.min.js",
            "live2d.min.js",
            "live2d.runtime.min.js",
            "live2dcubismcore.min.js",
            "qwebchannel.js",
        ):
            self.assertIn(f'./libs/{name}', HTML)
        # official docs: do not load the standalone cubism2/cubism4 bundles with index
        self.assertNotIn('src="./libs/cubism2.min.js"', HTML)
        self.assertNotIn('src="./libs/cubism4.min.js"', HTML)

    def test_runtime_cores_load_before_index_bundle(self):
        # cores must be defined before pixi-live2d-display index bundle runs
        self.assertLess(HTML.index('./libs/live2d.runtime.min.js'), HTML.index('./libs/live2d.min.js'))
        self.assertLess(HTML.index('./libs/live2dcubismcore.min.js'), HTML.index('./libs/live2d.min.js'))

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

    def test_html_script_order_with_qwebchannel(self):
        self.assertLess(HTML.index('./libs/qwebchannel.js'), HTML.index('new QWebChannel'))
        self.assertLess(HTML.index('./libs/live2d.min.js'), HTML.index('./libs/qwebchannel.js'))

    def test_html_exposes_bubble_and_interaction_api(self):
        for api in (
            "setLive2DBubble",
            "clearLive2DBubble",
            "setLive2DChatting",
            "dragStart",
            "dragBy",
            "dragEnd",
            "submitText",
            "focusLive2DInput",
            "focusLive2DAgentInput",
            "setHitRects",
            "zoom",
            "QWebChannel",
        ):
            self.assertIn(api, HTML)
        for cls in (".bubble", ".bubble-text", ".pill", "bubble-name", ".inputbox", ".pill .tip"):
            self.assertIn(cls, HTML)
        self.assertIn("wheel", HTML)

    def test_html_live2d_flicker_mitigations(self):
        # keep the WebGL buffer between frames and only apply defined expressions/motions
        self.assertIn("preserveDrawingBuffer: true", HTML)
        self.assertIn("hasExpressionName", HTML)
        self.assertIn("hasMotionGroup", HTML)
        # 5 models on one canvas: lower GPU cost + let Chromium restore a lost context
        self.assertIn('powerPreference: "high-performance"', HTML)
        self.assertIn("webglcontextlost", HTML)
        self.assertIn("antialias: false", HTML)

    def test_html_hover_input_box_and_custom_tooltips(self):
        self.assertIn('inputBox.className = "inputbox"', HTML)
        self.assertIn('classList.add("show")', HTML)
        self.assertIn('inputBox.classList.contains("show")', HTML)
        self.assertIn("function focusInput", HTML)
        self.assertIn("function submitInput", HTML)
        # tooltips are custom paper-colored spans, not native title tooltips
        self.assertIn('tip.className = "tip"', HTML)
        self.assertNotIn("btn.title", HTML)
        self.assertNotIn(".title =", HTML)

    def test_desktop_ui_has_no_qt_mouse_drag_overrides(self):
        src = (ROOT / "src" / "desktop_ui.py").read_text(encoding="utf-8")
        self.assertNotIn("_DragHandle", src)
        self.assertNotIn("_DragWebView", src)
        self.assertNotIn("def mouseMoveEvent", src)

    def test_desktop_ui_has_no_separate_input_window(self):
        src = (ROOT / "src" / "desktop_ui.py").read_text(encoding="utf-8")
        self.assertNotIn("_InputBar", src)
        self.assertNotIn("_on_char_click", src)
        self.assertIn('registerObject("leaf"', src)

    def test_desktop_ui_registers_bridge(self):
        src = (ROOT / "src" / "desktop_ui.py").read_text(encoding="utf-8")
        self.assertIn("QWebChannel", src)
        self.assertIn('registerObject("leaf"', src)
        self.assertIn("_ClickThroughWatcher", src)
        self.assertIn("WS_EX_TRANSPARENT", src)

    def test_html_console_pill_button(self):
        self.assertIn('makePillButton(id, "console", "terminal", "控制台")', HTML)
        self.assertIn("terminal:", HTML)
        self.assertIn("ConsoleWindow", (ROOT / "src" / "desktop_ui.py").read_text(encoding="utf-8"))

    def test_bubble_expands_with_text(self):
        self.assertIn("max-width: min(340px, calc(100% - 16px))", HTML)
        self.assertIn("function positionBubble", HTML)
        self.assertIn("h * 0.56", HTML)
        self.assertIn("positionBubble(id)", HTML)
        # old fixed small bubble must be gone
        self.assertNotIn("max-height: 112px", HTML)
        self.assertNotIn("min(240px", HTML)

    def test_bubble_double_click_burst(self):
        self.assertIn('addEventListener("dblclick"', HTML)
        self.assertIn("function burstBubble", HTML)
        self.assertIn("spawnBurstFx", HTML)
        self.assertIn(".bubble.bursting", HTML)
        self.assertIn("shard-fly", HTML)
        self.assertIn("bubble-burst", HTML)


if __name__ == "__main__":
    unittest.main()
