import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.prepare_share import build_share


class PrepareShareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "proj"
        self.root.mkdir()
        self.out = self.tmp / "share"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, rel: str, text: str = "x") -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_build_share_filters_private_and_assets(self):
        self._write("src/a.py")
        self._write("runtime/memory.json", "[]")
        self._write(".env", "OPENAI_API_KEY=secret")
        self._write("characters/mutsumi/tts/mutsumi/x.pth")
        self._write("characters/mutsumi/emotions/mutsumi/normal/n1.wav")
        self._write("characters/mutsumi/rvc/mutsumi.pth")
        self._write("characters/mutsumi/rvc/mutsumi.index")
        self._write("characters/sakiko/rvc/sakiko.pth")
        self._write("RVC/requirements.txt", "x")
        self._write("characters/mutsumi/character.json", '{"id":"mutsumi"}')
        self._write("characters/mutsumi/live2d/model.moc3")
        self._write("characters/sakiko/live2d/texture.png")
        self._write("requirements.txt")
        self._write("README.md", "# readme")
        self._write(".env.example", "OPENAI_API_KEY=")
        self._write("presets/preset_clean.json", "{}")
        self._write("prompts/group_chat.json", "{}")

        copied = build_share(self.root, self.out)

        self.assertTrue((self.out / "src" / "a.py").exists())
        self.assertTrue((self.out / "characters" / "mutsumi" / "character.json").exists())
        self.assertTrue((self.out / "requirements.txt").exists())
        self.assertTrue((self.out / "presets" / "preset_clean.json").exists())
        self.assertTrue((self.out / "prompts" / "group_chat.json").exists())
        for bad in (
            ".env",
            "runtime",
            "characters/mutsumi/tts",
            "characters/mutsumi/emotions",
            "characters/mutsumi/rvc",
            "characters/sakiko/rvc",
            "RVC",
            "characters/mutsumi/live2d/model.moc3",
            "characters/sakiko/live2d/texture.png",
        ):
            self.assertFalse((self.out / bad).exists(), bad)
        self.assertIn("src/a.py", copied)
        self.assertNotIn(".env", copied)

    def test_unsafe_out_dir_detected(self):
        from scripts import prepare_share as ps

        self.assertTrue(ps._unsafe_out_dir(ps.PROJECT_ROOT))
        self.assertTrue(ps._unsafe_out_dir(ps.PROJECT_ROOT.parent))
        self.assertTrue(ps._unsafe_out_dir(ps.PROJECT_ROOT / "src"))
        self.assertTrue(ps._unsafe_out_dir(Path.home()))
        safe = Path(tempfile.mkdtemp()) / "share_out"
        self.assertFalse(ps._unsafe_out_dir(safe))
        shutil.rmtree(safe.parent, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
