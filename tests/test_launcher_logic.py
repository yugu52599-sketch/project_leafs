import unittest

from src.launcher import collect_updates, tts_provider_summary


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


class TtsProviderSummaryTests(unittest.TestCase):
    def test_default_is_rvc(self):
        self.assertEqual(tts_provider_summary({}), ("rvc", "http://127.0.0.1:9890"))

    def test_rvc_url_override(self):
        self.assertEqual(
            tts_provider_summary({"TTS_PROVIDER": "rvc", "RVC_URL": "http://127.0.0.1:9999"}),
            ("rvc", "http://127.0.0.1:9999"),
        )

    def test_gpt_sovits_and_pyttsx3(self):
        self.assertEqual(
            tts_provider_summary({"TTS_PROVIDER": "gpt_sovits"}),
            ("gpt_sovits", "http://127.0.0.1:9880"),
        )
        self.assertEqual(tts_provider_summary({"TTS_PROVIDER": "pyttsx3"}), ("pyttsx3", ""))


if __name__ == "__main__":
    unittest.main()
