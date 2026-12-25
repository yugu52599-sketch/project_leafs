import json
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path

from src.agent.approval import wait_for_approval, write_approval_request, read_approval_result
from src.agent.loop import AgentLoop, AgentResult
from src.agent.permissions import PermissionGate
from src.agent.subagent import make_dispatch_tool
from src.agent.tools import ToolResult
from src.characters import CharacterPack
from src.llm_client import ToolCall, ToolReply


def _packs(root: Path):
    lead = CharacterPack(
        id="mutsumi",
        name="睦",
        agent={"role": "lead", "tools": ["read_file", "list_dir", "run_command"]},
    )
    sub = CharacterPack(
        id="sakiko",
        name="祥子",
        agent={"role": "sub", "tools": ["read_file", "run_command", "write_file"]},
        root=root / "sakiko",
    )
    companion = CharacterPack(id="other", name="旁人", agent={"role": "companion", "tools": ["read_file"]})
    return [lead, sub, companion]


class FakeLoop:
    def __init__(self, result_text="子代理报告"):
        self.result_text = result_text
        self.runs = []

    def run(self, system_prompt, task, stop_event, on_phase=None, *, actor="lead"):
        self.runs.append({"system_prompt": system_prompt, "task": task, "actor": actor})
        return AgentResult(ok=True, summary=self.result_text, turns=1, stop_reason="completed", log=[])


class DispatchToolTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.packs = _packs(self.root)
        self.loop_kwargs = {}
        self.fake = FakeLoop()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _make(self, transcript=None):
        def make_loop(pack, *, tools, system_prompt, actor, max_turns):
            self.loop_kwargs = {"pack": pack, "tools": tools, "system_prompt": system_prompt, "actor": actor, "max_turns": max_turns}
            return self.fake

        return make_dispatch_tool(
            self.packs, "mutsumi",
            make_loop=make_loop,
            transcript=transcript,
            stop_event=threading.Event(),
            lead_tools=["read_file", "list_dir", "run_command"],
            lead_max_turns=20,
        )

    def test_dispatch_to_sub_success(self):
        spec, handler = self._make()
        self.assertEqual(spec["name"], "dispatch_subagent")
        res = handler({"character_id": "sakiko", "task": "查一下 a.txt"})
        self.assertTrue(res.ok)
        self.assertIn("子代理报告", res.output)
        self.assertEqual(self.loop_kwargs["actor"], "sakiko")
        self.assertEqual(self.loop_kwargs["tools"], ["read_file", "run_command"])
        self.assertEqual(self.loop_kwargs["max_turns"], 8)
        self.assertEqual(self.fake.runs[0]["task"], "查一下 a.txt")

    def test_dispatch_rejects_unknown_or_non_sub(self):
        _, handler = self._make()
        self.assertFalse(handler({"character_id": "missing", "task": "x"}).ok)
        self.assertFalse(handler({"character_id": "mutsumi", "task": "x"}).ok)
        self.assertFalse(handler({"character_id": "other", "task": "x"}).ok)
        self.assertFalse(handler({"character_id": "sakiko", "task": "  "}).ok)

    def test_dispatch_records_transcript(self):
        from src.group_chat import Transcript

        tr = Transcript(names={"mutsumi": "睦", "sakiko": "祥子"})
        _, handler = self._make(transcript=tr)
        handler({"character_id": "sakiko", "task": "查一下 a.txt"})
        rendered = tr.render()
        self.assertIn("睦 → 祥子", rendered)
        self.assertIn("子代理报告", rendered)


class ApprovalProtocolTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.req = self.dir / "agent_approval.json"
        self.res = self.dir / "agent_approval_result.json"

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_request_and_result(self):
        write_approval_request(self.req, "r1", "sakiko", "write_file", '{"path":"a"}', "diff...")
        data = json.loads(self.req.read_text(encoding="utf-8"))
        self.assertEqual(data["id"], "r1")
        self.assertEqual(data["tool"], "write_file")

        def answer():
            time.sleep(0.1)
            self.res.write_text(json.dumps({"id": "r1", "decision": "always"}), encoding="utf-8")

        t = threading.Thread(target=answer)
        t.start()
        decision = wait_for_approval(self.req, self.res, "r1", timeout=3.0, poll=0.05)
        t.join()
        self.assertEqual(decision, "always")
        self.assertEqual(read_approval_result(self.res, "r1"), "always")
        self.assertIsNone(read_approval_result(self.res, "other"))

    def test_timeout_denies(self):
        decision = wait_for_approval(self.req, self.res, "r2", timeout=0.3, poll=0.05)
        self.assertEqual(decision, "deny")
        self.assertFalse(self.req.exists())


class LoopCustomToolTests(unittest.TestCase):
    def test_dispatch_handler_in_loop(self):
        ws = Path(tempfile.mkdtemp())
        try:
            called = []

            class Client:
                def __init__(self):
                    self.n = 0

                def chat_with_tools(self, messages, tools):
                    self.n += 1
                    if self.n == 1:
                        return ToolReply(content="", tool_calls=[ToolCall("1", "dispatch_subagent", {"character_id": "sakiko", "task": "t"})])
                    return ToolReply(content="收到汇报", tool_calls=[])

            spec = {"name": "dispatch_subagent", "description": "d", "parameters": {"type": "object", "properties": {}}}
            handlers = {"dispatch_subagent": lambda args: (called.append(args), ToolResult(ok=True, output="汇报"))[1]}
            loop = AgentLoop(
                Client(), ["dispatch_subagent"], ws, PermissionGate(ws, ask_fn=lambda n, a, p: "once"),
                extra_tools=[spec], tool_handlers=handlers,
            )
            res = loop.run("s", "t", threading.Event())
            self.assertTrue(res.ok)
            self.assertEqual(called[0]["character_id"], "sakiko")
        finally:
            shutil.rmtree(ws, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
