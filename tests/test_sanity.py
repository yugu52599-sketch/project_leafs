import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class SanityTests(unittest.TestCase):
    def test_project_root_importable(self):
        sys.path.insert(0, str(ROOT))
        import src.config  # noqa: F401

    def test_app_file_exists(self):
        self.assertTrue((ROOT / "src" / "app.py").exists())


if __name__ == "__main__":
    unittest.main()
