import unittest

from src.launcher import collect_updates


class CollectUpdatesTests(unittest.TestCase):
    def test_only_changed_visible_keys(self):
        current = {"A": "1", "B": "2", "C": "3"}
        widgets = {"A": "1", "B": "9", "C": "3"}
        self.assertEqual(collect_updates(current, widgets, set()), {"B": "9"})

    def test_skips_hidden_and_internal(self):
        current = {"A": "1"}
        widgets = {"A": "2", "HIDDEN": "x", "_internal": "y"}
        updates = collect_updates(current, widgets, {"HIDDEN"})
        self.assertEqual(updates, {"A": "2"})

    def test_new_key_included(self):
        self.assertEqual(collect_updates({}, {"NEW": "v"}, set()), {"NEW": "v"})


if __name__ == "__main__":
    unittest.main()
