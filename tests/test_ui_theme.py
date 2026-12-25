import re
import unittest

from src import ui_theme


class UiThemeTests(unittest.TestCase):
    def test_colors(self):
        c = ui_theme.COLORS
        self.assertEqual(c["paper"].upper(), "#F7F3EA")
        self.assertEqual(c["paper_raised"].upper(), "#FBF9F2")
        self.assertEqual(c["paper_preview"].upper(), "#EFEAD9")
        self.assertEqual(c["hover"].upper(), "#EDE7D7")
        self.assertEqual(c["ink"].upper(), "#2B2A26")
        self.assertEqual(c["muted"].upper(), "#8B8778")
        self.assertEqual(c["line"].upper(), "#E3DCCB")
        self.assertEqual(c["line2"].upper(), "#E9E2D2")
        self.assertEqual(c["border"].upper(), "#DAD3C2")
        self.assertEqual(c["menu_border"].upper(), "#CFC8B6")
        self.assertEqual(c["accent"].upper(), "#5F7355")
        self.assertEqual(c["accent_hover"].upper(), "#4E6046")
        self.assertEqual(c["warn"].upper(), "#A0662F")
        self.assertEqual(c["accent_mutsumi"].upper(), "#5F7355")
        self.assertEqual(c["accent_mortis"].upper(), "#7C6A9B")
        self.assertEqual(c["accent_sakiko"].upper(), "#4C6FA8")
        self.assertIn("Microsoft YaHei UI", ui_theme.FONT_SANS)
        self.assertIn("Songti SC", ui_theme.FONT_SERIF_CHAIN)

    def test_qss_tokens(self):
        q = ui_theme.qss()
        self.assertIn("#F7F3EA", q)
        self.assertIn("#5F7355", q)
        self.assertEqual(q.lower().count("gradient"), 0)

    def test_qss_no_emoji(self):
        q = ui_theme.qss()
        self.assertIsNone(re.search(r"[\U0001F000-\U0001FAFF☀-➿]", q))

    def test_qss_uses_only_palette_colors(self):
        palette = {v.upper() for v in ui_theme.COLORS.values()}
        found = {m.upper() for m in re.findall(r"#[0-9A-Fa-f]{6}", ui_theme.qss())}
        self.assertTrue(found <= palette, found - palette)


if __name__ == "__main__":
    unittest.main()
