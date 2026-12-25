import shutil
import tempfile
import unittest
from pathlib import Path

from src.providers import ProviderProfile, ProviderStore, TEMPLATES


class ProviderStoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "providers.json"

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_templates(self):
        self.assertEqual(TEMPLATES["deepseek_openai"]["protocol"], "openai_chat")
        self.assertEqual(TEMPLATES["deepseek_openai"]["base_url"], "https://api.deepseek.com")
        self.assertEqual(TEMPLATES["deepseek_anthropic"]["protocol"], "anthropic_messages")
        self.assertEqual(TEMPLATES["deepseek_anthropic"]["base_url"], "https://api.deepseek.com/anthropic")
        self.assertIn("anthropic", TEMPLATES)
        self.assertIn("openai", TEMPLATES)

    def test_ensure_from_env_creates_default_and_fallback(self):
        store = ProviderStore(self.path)
        store.load()
        store.ensure_from_env("sk-x", "https://api.deepseek.com", "deepseek-flash")
        self.assertEqual(len(store.profiles()), 1)
        chat = store.active("chat")
        self.assertIsNotNone(chat)
        self.assertEqual(chat.base_url, "https://api.deepseek.com")
        self.assertEqual(chat.api_key, "sk-x")
        self.assertEqual(chat.models["chat"], "deepseek-flash")
        self.assertEqual(store.active("agent").id, chat.id)  # fallback to chat

    def test_upsert_set_active_delete_roundtrip(self):
        store = ProviderStore(self.path)
        store.load()
        store.ensure_from_env("sk-x", "https://api.deepseek.com", "deepseek-flash")
        p2 = ProviderProfile(
            id="claude",
            name="Claude",
            protocol="anthropic_messages",
            base_url="https://api.anthropic.com",
            api_key="sk-ant",
            models={"chat": "claude-sonnet-4-6"},
            capabilities={"chat": True},
            extra={},
        )
        store.upsert(p2)
        store.set_active("agent", "claude")
        self.assertEqual(store.active("agent").id, "claude")
        self.assertFalse(store.delete("missing"))
        self.assertTrue(store.delete("claude"))
        self.assertEqual(store.active("agent").id, "default")

        reloaded = ProviderStore(self.path)
        reloaded.load()
        self.assertEqual(len(reloaded.profiles()), 1)
        self.assertEqual(reloaded.active("chat").api_key, "sk-x")

    def test_no_profiles_returns_none(self):
        store = ProviderStore(self.path)
        store.load()
        self.assertIsNone(store.active("chat"))


if __name__ == "__main__":
    unittest.main()
