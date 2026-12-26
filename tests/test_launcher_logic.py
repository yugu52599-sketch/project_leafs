import json
import tempfile
import unittest
from pathlib import Path

from src.launcher import (
    apply_voice_edits,
    collect_updates,
    onscreen_cap_for,
    project_relative_path,
    save_voice_edits,
    tts_provider_summary,
    voice_field_value,
)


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


class OnscreenCapTests(unittest.TestCase):
    def test_cap_covers_all_selected_characters(self):
        self.assertEqual(onscreen_cap_for(5, "3"), 5)
        self.assertEqual(onscreen_cap_for(5, ""), 5)
        self.assertEqual(onscreen_cap_for(2, "bad"), 3)

    def test_existing_larger_cap_is_kept(self):
        self.assertEqual(onscreen_cap_for(3, "5"), 5)
        self.assertEqual(onscreen_cap_for(1, "4"), 4)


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


class VoiceModelConfigTests(unittest.TestCase):
    def _doc(self):
        return {
            "id": "sakiko",
            "name": "丰川祥子",
            "desktop": {
                "live2d": {"model_path": "x"},
                "voices": [
                    {
                        "id": "sakiko",
                        "display_name": "祥子",
                        "default": True,
                        "trigger_keywords": [],
                        "rvc": {
                            "model_path": "characters/sakiko/rvc/sakiko.pth",
                            "index_path": "characters/sakiko/rvc/sakiko.index",
                            "speaker_id": 0,
                            "f0_up_key": 0,
                            "base_tts": {"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%"},
                        },
                    },
                    {"id": "other", "display_name": "其他", "rvc": {"model_path": "a.pth"}},
                ],
            },
        }

    def test_voice_field_value_reads_flat_and_dotted(self):
        voice = self._doc()["desktop"]["voices"][0]
        self.assertEqual(voice_field_value(voice, "rvc", "model_path"), "characters/sakiko/rvc/sakiko.pth")
        self.assertEqual(voice_field_value(voice, "rvc", "base_tts.voice"), "zh-CN-XiaoxiaoNeural")
        self.assertEqual(voice_field_value(voice, "gpt_sovits", "ref_wav"), "")
        self.assertEqual(voice_field_value(voice, "rvc", "f0_up_key"), 0)
        self.assertEqual(voice_field_value(voice, "rvc", "missing.field"), "")

    def test_apply_voice_edits_updates_and_preserves(self):
        doc = self._doc()
        doc = apply_voice_edits(
            doc,
            {
                "sakiko": {
                    "rvc": {
                        "model_path": "characters/sakiko/rvc/v2.pth",
                        "index_path": "",
                        "f0_up_key": 12,
                        "base_tts.voice": "zh-CN-XiaoyiNeural",
                    },
                    "gpt_sovits": {"ref_wav": "x.wav", "prompt_lang": "ja"},
                }
            },
        )
        sakiko = doc["desktop"]["voices"][0]
        rvc = sakiko["rvc"]
        self.assertEqual(rvc["model_path"], "characters/sakiko/rvc/v2.pth")
        self.assertNotIn("index_path", rvc)
        self.assertEqual(rvc["f0_up_key"], 12)
        # untouched rvc keys stay
        self.assertEqual(rvc["speaker_id"], 0)
        self.assertEqual(rvc["base_tts"]["voice"], "zh-CN-XiaoyiNeural")
        self.assertEqual(rvc["base_tts"]["rate"], "+0%")
        self.assertEqual(sakiko["gpt_sovits"], {"ref_wav": "x.wav", "prompt_lang": "ja"})
        # other voices untouched
        self.assertEqual(doc["desktop"]["voices"][1]["rvc"], {"model_path": "a.pth"})

    def test_apply_voice_edits_creates_and_prunes_sections(self):
        doc = self._doc()
        doc = apply_voice_edits(doc, {"other": {"rvc": {"model_path": ""}, "gpt_sovits": {"ref_wav": ""}}})
        # clearing the only rvc key removes the whole section; empty gpt_sovits is not created
        self.assertNotIn("rvc", doc["desktop"]["voices"][1])
        self.assertNotIn("gpt_sovits", doc["desktop"]["voices"][1])

        doc = apply_voice_edits(doc, {"other": {"rvc": {"model_path": "b.pth"}}})
        self.assertEqual(doc["desktop"]["voices"][1]["rvc"], {"model_path": "b.pth"})

        # unknown voice / unknown section are ignored
        before = json.dumps(doc, sort_keys=True)
        apply_voice_edits(doc, {"ghost": {"rvc": {"model_path": "x"}}, "other": {"bogus": {"a": 1}}})
        self.assertEqual(json.dumps(doc, sort_keys=True), before)

    def test_apply_voice_edits_prunes_empty_base_tts(self):
        doc = self._doc()
        apply_voice_edits(doc, {"sakiko": {"rvc": {"base_tts.voice": ""}}})
        rvc = doc["desktop"]["voices"][0]["rvc"]
        self.assertNotIn("voice", rvc["base_tts"])
        self.assertEqual(rvc["base_tts"]["rate"], "+0%")

    def test_save_voice_edits_writes_only_on_change(self):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "character.json"
        path.write_text(json.dumps(self._doc(), ensure_ascii=False, indent=2), encoding="utf-8")
        edits = {"sakiko": {"rvc": {"model_path": "characters/sakiko/rvc/new.pth"}}}
        self.assertTrue(save_voice_edits(path, edits))
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(
            saved["desktop"]["voices"][0]["rvc"]["model_path"],
            "characters/sakiko/rvc/new.pth",
        )
        # same edit again → no rewrite
        self.assertFalse(save_voice_edits(path, edits))
        # unchanged values → no rewrite
        self.assertFalse(
            save_voice_edits(
                path,
                {"sakiko": {"rvc": {"model_path": "characters/sakiko/rvc/new.pth", "f0_up_key": 0}}},
            )
        )

    def test_save_voice_edits_bad_json_returns_false(self):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "character.json"
        path.write_text("{not json", encoding="utf-8")
        self.assertFalse(save_voice_edits(path, {"sakiko": {"rvc": {"model_path": "x.pth"}}}))
        self.assertFalse(save_voice_edits(tmp / "missing.json", {"sakiko": {"rvc": {"model_path": "x.pth"}}}))

    def test_project_relative_path(self):
        root = Path(tempfile.mkdtemp())
        inside = root / "characters" / "sakiko" / "rvc" / "sakiko.pth"
        inside.parent.mkdir(parents=True)
        inside.write_bytes(b"x")
        self.assertEqual(project_relative_path(inside, root), "characters/sakiko/rvc/sakiko.pth")
        outside = Path(tempfile.mkdtemp()) / "elsewhere.pth"
        self.assertEqual(project_relative_path(outside, root), str(outside))


if __name__ == "__main__":
    unittest.main()
