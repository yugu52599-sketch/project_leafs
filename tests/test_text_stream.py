import unittest

from src import personality
from src.text_stream import SentenceSplitter, StreamSanitizer


class SentenceSplitterTests(unittest.TestCase):
    def test_first_chunk_splits_at_comma(self):
        sp = SentenceSplitter()
        self.assertEqual(sp.feed("你好呀，我是"), ["你好呀，"])
        self.assertEqual(sp.flush(), ["我是"])

    def test_no_early_split_before_threshold(self):
        sp = SentenceSplitter()
        self.assertEqual(sp.feed("嗯……今天"), [])
        self.assertEqual(sp.feed("天气很好"), [])
        self.assertEqual(sp.feed("。"), ["嗯……今天天气很好。"])
        self.assertEqual(sp.flush(), [])

    def test_force_split_first_chunk_at_30(self):
        sp = SentenceSplitter()
        out = sp.feed("啊" * 35)
        self.assertEqual(out, ["啊" * 30])
        self.assertEqual(sp.flush(), ["啊" * 5])

    def test_subsequent_requires_length_then_splits(self):
        sp = SentenceSplitter()
        sp.feed("你好呀，")
        self.assertEqual(sp.feed("好的。"), [])
        self.assertEqual(sp.feed("啊" * 25 + "。"), ["好的。" + "啊" * 25 + "。"])

    def test_force_split_subsequent_at_60(self):
        sp = SentenceSplitter()
        sp.feed("你好呀，")
        self.assertEqual(sp.feed("啊" * 65), ["啊" * 60])
        self.assertEqual(sp.flush(), ["啊" * 5])


class StreamSanitizerTests(unittest.TestCase):
    def test_removes_parenthetical(self):
        s = StreamSanitizer()
        self.assertEqual(s.feed("（她笑了笑）你好"), "你好")

    def test_removes_parenthetical_across_chunks(self):
        s = StreamSanitizer()
        self.assertEqual(s.feed("（她笑"), "")
        self.assertEqual(s.feed("了笑）你好"), "你好")

    def test_unclosed_parenthetical_forced_flush(self):
        s = StreamSanitizer()
        out = s.feed("（" + "很长" * 80) + s.flush()
        self.assertIn("很长", out)

    def test_removes_speaker_prefix(self):
        s = StreamSanitizer()
        self.assertEqual(s.feed("睦：你好"), "你好")

    def test_speaker_prefix_across_chunks(self):
        s = StreamSanitizer()
        self.assertEqual(s.feed("睦"), "")
        self.assertEqual(s.feed("：你好"), "你好")

    def test_prefix_not_matched_mid_line(self):
        s = StreamSanitizer()
        self.assertEqual(s.feed("你好 睦：在"), "你好 睦：在")

    def test_removes_think_block(self):
        s = StreamSanitizer()
        self.assertEqual(s.feed("<think>xx</think>正文"), "正文")

    def test_removes_long_hidden_block_tags(self):
        # closing tags longer than 12 chars (e.g. </dream_after_thinking>) must match
        s = StreamSanitizer()
        out = s.feed("<dream_after_thinking>隐藏的想法</dream_after_thinking>可见正文")
        self.assertEqual(out, "可见正文")

    def test_removes_inline_tags(self):
        s = StreamSanitizer()
        self.assertEqual(s.feed("你好<b>呀</b>"), "你好呀")

    def test_removes_asterisk_action(self):
        s = StreamSanitizer()
        self.assertEqual(s.feed("*笑了笑*你好"), "你好")


class MortisPrefixTests(unittest.TestCase):
    def test_strip_prefix(self):
        is_m, text = personality.strip_mortis_prefix("  <!--mortis--> 你好")
        self.assertTrue(is_m)
        self.assertEqual(text, "你好")

    def test_strip_without_prefix(self):
        is_m, text = personality.strip_mortis_prefix("你好")
        self.assertFalse(is_m)
        self.assertEqual(text, "你好")

    def test_detect_prefix(self):
        self.assertEqual(personality.detect_mortis_prefix(""), "possible")
        self.assertEqual(personality.detect_mortis_prefix("  <!--mor"), "possible")
        self.assertEqual(personality.detect_mortis_prefix("  <!--mortis--> 你好"), "match")
        self.assertEqual(personality.detect_mortis_prefix("你好"), "no")


if __name__ == "__main__":
    unittest.main()
