import shutil
import tempfile
import unittest
from pathlib import Path

from src.session_store import SessionStore


class SessionStoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "session_history.json"
        self.store = SessionStore(self.path)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_append_and_load(self):
        self.store.append_turn("u1", "a1")
        self.assertEqual(
            self.store.load(),
            [{"role": "user", "content": "u1"}, {"role": "assistant", "content": "a1"}],
        )
        self.store.append_turn("u2", "a2")
        self.assertEqual(len(self.store.load()), 4)

    def test_persists_across_instances(self):
        self.store.append_turn("u1", "a1")
        self.assertEqual(len(SessionStore(self.path).load()), 2)

    def test_clear(self):
        self.store.append_turn("u1", "a1")
        self.store.clear()
        self.assertEqual(self.store.load(), [])
        self.assertTrue(self.path.exists())

    def test_corrupt_file_is_empty(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(self.store.load(), [])

    def test_no_temp_files_left(self):
        self.store.append_turn("u1", "a1")
        names = [p.name for p in self.dir.iterdir()]
        self.assertEqual(names, ["session_history.json"])

    def test_missing_file_is_empty(self):
        self.assertEqual(self.store.load(), [])


if __name__ == "__main__":
    unittest.main()
