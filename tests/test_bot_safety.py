import asyncio
import json
import unittest

from src.bot.reply_formatter import _escape_cq, _split_text, send_group_reply
from src.bot.ws_handler import _client_token, _parse_ws_endpoint


class FakeRequest:
    def __init__(self, headers=None, path="/"):
        self.headers = headers or {}
        self.path = path


class FakeWS:
    def __init__(self, headers=None, path="/"):
        self.request = FakeRequest(headers, path)


class FakeSender:
    def __init__(self):
        self.sent = []

    async def send(self, payload):
        self.sent.append(json.loads(payload))


class BotSafetyTests(unittest.TestCase):
    def test_cq_codes_in_model_text_are_escaped(self):
        self.assertEqual(_escape_cq("[CQ:at,qq=all] 你好"), "&#91;CQ:at,qq=all&#93; 你好")
        self.assertEqual(_escape_cq("a&b"), "a&amp;b")

    def test_split_text_never_loops_with_zero_max_len(self):
        segs = _split_text("abc", 0)
        self.assertEqual("".join(segs), "abc")
        self.assertTrue(all(segs))

    def test_send_group_reply_escapes_text_and_uid(self):
        ws = FakeSender()
        ok = asyncio.run(send_group_reply(ws, "123", "456x", "[CQ:at,qq=all] hi"))
        self.assertTrue(ok)
        msg = ws.sent[0]["params"]["message"]
        self.assertTrue(msg.startswith("[CQ:at,qq=456] "))
        self.assertIn("&#91;CQ:at,qq=all&#93;", msg)

    def test_parse_ws_endpoint(self):
        self.assertEqual(_parse_ws_endpoint("ws://127.0.0.1:3001"), ("127.0.0.1", 3001))
        self.assertEqual(_parse_ws_endpoint("ws://0.0.0.0:6700/onebot?x=1"), ("0.0.0.0", 6700))
        self.assertEqual(_parse_ws_endpoint(""), ("127.0.0.1", 3001))
        self.assertEqual(_parse_ws_endpoint("ws://[::1]:3001"), ("::1", 3001))

    def test_client_token_from_header_or_query(self):
        self.assertEqual(_client_token(FakeWS({"Authorization": "Bearer secret"})), "secret")
        self.assertEqual(_client_token(FakeWS({"authorization": "tok2"})), "tok2")
        self.assertEqual(_client_token(FakeWS({}, "/onebot?access_token=tok")), "tok")
        self.assertEqual(_client_token(FakeWS({}, "/onebot")), "")

    def test_action_response_records_sent_message_id(self):
        from types import SimpleNamespace

        from src.bot.message_handler import BotState
        from src.bot.rate_limiter import RateLimiter
        from src.bot.ws_handler import _dispatch

        state = BotState()
        frame = json.dumps({"status": "ok", "retcode": 0, "data": {"message_id": 987654}, "echo": "send_1"})
        asyncio.run(
            _dispatch(
                frame,
                FakeSender(),
                state,
                RateLimiter(),
                SimpleNamespace(access_token=""),
                asyncio.Queue(),
            )
        )
        self.assertIn("987654", state.sent_message_ids)
        # non-dict frames must not raise
        for raw in ("[]", "123", '"x"', b"\xff\xfe"):
            asyncio.run(
                _dispatch(raw, FakeSender(), state, RateLimiter(), SimpleNamespace(), asyncio.Queue())
            )


if __name__ == "__main__":
    unittest.main()
