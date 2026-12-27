import unittest

from src import config_schema as cs


NEW_KEYS = {
    "LLM_REASONING_EFFORT",
    "ACTIVE_CHARACTERS",
    "SCREEN_AWARENESS_ENABLED",
    "SCREEN_AWARENESS_INTERVAL_SECONDS",
    "SCREEN_AWARENESS_REFRESH_SECONDS",
    "SCREEN_AWARENESS_STALE_SECONDS",
    "SCREEN_AWARENESS_DIFF_THRESHOLD",
    "SCREEN_AWARENESS_MAX_HISTORY",
    "SCREEN_AWARENESS_PAUSE_FULLSCREEN",
    "GROUP_CHIME_PROBABILITY",
    "GROUP_MAX_CHIME_CHAIN",
    "GROUP_CHAT_MAX_ROUNDS",
    "GROUP_CHAT_TURN_GAP",
    "GROUP_CHAT_TRIGGER_KEYWORDS",
    "MAX_ONSCREEN_CHARACTERS",
    "MAX_DETACHED_WINDOWS",
    "TTS_IDLE_STOP_SECONDS",
    "TTS_KEEP_ALIVE",
    "AGENT_ENABLED",
    "AGENT_MAX_TURNS",
    "AGENT_WORKSPACE",
    "AGENT_MAX_SECONDS",
    "AGENT_REQUIRE_APPROVAL",
    "RVC_URL",
    "RVC_DIR",
    "RVC_RUNTIME_PYTHON",
    "RVC_DEVICE",
    "RVC_TIMEOUT",
    "EDGE_TTS_VOICE",
    "EDGE_TTS_RATE",
    "EDGE_TTS_PITCH",
    "EDGE_TTS_VOLUME",
    "PET_SCALE",
}
VALID_KINDS = {"bool", "int", "float", "str", "secret", "choice", "path", "text"}


class ConfigSchemaTests(unittest.TestCase):
    def test_keys_unique(self):
        keys = [f.key for f in cs.SCHEMA]
        self.assertEqual(len(keys), len(set(keys)))

    def test_removed_disjoint(self):
        keys = {f.key for f in cs.SCHEMA}
        self.assertFalse(keys & set(cs.REMOVED_KEYS))

    def test_removed_contains_stt_and_vision(self):
        for key in (
            "STT_PROVIDER",
            "FASTER_WHISPER_MODEL_SIZE",
            "SCREEN_VISION_API_KEY",
            "ENABLE_SCREEN_CONTEXT",
            "AUTO_VOICE_TRIGGER",
        ):
            self.assertIn(key, cs.REMOVED_KEYS)

    def test_removed_chat_keyword_agent_trigger(self):
        keys = {f.key for f in cs.SCHEMA}
        self.assertIn("AGENT_TRIGGER_KEYWORDS", cs.REMOVED_KEYS)
        self.assertNotIn("AGENT_TRIGGER_KEYWORDS", keys)

    def test_removed_legacy_gpt_sovits_reference_fields(self):
        keys = {f.key for f in cs.SCHEMA}
        for key in (
            "GPT_SOVITS_PROMPT_LANG",
            "GPT_SOVITS_PROMPT_TEXT",
            "GPT_SOVITS_REF_WAV",
            "MORTIS_PROMPT_LANG",
            "MORTIS_PROMPT_TEXT",
            "MORTIS_REF_WAV",
        ):
            self.assertIn(key, cs.REMOVED_KEYS)
            self.assertNotIn(key, keys)
        # emotion switching is still a real global switch
        self.assertIn("EMOTION_VOICE_ENABLED", keys)

    def test_schema_contains_new_keys(self):
        keys = {f.key for f in cs.SCHEMA}
        self.assertTrue(NEW_KEYS <= keys, NEW_KEYS - keys)

    def test_fields_well_formed(self):
        groups = {"llm", "screen", "voice", "group", "characters", "ui", "agent", "bot", "system"}
        for f in cs.SCHEMA:
            self.assertIn(f.group, groups, f.key)
            self.assertTrue(f.label.strip(), f.key)
            self.assertIn(f.kind, VALID_KINDS, f.key)
            if f.kind == "choice":
                self.assertTrue(f.choices, f.key)

    def test_schema_by_key(self):
        lookup = cs.schema_by_key()
        self.assertEqual(lookup["OPENAI_MODEL"].group, "llm")
        self.assertEqual(lookup["AGENT_ENABLED"].default, "false")

    def test_tts_provider_choices_and_default(self):
        f = cs.schema_by_key()["TTS_PROVIDER"]
        self.assertEqual(f.choices, ("rvc", "gpt_sovits", "pyttsx3"))
        self.assertEqual(f.default, "rvc")
        self.assertEqual(cs.schema_by_key()["PET_SCALE"].group, "ui")


if __name__ == "__main__":
    unittest.main()
