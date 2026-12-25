import types
import unittest

from src.desktop_ui import _CharWindow, _LeafBridge


class BridgeDelegationTests(unittest.TestCase):
    def test_bridge_forwards_to_window(self):
        calls = []

        class W:
            def drag_start(self, cid):
                calls.append(("drag_start", cid))

            def drag_by(self, dx, dy):
                calls.append(("drag_by", dx, dy))

            def drag_end(self):
                calls.append(("drag_end",))

            def on_text_submitted(self, cid, text):
                calls.append(("on_text_submitted", cid, text))

            def activate_pet_window(self):
                calls.append(("activate_pet_window",))

            def on_bridge_action(self, cid, act):
                calls.append(("on_bridge_action", cid, act))

            def on_menu_requested(self, cid):
                calls.append(("on_menu_requested", cid))

            def on_zoom_requested(self, d):
                calls.append(("on_zoom_requested", d))

            def on_hit_rects(self, raw):
                calls.append(("on_hit_rects", raw))

        b = _LeafBridge(W())
        b.dragStart("a")
        b.dragBy(1.5, -2.0)
        b.dragEnd()
        b.submitText("a", "晚上好。")
        b.activate()
        b.action("a", "text_input")
        b.menu("a")
        b.zoom("a", 1)
        b.setHitRects("[]")
        self.assertEqual(
            calls,
            [
                ("drag_start", "a"),
                ("drag_by", 1.5, -2.0),
                ("drag_end",),
                ("on_text_submitted", "a", "晚上好。"),
                ("activate_pet_window",),
                ("on_bridge_action", "a", "text_input"),
                ("on_menu_requested", "a"),
                ("on_zoom_requested", 1),
                ("on_hit_rects", "[]"),
            ],
        )


class HitRectHandlerTests(unittest.TestCase):
    def test_on_hit_rects_sets_ready_only_when_non_empty(self):
        fake = types.SimpleNamespace(_hit_rects=[], _hit_rects_ready=False)
        _CharWindow.on_hit_rects(fake, "[[1,2,3,4]]")
        self.assertEqual(fake._hit_rects, [(1.0, 2.0, 3.0, 4.0)])
        self.assertTrue(fake._hit_rects_ready)
        _CharWindow.on_hit_rects(fake, "[]")
        self.assertEqual(fake._hit_rects, [])
        self.assertFalse(fake._hit_rects_ready)
        _CharWindow.on_hit_rects(fake, "garbage")
        self.assertFalse(fake._hit_rects_ready)


if __name__ == "__main__":
    unittest.main()
