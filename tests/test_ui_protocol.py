import unittest

from src import ui_protocol as p


class BubbleLingerTests(unittest.TestCase):
    def test_clamped(self):
        self.assertEqual(p.bubble_linger_ms(""), 8000)
        self.assertEqual(p.bubble_linger_ms("短句"), 8000)
        self.assertEqual(p.bubble_linger_ms("字" * 100), 15000)
        self.assertEqual(p.bubble_linger_ms("字" * 400), 30000)


class PillButtonsTests(unittest.TestCase):
    def test_single_character_disables_group_chat(self):
        self.assertEqual(
            p.pill_buttons(chatting=False, char_count=1),
            [("text_input", True), ("agent", True), ("group_chat", False), ("console", True), ("menu", True)],
        )

    def test_two_characters_enable_group_chat(self):
        self.assertEqual(p.pill_buttons(False, 2)[2], ("group_chat", True))

    def test_chatting_switches_to_stop_chat(self):
        self.assertEqual(p.pill_buttons(True, 2)[2], ("stop_chat", True))
        self.assertEqual(p.pill_buttons(True, 1)[2], ("stop_chat", True))


class HitRectTests(unittest.TestCase):
    def test_parse_hit_rects_skips_malformed(self):
        raw = '[[10,20,30,40],[0,0,5,5],[1,"x",2,3],[4,5]]'
        self.assertEqual(p.parse_hit_rects(raw), [(10.0, 20.0, 30.0, 40.0), (0.0, 0.0, 5.0, 5.0)])
        self.assertEqual(p.parse_hit_rects("not json"), [])
        self.assertEqual(p.parse_hit_rects(""), [])
        self.assertEqual(p.parse_hit_rects('{"a":1}'), [])

    def test_point_in_rects_inclusive_edges(self):
        rects = [(10.0, 10.0, 100.0, 50.0)]
        self.assertTrue(p.point_in_rects(10, 10, rects))
        self.assertTrue(p.point_in_rects(109, 59, rects))
        self.assertFalse(p.point_in_rects(110.5, 20, rects))
        self.assertFalse(p.point_in_rects(0, 0, []))


class ClickThroughTests(unittest.TestCase):
    def _kw(self, **over):
        base = dict(
            cursor=(300, 300),
            win_origin=(100, 100),
            rects=[(0.0, 0.0, 80.0, 120.0)],
            has_rects=True,
            dragging=False,
            input_open=False,
            enabled=True,
        )
        base.update(over)
        return base

    def test_outside_is_click_through(self):
        self.assertTrue(p.should_be_click_through(**self._kw()))

    def test_inside_is_interactive(self):
        self.assertFalse(p.should_be_click_through(**self._kw(cursor=(150, 150))))

    def test_no_rects_yet_stays_interactive(self):
        self.assertFalse(p.should_be_click_through(**self._kw(has_rects=False)))

    def test_dragging_input_open_disabled_lock_interactive(self):
        self.assertFalse(p.should_be_click_through(**self._kw(dragging=True)))
        self.assertFalse(p.should_be_click_through(**self._kw(input_open=True)))
        self.assertFalse(p.should_be_click_through(**self._kw(enabled=False)))


class DragStepTests(unittest.TestCase):
    def test_carries_fractional_remainder(self):
        ix, iy, acc = p.step_drag((0.0, 0.0), 0.4, -0.4)
        self.assertEqual((ix, iy), (0, 0))
        self.assertAlmostEqual(acc[0], 0.4)
        self.assertAlmostEqual(acc[1], -0.4)
        ix, iy, acc = p.step_drag(acc, 0.4, -0.4)
        self.assertEqual((ix, iy), (1, -1))
        self.assertAlmostEqual(acc[0], -0.2)
        self.assertAlmostEqual(acc[1], 0.2)


class ScaleAndWindowStateTests(unittest.TestCase):
    def test_clamp_scale(self):
        self.assertEqual(p.clamp_scale(0.2), 0.6)
        self.assertEqual(p.clamp_scale(3.0), 1.8)
        self.assertEqual(p.clamp_scale(1.0), 1.0)
        self.assertEqual(p.clamp_scale("bad"), 1.0)
        self.assertEqual(p.clamp_scale(float("nan")), 1.0)

    def test_scaled_window_size(self):
        self.assertEqual(p.scaled_window_size((360, 500), 1.0), (360, 500))
        self.assertEqual(p.scaled_window_size((360, 500), 1.5), (540, 750))
        self.assertEqual(p.scaled_window_size((680, 500), 0.75), (510, 375))

    def test_anchored_origin_keeps_bottom_center(self):
        origin = p.anchored_origin((100, 200), (360, 500), (540, 750))
        self.assertEqual(origin, (10, -50))
        self.assertEqual(origin[0] + 540 // 2, 100 + 360 // 2)
        self.assertEqual(origin[1] + 750, 200 + 500)

    def test_format_and_parse_window_state(self):
        raw = p.format_window_state(12, 34, 1.25)
        self.assertEqual(p.parse_window_state(raw), {"pos": (12, 34), "scale": 1.25})
        self.assertEqual(p.parse_window_state('{"main": [5, 6]}'), {"pos": (5, 6), "scale": None})
        self.assertEqual(p.parse_window_state("not json"), {"pos": None, "scale": None})
        self.assertEqual(
            p.parse_window_state('{"main": ["x", 1], "scale": "big"}'),
            {"pos": None, "scale": None},
        )
        # non-finite numbers must not crash int()/float() conversion
        self.assertEqual(
            p.parse_window_state('{"main": [Infinity, 1], "scale": NaN}'),
            {"pos": None, "scale": None},
        )
        self.assertEqual(
            p.parse_window_state('{"main": [1, 2], "scale": Infinity}'),
            {"pos": (1, 2), "scale": None},
        )

    def test_resolve_window_origin(self):
        screens = [(0, 0, 1920, 1080)]
        self.assertEqual(p.resolve_window_origin((10, 20), (500, 600), (360, 500), screens), (10, 20))
        self.assertEqual(p.resolve_window_origin((-1, -1), (500, 600), (360, 500), screens), (500, 600))
        self.assertEqual(p.resolve_window_origin((-1, -1), None, (360, 500), screens), (-1, -1))
        self.assertEqual(p.resolve_window_origin((-1, -1), (5000, 5000), (360, 500), screens), (1560, 580))
        self.assertEqual(p.resolve_window_origin((-1, -1), (-400, -600), (360, 500), screens), (0, 0))
        # partially visible positions count as intersecting and are kept as-is
        self.assertEqual(p.resolve_window_origin((-1, -1), (-300, -200), (360, 500), screens), (-300, -200))
        self.assertEqual(p.resolve_window_origin((-1, -1), (500, 600), (360, 500), []), (500, 600))


class MenuZoomActionsTests(unittest.TestCase):
    def test_zoom_actions_follow_agent(self):
        state = {"characters": {"a": {"status": "idle"}, "b": {"status": "idle"}}, "target": "a"}
        self.assertEqual(
            p.menu_actions(state)[:5], ["group_chat", "text_input", "agent", "zoom_in", "zoom_out"]
        )


if __name__ == "__main__":
    unittest.main()
