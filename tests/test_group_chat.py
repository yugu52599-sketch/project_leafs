import random
import threading
import time
import unittest

from src.characters import CharacterPack
from src.group_chat import (
    GLANCE_MARKER,
    GroupChatOrchestrator,
    Transcript,
    has_other_speaker_line,
    is_pass_reply,
    is_self_chat_trigger,
    route_user_message,
)


def _chars():
    mutsumi = CharacterPack(
        id="mutsumi",
        name="睦",
        aliases=["睦", "小睦"],
        desktop={"voices": [{"id": "mutsumi", "trigger_keywords": ["黄瓜"]}]},
    )
    sakiko = CharacterPack(id="sakiko", name="祥子", aliases=["祥子", "小祥"])
    return [mutsumi, sakiko]


class HelperTests(unittest.TestCase):
    def test_route_user_message(self):
        chars = _chars()
        self.assertEqual(route_user_message("祥子你好", chars), "sakiko")
        self.assertEqual(route_user_message("小睦在吗", chars), "mutsumi")
        self.assertEqual(route_user_message("关于黄瓜的事", chars), "mutsumi")
        self.assertEqual(route_user_message("你好", chars), "mutsumi")

    def test_is_pass_reply(self):
        self.assertTrue(is_pass_reply("[PASS]"))
        self.assertTrue(is_pass_reply(" pass "))
        self.assertTrue(is_pass_reply("PASS"))
        self.assertFalse(is_pass_reply("[PASS] 但我也想说"))
        self.assertFalse(is_pass_reply("我也来说一句"))

    def test_has_other_speaker_line(self):
        text = "[祥子]: 你好\n我说的话"
        self.assertEqual(has_other_speaker_line(text, "睦", ["祥子"]), "我说的话")
        self.assertEqual(has_other_speaker_line("正常的话", "睦", ["祥子"]), "正常的话")

    def test_is_self_chat_trigger(self):
        kws = ["你们聊聊", "你们说说话"]
        self.assertTrue(is_self_chat_trigger("你们聊聊吧", kws))
        self.assertFalse(is_self_chat_trigger("今天天气不错", kws))

    def test_transcript(self):
        t = Transcript(names={"mutsumi": "睦"})
        t.append("user", "你好", 1.0)
        t.append("mutsumi", "嗯。", 2.0)
        rendered = t.render()
        self.assertIn("[用户]: 你好", rendered)
        self.assertIn("[睦]: 嗯。", rendered)
        self.assertEqual(len(t.recent(1)), 1)
        self.assertEqual(t.recent(1)[0].speaker, "mutsumi")


