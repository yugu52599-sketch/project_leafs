import shutil
import tempfile
import unittest
from pathlib import Path

from src.env_file import EnvFile


class EnvFileTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / ".env"
        self.path.write_text(
            "# header comment\n\nA=1\n# keep me\nOTHER=zzz\n",
            encoding="utf-8",
        )

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_load_preserves_values(self):
        f = EnvFile(self.path)
        data = f.load()
        self.assertEqual(data, {"A": "1", "OTHER": "zzz"})

    def test_save_updates_and_appends(self):
        f = EnvFile(self.path)
        f.load()
        f.save({"A": "2", "B": "x"})
        text = self.path.read_text(encoding="utf-8")
        self.assertIn("# header comment", text)
        self.assertIn("# keep me", text)
        self.assertIn("A=2", text)
        self.assertIn("OTHER=zzz", text)
        self.assertIn("B=x", text)
        reloaded = EnvFile(self.path).load()
        self.assertEqual(reloaded, {"A": "2", "OTHER": "zzz", "B": "x"})

    def test_quoted_values_stripped(self):
        self.path.write_text('Q="hello world"\n', encoding="utf-8")
        self.assertEqual(EnvFile(self.path).load(), {"Q": "hello world"})

    def test_missing_file(self):
        p = self.dir / "missing.env"
        self.assertEqual(EnvFile(p).load(), {})

    def test_multiline_value_roundtrip_and_dotenv_compatible(self):
        import io

        from dotenv import dotenv_values

        f = EnvFile(self.path)
        f.load()
        text = "第一行\n第二行 \"quoted\" \\ end"
        f.save({"SYSTEM_PROMPT": text})
        raw_line = [l for l in self.path.read_text(encoding="utf-8").splitlines() if l.startswith("SYSTEM_PROMPT=")]
        self.assertEqual(len(raw_line), 1)  # stays on a single line
        self.assertEqual(EnvFile(self.path).load()["SYSTEM_PROMPT"], text)
        parsed = dotenv_values(stream=io.StringIO(self.path.read_text(encoding="utf-8")))
        self.assertEqual(parsed["SYSTEM_PROMPT"], text)


if __name__ == "__main__":
    unittest.main()
