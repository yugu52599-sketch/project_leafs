import re
import unittest
from pathlib import Path

from src.config_schema import REMOVED_KEYS, SCHEMA

ROOT = Path(__file__).resolve().parent.parent
KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=")


def _env_keys(path: Path) -> set[str]:
    keys = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = KEY_RE.match(s)
        if m:
            keys.add(m.group(1))
    return keys


class EnvExampleTests(unittest.TestCase):
    def test_covers_schema_keys(self):
        keys = _env_keys(ROOT / ".env.example")
        schema_keys = {f.key for f in SCHEMA}
        self.assertEqual(schema_keys - keys, set())
        self.assertEqual(keys - schema_keys, set())

    def test_no_removed_keys(self):
        keys = _env_keys(ROOT / ".env.example")
        self.assertFalse(keys & set(REMOVED_KEYS))

    def test_values_match_schema_defaults(self):
        from src.env_file import EnvFile

        values = EnvFile(ROOT / ".env.example").load()
        for spec in SCHEMA:
            self.assertEqual(values.get(spec.key), spec.default, spec.key)


if __name__ == "__main__":
    unittest.main()
