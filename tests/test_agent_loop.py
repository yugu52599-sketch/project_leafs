import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

from src.agent.loop import AgentLoop, AgentResult
from src.agent.permissions import PermissionGate
from src.llm_client import ToolCall, ToolReply


class ScriptedClient:
    def __init__(self, replies):
        self._replies = list(replies)
        self.requests = []

    def chat_with_tools(self, messages, tools):
        self.requests.append((messages, tools))
        if not self._replies:
            return ToolReply(content="done", tool_calls=[])
        return self._replies.pop(0)


class AgentLoopTests(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp())
        (self.ws / "a.txt").write_text("hello world", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_simple_tool_then_answer(self):
        client = ScriptedClient(
            [
                ToolReply(content="", tool_calls=[ToolCall("1", "read_file", {"path": "a.txt"})]),
                ToolReply(content="完成：a.txt 是 hello world", tool_calls=[]),
            ]
        )
        gate = PermissionGate(self.ws, ask_fn=lambda name, args, prev: "once")
        loop = AgentLoop(client, ["read_file"], self.ws, gate)
        res = loop.run("sys", "read a.txt", threading.Event())
        self.assertIsInstance(res, AgentResult)
        self.assertTrue(res.ok)
        self.assertEqual(res.turns, 2)
        self.assertIn("完成", res.summary)
        msgs = client.requests[1][0]
        tool_msgs = [m for m in msgs if m.get("role") == "tool"]
        self.assertTrue(tool_msgs and "hello world" in tool_msgs[0]["content"])

    def test_gate_denial_continues(self):
        client = ScriptedClient(
            [
                ToolReply(content="", tool_calls=[ToolCall("1", "write_file", {"path": "b.txt", "content": "x"})]),
                ToolReply(content="好，被拒绝了", tool_calls=[]),
            ]
        )
        gate = PermissionGate(self.ws, ask_fn=lambda name, args, prev: "deny")
        loop = AgentLoop(client, ["write_file"], self.ws, gate)
        res = loop.run("sys", "write b", threading.Event())
        self.assertTrue(res.ok)
        self.assertEqual(res.stop_reason, "completed")
        self.assertFalse((self.ws / "b.txt").exists())
        self.assertEqual(res.log[0]["approved"], False)
        tool_msgs = [m for m in client.requests[1][0] if m.get("role") == "tool"]
        self.assertIn("拒绝", tool_msgs[0]["content"])

    def test_max_turns(self):
        replies = [ToolReply(content="", tool_calls=[ToolCall(str(i), "list_dir", {"path": "."})]) for i in range(5)]
        client = ScriptedClient(replies)
        gate = PermissionGate(self.ws, ask_fn=lambda n, a, p: "once")
        loop = AgentLoop(client, ["list_dir"], self.ws, gate, max_turns=2)
        res = loop.run("s", "t", threading.Event())
        self.assertEqual(res.stop_reason, "max_turns")
        self.assertFalse(res.ok)
        self.assertEqual(res.turns, 2)

    def test_loop_detected(self):
        replies = [ToolReply(content="", tool_calls=[ToolCall(str(i), "list_dir", {"path": "."})]) for i in range(6)]
        client = ScriptedClient(replies)
        loop = AgentLoop(client, ["list_dir"], self.ws, PermissionGate(self.ws, ask_fn=lambda n, a, p: "once"))
        res = loop.run("s", "t", threading.Event())
        self.assertEqual(res.stop_reason, "loop_detected")

    def test_stopped(self):
        ev = threading.Event()
        ev.set()
        client = ScriptedClient([ToolReply(content="x", tool_calls=[])])
        loop = AgentLoop(client, ["read_file"], self.ws, PermissionGate(self.ws, ask_fn=lambda n, a, p: "once"))
        res = loop.run("s", "t", ev)
        self.assertEqual(res.stop_reason, "stopped")
        self.assertFalse(res.ok)
        self.assertEqual(len(client.requests), 0)

    def test_audit_log(self):
        audit = self.ws / "logs"
        client = ScriptedClient(
            [
                ToolReply(content="", tool_calls=[ToolCall("1", "read_file", {"path": "a.txt"})]),
                ToolReply(content="done", tool_calls=[]),
            ]
        )
        loop = AgentLoop(
            client, ["read_file"], self.ws,
            PermissionGate(self.ws, ask_fn=lambda n, a, p: "once"),
            audit_dir=audit,
        )
        loop.run("s", "t", threading.Event(), actor="sub")
        files = list(audit.glob("*.jsonl"))
        self.assertEqual(len(files), 1)
        rec = json.loads(files[0].read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(rec["tool"], "read_file")
        self.assertTrue(rec["approved"])
        self.assertEqual(rec["actor"], "sub")

    def test_tools_filtered_by_whitelist(self):
        client = ScriptedClient([ToolReply(content="done", tool_calls=[])])
        loop = AgentLoop(client, ["read_file"], self.ws, PermissionGate(self.ws, ask_fn=lambda n, a, p: "once"))
        loop.run("s", "t", threading.Event())
        tools_sent = client.requests[0][1]
        self.assertEqual([t["name"] for t in tools_sent], ["read_file"])


if __name__ == "__main__":
    unittest.main()
