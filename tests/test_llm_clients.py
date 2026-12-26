import json
import unittest
from unittest import mock

from src.llm_anthropic import AnthropicClient
from src.llm_client import ChatClient, ToolCall, ToolReply
from src.llm_factory import create_client, probe_capabilities
from src.providers import ProviderProfile


class FakeResp:
    def __init__(self, status_code=200, json_data=None, text="", lines=None, headers=None):
        self.status_code = status_code
        self._json = json_data or {}
        self.text = text
        self._lines = lines or []
        self.headers = headers or {"Content-Type": "application/json"}
        self.content = b""

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_lines(self, decode_unicode=False):
        for line in self._lines:
            yield line


def _openai_ok(content="hello"):
    return FakeResp(json_data={"choices": [{"message": {"role": "assistant", "content": content}}]})


class ChatClientTests(unittest.TestCase):
    def test_reasoning_effort_retry_on_400(self):
        c = ChatClient("k", "https://api.deepseek.com", "deepseek-flash", "sys", reasoning_effort="none")
        first = FakeResp(status_code=400, text="Unknown parameter reasoning_effort")
        second = _openai_ok("ok")
        with mock.patch("requests.post", side_effect=[first, second]) as post:
            out = c.reply("hi")
        self.assertEqual(out, "ok")
        self.assertEqual(post.call_count, 2)
        first_payload = post.call_args_list[0].kwargs["json"]
        second_payload = post.call_args_list[1].kwargs["json"]
        self.assertEqual(first_payload.get("reasoning_effort"), "none")
        self.assertNotIn("reasoning_effort", second_payload)

    def test_reasoning_effort_absent_when_empty(self):
        c = ChatClient("k", "https://api.deepseek.com", "m", "sys", reasoning_effort="")
        with mock.patch("requests.post", return_value=_openai_ok()) as post:
            c.reply("hi")
        self.assertNotIn("reasoning_effort", post.call_args.kwargs["json"])

    def test_base_url_with_v1_not_doubled(self):
        c = ChatClient("k", "https://api.deepseek.com/v1/", "m", "sys")
        with mock.patch("requests.post", return_value=_openai_ok()) as post:
            c.reply("hi")
        self.assertEqual(post.call_args.args[0], "https://api.deepseek.com/v1/chat/completions")

    def test_stream_sets_utf8_encoding_and_closes(self):
        closed = []

        class ClosingResp(FakeResp):
            def close(self):
                closed.append(True)

        c = ChatClient("k", "https://api.deepseek.com", "m", "sys")
        resp = ClosingResp(
            lines=['data: {"choices":[{"delta":{"content":"你好"}}]}', "data: [DONE]"],
            headers={"Content-Type": "text/event-stream"},
        )
        with mock.patch("requests.post", return_value=resp):
            chunks = list(c.reply_stream("hi"))
        self.assertEqual("".join(chunks), "你好")
        self.assertEqual(resp.encoding, "utf-8")
        self.assertEqual(closed, [True])

    def test_stream_parses_sse(self):
        c = ChatClient("k", "https://api.deepseek.com", "m", "sys")
        lines = [
            "",
            ": keep-alive",
            'data: {"choices":[{"delta":{"content":"你"}}]}',
            'data: {"choices":[{"delta":{"content":"好"}}]}',
            "data: [DONE]",
        ]
        resp = FakeResp(lines=lines, headers={"Content-Type": "text/event-stream"})
        with mock.patch("requests.post", return_value=resp):
            chunks = list(c.reply_stream("hi"))
        self.assertEqual("".join(chunks), "你好")

    def test_chat_with_tools_resp(self):
        c = ChatClient("k", "https://api.deepseek.com", "m", "sys")
        resp = FakeResp(
            json_data={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'},
                                }
                            ],
                        }
                    }
                ]
            }
        )
        tools = [{"name": "read_file", "description": "read", "parameters": {"type": "object", "properties": {}}}]
        with mock.patch("requests.post", return_value=resp) as post:
            reply = c.chat_with_tools([{"role": "user", "content": "read a.txt"}], tools)
        self.assertIsInstance(reply, ToolReply)
        self.assertEqual(reply.tool_calls[0], ToolCall(id="call_1", name="read_file", arguments={"path": "a.txt"}))
        sent_tools = post.call_args.kwargs["json"]["tools"]
        self.assertEqual(sent_tools[0]["type"], "function")
        self.assertEqual(sent_tools[0]["function"]["name"], "read_file")


