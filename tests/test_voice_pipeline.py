import threading
import time
import unittest

import numpy as np

from src.voice_pipeline import VoicePipeline


class FakeSpeaker:
    def __init__(self, delay: float = 0.0):
        self.delay = delay
        self.emotions = []
        self.synth_calls = []

    def update_emotion(self, conf):
        self.emotions.append(conf)

    def synthesize(self, text):
        self.synth_calls.append(text)
        if self.delay:
            time.sleep(self.delay)
        return np.zeros(1600, dtype="float32"), 16000


class NoEmotionSpeaker:
    def __init__(self):
        self.synth_calls = []

    def synthesize(self, text):
        self.synth_calls.append(text)
        return np.zeros(800, dtype="float32"), 16000


class VoicePipelineTests(unittest.TestCase):
    def test_streams_chunks_and_mortis_prefix(self):
        speaker = FakeSpeaker()
        played = []
        switches = []
        ev = threading.Event()
        vp = VoicePipeline(
            speaker,
            voice_mode="mutsumi",
            emotion_enabled=True,
            player=lambda data, sr, e: played.append((len(data), sr)),
        )
        stream = iter(["<!--mortis-->", "今天天气", "很好。我们", "去散步吧！"])
        text = vp.run(stream, ev, on_mortis_switch=lambda: switches.append("mortis"))
        self.assertEqual(switches, ["mortis"])
        self.assertNotIn("<!--mortis-->", text)
        self.assertIn("今天", text)
        self.assertIn("去散步吧", text)
        self.assertGreaterEqual(len(played), 1)
        self.assertEqual(len(speaker.emotions), 1)

    def test_no_emotion_speaker_ok(self):
        speaker = NoEmotionSpeaker()
        played = []
        ev = threading.Event()
        vp = VoicePipeline(
            speaker, voice_mode="mutsumi", emotion_enabled=True,
            player=lambda data, sr, e: played.append(1),
        )
        text = vp.run(iter(["你好呀，", "我是睦。"]), ev)
        self.assertIn("你好呀", text)
        self.assertEqual(len(played), 2)

    def test_interrupt_returns_partial_text(self):
        speaker = FakeSpeaker()
        played = []
        ev = threading.Event()

        def player(data, sr, e):
            played.append(1)
            e.set()  # user interrupts while the first chunk plays

        def slow_stream():
            for part in ["第一部分。", "第二部分。", "第三部分。"]:
                if ev.is_set():
                    break
                yield part
                time.sleep(0.15)

        vp = VoicePipeline(speaker, player=player)
        text = vp.run(slow_stream(), ev)
        self.assertIn("第一部分", text)
        self.assertNotIn("第三部分", text)
        self.assertEqual(len(played), 1)

    def test_speaker_none_collects_text_only(self):
        played = []
        ev = threading.Event()
        vp = VoicePipeline(
            None, player=lambda data, sr, e: played.append(1)
        )
        text = vp.run(iter(["你好呀，", "我是睦。"]), ev)
        self.assertIn("你好呀，", text)
        self.assertIn("我是睦。", text)
        self.assertEqual(played, [])

    def test_run_waits_until_playback_finished(self):
        speaker = FakeSpeaker(delay=0.05)
        ev = threading.Event()
        finished = []

        def player(data, sr, e):
            time.sleep(0.2)
            finished.append(1)

        vp = VoicePipeline(speaker, player=player)
        vp.run(iter(["你好呀。", "我是睦。"]), ev)
        # the next speaker must not start while this audio is still playing
        self.assertGreaterEqual(len(finished), 2)

    def test_interrupt_while_playing_returns_promptly(self):
        speaker = FakeSpeaker(delay=0.5)
        ev = threading.Event()
        played = []

        def player(data, sr, e):
            played.append(1)
            e.set()              # user interrupts while this chunk plays
            time.sleep(0.05)     # sd.stop() unblocks sd.wait() quickly

        vp = VoicePipeline(speaker, player=player)
        t0 = time.monotonic()
        vp.run(iter(["第一部分。", "第二部分。"]), ev)
        self.assertLess(time.monotonic() - t0, 2.5)
        self.assertEqual(len(played), 1)


class EmotionWithoutRefSpeaker(FakeSpeaker):
    emotion_without_ref = True


class EmotionGatingTests(unittest.TestCase):
    def test_emotion_without_ref_speaker_gets_update(self):
        speaker = EmotionWithoutRefSpeaker()
        vp = VoicePipeline(
            speaker, voice_mode="sakiko", emotion_enabled=True,
            player=lambda d, s, e: None,
        )
        vp.run(iter(["太好了！太棒了！"]), threading.Event())
        self.assertEqual(len(speaker.emotions), 1)
        self.assertEqual(speaker.emotions[0]["emotion"], "excited")

    def test_detector_fallback_returns_real_emotion(self):
        from src.emotion_detector import detect_emotion_for_voice

        result = detect_emotion_for_voice("太好了！太棒了！", "sakiko")
        self.assertEqual(result["emotion"], "excited")
        self.assertEqual(result["ref_wav"], "")


if __name__ == "__main__":
    unittest.main()
