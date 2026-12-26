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
        self.assertIsNone(parse_command_line("[1, 2]"))
        self.assertIsNone(parse_command_line('"text"'))


class StaticAllowlistTests(unittest.TestCase):
    def test_only_ui_and_live2d_assets_allowed(self):
        from src.desktop_ui import static_path_allowed

        self.assertTrue(static_path_allowed("ui/live2d.html"))
        self.assertTrue(static_path_allowed("ui/libs/pixi.min.js"))
        self.assertTrue(static_path_allowed("characters/uika/live2d/045_casual-2023/index.json"))
        self.assertTrue(static_path_allowed("characters/uika/live2d/045_general/motions/idle01.mtn"))
        for bad in (
            ".env",
            "runtime/providers.json",
            "runtime/memories/mutsumi.json",
            "characters/uika/character.json",
            "characters/uika/role_card.json",
            "characters/uika/tts/uika/x.wav",
            "src/app.py",
            "ui/../.env",
            "ui/.hidden.js",
            "characters/uika/live2d/../../character.json",
            "",
        ):
            self.assertFalse(static_path_allowed(bad), bad)

    def test_static_server_blocks_private_files(self):
        import shutil
        import tempfile
        import urllib.error
        import urllib.request
        from pathlib import Path

        from src.desktop_ui import _LocalStaticServer

        root = Path(tempfile.mkdtemp())
        try:
            (root / "ui").mkdir()
            (root / "ui" / "a.html").write_text("ok", encoding="utf-8")
            (root / ".env").write_text("SECRET=1", encoding="utf-8")
            (root / "runtime").mkdir()
            (root / "runtime" / "providers.json").write_text("{}", encoding="utf-8")
            srv = _LocalStaticServer(root)
            srv.start()
            try:
                html = urllib.request.urlopen(srv.base_url + "/ui/a.html", timeout=5).read().decode()
                self.assertEqual(html, "ok")
                for path in ("/.env", "/runtime/providers.json", "/ui/"):
                    with self.assertRaises(urllib.error.HTTPError, msg=path) as ctx:
                        urllib.request.urlopen(srv.base_url + path, timeout=5)
                    self.assertEqual(ctx.exception.code, 404)
            finally:
                if srv._server is not None:
                    srv._server.shutdown()
                    srv._server.server_close()
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