class AnthropicClientTests(unittest.TestCase):
    def test_reply_payload_and_parse(self):
        c = AnthropicClient("k", "https://api.anthropic.com", "claude-sonnet-4-6", "sys")
        resp = FakeResp(json_data={"content": [{"type": "text", "text": "你好"}]})
        png = "data:image/png;base64,AAAA"
        with mock.patch("requests.post", return_value=resp) as post:
            out = c.reply("看看", image_data_url=png)
        self.assertEqual(out, "你好")
        url = post.call_args.args[0]
        headers = post.call_args.kwargs["headers"]
        body = post.call_args.kwargs["json"]
        self.assertTrue(url.endswith("/v1/messages"))
        self.assertEqual(headers["anthropic-version"], "2023-06-01")
        self.assertEqual(body["system"], "sys")
        content = body["messages"][0]["content"]
        self.assertEqual(content[0]["type"], "text")
        self.assertEqual(content[1]["type"], "image")
        self.assertEqual(content[1]["source"]["media_type"], "image/png")
        self.assertEqual(content[1]["source"]["data"], "AAAA")

    def test_stream_parses_deltas(self):
        c = AnthropicClient("k", "https://api.anthropic.com", "m", "sys")
        lines = [
            "event: message_start",
            'data: {"type":"message_start"}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"你"}}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"好"}}',
            "data: [DONE]",
        ]
        resp = FakeResp(lines=lines, headers={"Content-Type": "text/event-stream"})
        with mock.patch("requests.post", return_value=resp):
            chunks = list(c.reply_stream("hi"))
        self.assertEqual("".join(chunks), "你好")

    def test_base_url_with_v1_not_doubled(self):
        c = AnthropicClient("k", "https://api.anthropic.com/v1/", "m", "sys")
        resp = FakeResp(json_data={"content": [{"type": "text", "text": "ok"}]})
        with mock.patch("requests.post", return_value=resp) as post:
            c.reply("hi")
        self.assertEqual(post.call_args.args[0], "https://api.anthropic.com/v1/messages")

    def test_chat_with_tools_extracts_system_role(self):
        c = AnthropicClient("k", "https://api.anthropic.com", "m", "")
        resp = FakeResp(json_data={"content": [{"type": "text", "text": "ok"}]})
        msgs = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "hi"}]
        with mock.patch("requests.post", return_value=resp) as post:
            c.chat_with_tools(msgs, [])
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["system"], "SYS")
        self.assertEqual(len(body["messages"]), 1)
        self.assertEqual(body["messages"][0]["role"], "user")

    def test_chat_with_tools_parses_tool_use(self):
        c = AnthropicClient("k", "https://api.anthropic.com", "m", "sys")
        resp = FakeResp(
            json_data={
                "stop_reason": "tool_use",
                "content": [
                    {"type": "text", "text": "ok"},
                    {"type": "tool_use", "id": "tu_1", "name": "read_file", "input": {"path": "a.txt"}},
                ],
            }
        )
        tools = [{"name": "read_file", "description": "read", "parameters": {"type": "object", "properties": {}}}]
        messages = [
            {"role": "user", "content": "read a"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "tu_0", "name": "list_dir", "arguments": {"path": "."}}],
            },
            {"role": "tool", "tool_call_id": "tu_0", "name": "list_dir", "content": "a.txt"},
        ]
        with mock.patch("requests.post", return_value=resp) as post:
            reply = c.chat_with_tools(messages, tools)
        self.assertEqual(reply.content, "ok")
        self.assertEqual(reply.tool_calls[0], ToolCall(id="tu_1", name="read_file", arguments={"path": "a.txt"}))
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["tools"][0]["input_schema"], tools[0]["parameters"])
        # assistant tool_use and tool_result conversion
        asst = body["messages"][1]["content"]
        self.assertTrue(any(b.get("type") == "tool_use" and b.get("id") == "tu_0" for b in asst))
        tool_msg = body["messages"][2]
        self.assertEqual(tool_msg["role"], "user")
        self.assertEqual(tool_msg["content"][0]["type"], "tool_result")
        self.assertEqual(tool_msg["content"][0]["tool_use_id"], "tu_0")


class FactoryTests(unittest.TestCase):
    def _profile(self, protocol):
        return ProviderProfile(
            id="p", name="p", protocol=protocol, base_url="https://x", api_key="k", models={"chat": "m"}
        )

    def test_create_client_dispatch(self):
        self.assertIsInstance(create_client(self._profile("openai_chat")), ChatClient)
        self.assertIsInstance(create_client(self._profile("anthropic_messages")), AnthropicClient)

    def test_create_client_reasoning_effort_override(self):
        c = create_client(self._profile("openai_chat"), reasoning_effort="high")
        self.assertEqual(c._reasoning_effort, "high")
        p = self._profile("openai_chat")
        p.extra = {"reasoning_effort": "low"}
        self.assertEqual(create_client(p)._reasoning_effort, "low")

    def test_probe_capabilities(self):
        def fake_post(url, *args, **kwargs):
            body = kwargs.get("json", {})
            is_anthropic = str(url).endswith("/v1/messages")
            if body.get("stream"):
                if is_anthropic:
                    return FakeResp(
                        lines=['data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"ok"}}'],
                        headers={"Content-Type": "text/event-stream"},
                    )
                return FakeResp(
                    lines=['data: {"choices":[{"delta":{"content":"ok"}}]}', "data: [DONE]"],
                    headers={"Content-Type": "text/event-stream"},
                )
            if is_anthropic:
                return FakeResp(json_data={"content": [{"type": "text", "text": "ok"}]})
            return FakeResp(json_data={"choices": [{"message": {"content": "ok"}}]})

        with mock.patch("requests.post", side_effect=fake_post):
            caps = probe_capabilities(self._profile("openai_chat"))
        self.assertTrue(caps["chat"])
        self.assertTrue(caps["stream"])
        self.assertTrue(caps["vision"])
        self.assertTrue(caps["tools"])

        with mock.patch("requests.post", side_effect=RuntimeError("down")):
            caps = probe_capabilities(self._profile("anthropic_messages"))
        self.assertEqual(caps, {"chat": False, "stream": False, "vision": False, "tools": False})


if __name__ == "__main__":
    unittest.main()
