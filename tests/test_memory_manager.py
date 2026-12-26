import shutil
import tempfile
import unittest
from pathlib import Path

from src.memory_manager import MemoryStore


class MemoryStoreSafetyTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "m.json"

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_bad_json_shapes_do_not_crash(self):
        for raw in ("null", "123", '{"a": 1}', "{bad"):
            self.path.write_text(raw, encoding="utf-8")
            store = MemoryStore(self.path)
            store.load()
            self.assertEqual(store.entries, [])

    def test_add_keeps_edits_made_by_another_process(self):
        first = MemoryStore(self.path)
        first.load()
        first.add("first")
        app_copy = MemoryStore(self.path)
        app_copy.load()
        # another process (launcher / memory panel) adds an entry behind app_copy's back
        other = MemoryStore(self.path)
        other.load()
        other.add("from launcher")
        app_copy.add("second")
        final = MemoryStore(self.path)
        final.load()
        self.assertEqual([e.summary for e in final.entries], ["first", "from launcher", "second"])

    def test_toggle_roundtrip(self):
        s = MemoryStore(self.path)
        s.load()
        e = s.add("hello")
        self.assertTrue(s.toggle(e.id))
        again = MemoryStore(self.path)
        again.load()
        self.assertFalse(again.entries[0].enabled)


if __name__ == "__main__":
    unittest.main()