class OrchestratorTests(unittest.TestCase):
    def test_user_message_routes_and_chimes(self):
        chars = _chars()
        calls = []
        spoken = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            calls.append((cid, instruction))
            if cid == "mutsumi" and "接一句" in instruction:
                return "我也来说一句"
            return f"{cid} 的回复"

        def speak_fn(cid, text, stop_event):
            spoken.append((cid, text))

        orch = GroupChatOrchestrator(
            chars, Transcript(names={"mutsumi": "睦", "sakiko": "祥子"}),
            reply_fn, speak_fn,
            chime_probability=1.0, max_chain=1, max_rounds=4, rng=lambda: 0.0,
        )
        orch.handle_user_message("祥子你好", threading.Event())
        self.assertEqual(calls[0][0], "sakiko")
        self.assertEqual(spoken[0], ("sakiko", "sakiko 的回复"))
        # chime happened once (max_chain=1), by mutsumi
        self.assertEqual(spoken[1], ("mutsumi", "我也来说一句"))
        self.assertEqual(len(spoken), 2)

    def test_chime_skipped_when_rng_high_or_pass(self):
        chars = _chars()
        spoken = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            if "接一句" in instruction:
                return "[PASS]"
            return "主回复"

        orch = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=1.0, max_chain=2, max_rounds=4, rng=lambda: 0.0,
        )
        orch.handle_user_message("你好", threading.Event())
        self.assertEqual(spoken, [("mutsumi", "主回复")])

        spoken2 = []
        orch2 = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda c, t, e: spoken2.append((c, t)),
            chime_probability=0.35, max_chain=2, max_rounds=4, rng=lambda: 0.99,
        )
        orch2.handle_user_message("你好", threading.Event())
        self.assertEqual(spoken2, [("mutsumi", "主回复")])

    def test_chime_chain_respects_max_chain(self):
        chars = _chars() + [CharacterPack(id="c", name="C", aliases=["c"])]
        spoken = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            if "接一句" in instruction:
                return f"{cid} 接话"
            return "主回复"

        orch = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=1.0, max_chain=2, max_rounds=10, rng=lambda: 0.0,
        )
        orch.handle_user_message("你好", threading.Event())
        chimes = [c for c, _ in spoken if c != "mutsumi"]
        self.assertEqual(len(chimes), 2)

    def test_self_chat_all_pass_ends_quickly(self):
        chars = _chars()
        spoken = []
        orch = GroupChatOrchestrator(
            chars, Transcript(),
            lambda cid, t, ins, e: "[PASS]",
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=1.0, max_chain=2, max_rounds=6, rng=lambda: 0.0,
        )
        orch.start_self_chat(threading.Event())
        self.assertLessEqual(len(spoken), 1)

    def test_self_chat_respects_max_rounds(self):
        chars = _chars()
        spoken = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            return f"{cid} 说点什么"

        orch = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=1.0, max_chain=2, max_rounds=4, rng=lambda: 0.0,
        )
        orch.start_self_chat(threading.Event())
        self.assertEqual(len(spoken), 4)

    def test_self_chat_alternates_speakers(self):
        chars = _chars()
        spoken = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            return f"{cid} 说点什么"

        orch = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=1.0, max_chain=2, max_rounds=5, rng=lambda: 0.0,
        )
        orch.start_self_chat(threading.Event())
        self.assertEqual(
            [c for c, _ in spoken],
            ["mutsumi", "sakiko", "mutsumi", "sakiko", "mutsumi"],
        )

    def test_self_chat_three_speakers_random_order(self):
        # No fixed rotation: with 3 speakers, everyone can be picked next (except
        # the last speaker), and the same speaker is never repeated back-to-back.
        chars = _chars() + [CharacterPack(id="c", name="C", aliases=["c"])]
        for seed in (1, 7, 2):
            spoken = []
            orch = GroupChatOrchestrator(
                chars, Transcript(),
                lambda cid, t, ins, e: f"{cid} 说点什么",
                lambda c, t, e: spoken.append((c, t)),
                chime_probability=1.0, max_chain=2, max_rounds=12,
                glance_probability=0.0,
                rng=random.Random(seed).random,
            )
            orch.start_self_chat(threading.Event())
            speakers = [c for c, _ in spoken]
            self.assertEqual(len(speakers), 12, seed)
            self.assertEqual(set(speakers), {"mutsumi", "sakiko", "c"}, seed)
            for prev, cur in zip(speakers, speakers[1:]):
                self.assertNotEqual(prev, cur, seed)

    def test_self_chat_not_round_robin(self):
        # A scripted rng picks c after sakiko (a round-robin would pick mutsumi).
        chars = _chars() + [CharacterPack(id="c", name="C", aliases=["c"])]
        spoken = []
        seq = iter([0.0, 0.1, 0.0, 0.6, 0.0, 0.5, 0.0, 0.0])
        orch = GroupChatOrchestrator(
            chars, Transcript(),
            lambda cid, t, ins, e: "开场白" if "开场者" in ins else f"{cid} 接话",
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=1.0, max_chain=2, max_rounds=4,
            glance_probability=0.0,
            rng=lambda: next(seq, 0.0),
        )
        orch.start_self_chat(threading.Event())
        self.assertEqual(
            [c for c, _ in spoken],
            ["mutsumi", "sakiko", "c", "sakiko"],
        )

    def test_self_chat_ends_when_others_pass(self):
        chars = _chars()
        spoken = []
        orch = GroupChatOrchestrator(
            chars, Transcript(),
            lambda cid, t, ins, e: "开场白" if "开场者" in ins else "[PASS]",
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=1.0, max_chain=2, max_rounds=6, rng=lambda: 0.0,
        )
        orch.start_self_chat(threading.Event())
        self.assertEqual(spoken, [("mutsumi", "开场白")])

    def test_self_chat_never_repeats_same_speaker_back_to_back(self):
        chars = _chars()
        spoken = []
        seq = iter([0.0, 0.0, 0.9, 0.0, 0.0, 0.0, 0.0, 0.0])
        orch = GroupChatOrchestrator(
            chars, Transcript(),
            lambda cid, t, ins, e: "开场白" if "开场者" in ins else f"{cid} 接话",
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=0.5, max_chain=2, max_rounds=6, glance_probability=0.0,
            rng=lambda: next(seq, 0.9),
        )
        orch.start_self_chat(threading.Event())
        speakers = [c for c, _ in spoken]
        self.assertGreaterEqual(len(speakers), 2)
        for prev, cur in zip(speakers, speakers[1:]):
            self.assertNotEqual(prev, cur)

    def test_turn_gap_between_self_chat_speeches(self):
        chars = _chars()
        spoke_at = []

        def speak_fn(cid, text, stop_event):
            spoke_at.append(time.monotonic())

        orch = GroupChatOrchestrator(
            chars, Transcript(),
            lambda cid, t, ins, e: "开场白" if "开场者" in ins else "接话",
            speak_fn,
            chime_probability=1.0, max_chain=2, max_rounds=3, turn_gap=0.06, rng=lambda: 0.0,
        )
        orch.start_self_chat(threading.Event())
        self.assertEqual(len(spoke_at), 3)
        for a, b in zip(spoke_at, spoke_at[1:]):
            self.assertGreaterEqual(b - a, 0.05)

    def test_turn_gap_between_reply_and_chime(self):
        chars = _chars()
        spoke_at = []

        def reply_fn(cid, t, ins, e):
            return "主回复" if "主回应" in ins else "接一句"

        orch = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda cid, text, stop_event: spoke_at.append((cid, time.monotonic())),
            chime_probability=1.0, max_chain=2, max_rounds=4, turn_gap=0.06, rng=lambda: 0.0,
        )
        orch.handle_user_message("你好", threading.Event())
        self.assertEqual([c for c, _ in spoke_at], ["mutsumi", "sakiko"])
        self.assertGreaterEqual(spoke_at[1][1] - spoke_at[0][1], 0.05)

    def test_turn_gap_interrupted_by_stop(self):
        chars = _chars()
        stop = threading.Event()
        spoken = []

        def speak_fn(cid, text, stop_event):
            spoken.append(cid)
            timer = threading.Timer(0.1, stop_event.set)
            timer.daemon = True
            timer.start()

        orch = GroupChatOrchestrator(
            chars, Transcript(),
            lambda cid, t, ins, e: "开场白" if "开场者" in ins else "接话",
            speak_fn,
            chime_probability=1.0, max_chain=2, max_rounds=6, turn_gap=5.0, rng=lambda: 0.0,
        )
        t0 = time.monotonic()
        orch.start_self_chat(stop)
        self.assertEqual(spoken, ["mutsumi"])
        self.assertLess(time.monotonic() - t0, 1.5)

    def test_user_message_target_overrides_keyword_routing(self):
        chars = _chars()
        calls = []
        spoken = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            calls.append(cid)
            return f"{cid} 的回复"

        orch = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=0.0, max_chain=0, max_rounds=4, rng=lambda: 0.99,
        )
        orch.handle_user_message("你好", threading.Event(), target="sakiko")
        self.assertEqual(calls, ["sakiko"])
        self.assertEqual(spoken[0][0], "sakiko")

    def test_user_message_unknown_target_falls_back_to_routing(self):
        chars = _chars()
        calls = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            calls.append(cid)
            return f"{cid} 的回复"

        orch = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda c, t, e: None,
            chime_probability=0.0, max_chain=0, max_rounds=4, rng=lambda: 0.99,
        )
        orch.handle_user_message("祥子你好", threading.Event(), target="ghost")
        self.assertEqual(calls, ["sakiko"])
        calls.clear()
        orch.handle_user_message("你好", threading.Event(), target=None)
        self.assertEqual(calls, ["mutsumi"])

    def test_self_chat_ignores_chime_probability_gate(self):
        # 她们聊聊 must really ping-pong: the next speaker decides via [PASS],
        # not a random skip that silently ends the chat after one line.
        chars = _chars()
        spoken = []
        orch = GroupChatOrchestrator(
            chars, Transcript(),
            lambda cid, t, ins, e: f"{cid} 说点什么",
            lambda c, t, e: spoken.append((c, t)),
            chime_probability=0.0, max_chain=0, max_rounds=4, rng=lambda: 0.99,
        )
        orch.start_self_chat(threading.Event())
        speakers = [c for c, _ in spoken]
        self.assertEqual(len(speakers), 4)
        self.assertEqual(set(speakers), {"mutsumi", "sakiko"})
        for prev, cur in zip(speakers, speakers[1:]):
            self.assertNotEqual(prev, cur)

    def test_self_chat_guidance_encourages_new_topics_and_no_screen(self):
        chars = _chars()
        instructions = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            instructions.append((cid, instruction))
            return "开场白" if "开场者" in instruction else f"{cid} 接话"

        orch = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda c, t, e: None,
            chime_probability=1.0, max_chain=2, max_rounds=4,
            glance_probability=0.0, rng=lambda: 0.0,
        )
        orch.start_self_chat(threading.Event())
        opener = instructions[0][1]
        follow = instructions[1][1]
        self.assertIn("开场者", opener)
        self.assertIn("他", opener)
        self.assertIn("不要分析他的电脑屏幕", opener)
        self.assertNotIn(GLANCE_MARKER, opener)
        self.assertIn("不要只补充上一位说的话", follow)
        # 赛博女友/妻子：要常把他挂在嘴边，但不要揪着一个话题不放、也不要分析屏幕
        self.assertIn("把他挂在嘴边", follow)
        self.assertIn("别揪着一个话题不放", follow)
        self.assertIn("不要分析他的电脑屏幕", follow)
        self.assertIn("自然接一句", follow)
        self.assertNotIn("不要提用户", follow)
        self.assertNotIn(GLANCE_MARKER, follow)

    def test_self_chat_occasionally_glances_at_user(self):
        # 偶尔「瞟一眼用户在干嘛」：开场和第一句接话不提用户，之后概率性出现，
        # 且不会连续两轮都瞟。
        chars = _chars()
        instructions = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            instructions.append(instruction)
            return "开场白" if "开场者" in instruction else f"{cid} 接话"

        orch = GroupChatOrchestrator(
            chars, Transcript(), reply_fn,
            lambda c, t, e: None,
            chime_probability=1.0, max_chain=2, max_rounds=7,
            glance_probability=1.0, rng=lambda: 0.0,
        )
        orch.start_self_chat(threading.Event())
        flags = [GLANCE_MARKER in ins for ins in instructions]
        self.assertEqual(len(flags), 7)
        self.assertFalse(flags[0])          # opener: pure topic start
        self.assertFalse(flags[1])          # first follow-up: still about themselves
        self.assertTrue(any(flags[2:]))     # later turns can glance at the user
        for prev, cur in zip(flags, flags[1:]):
            self.assertFalse(prev and cur)  # never two glance turns in a row
        glance_ins = instructions[flags.index(True)]
        self.assertIn("瞟一眼他此刻在做什么", glance_ins)
        self.assertIn("别细究屏幕上的东西", glance_ins)
        self.assertNotIn("不要提用户", glance_ins)
        self.assertIn("不要只补充上一位说的话", glance_ins)

    def test_self_chat_default_glance_probability_is_middle(self):
        self.assertTrue(0.1 <= GroupChatOrchestrator._DEFAULT_GLANCE_PROBABILITY <= 0.5)

    def test_own_lines_cleaned_of_other_speakers(self):
        chars = _chars()
        spoken = []

        def reply_fn(cid, transcript_text, instruction, stop_event):
            if cid == "sakiko" and "接一句" not in instruction:
                return "[睦]: 冒充\n祥子自己的台词"
            return "主回复"

        orch = GroupChatOrchestrator(
            chars, Transcript(names={"mutsumi": "睦", "sakiko": "祥子"}),
            reply_fn, lambda c, t, e: spoken.append((c, t)),
            chime_probability=0.0, max_chain=0, max_rounds=1, rng=lambda: 0.99,
        )
        orch.handle_user_message("祥子", threading.Event())
        self.assertEqual(spoken[0], ("sakiko", "祥子自己的台词"))


if __name__ == "__main__":
    unittest.main()
