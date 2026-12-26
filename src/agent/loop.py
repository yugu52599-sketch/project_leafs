"""Minimal self-built agent loop: think -> tool calls -> permission gate -> execute -> observe."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from src.agent.permissions import PermissionGate
from src.agent.tools import TOOL_SPECS, ToolResult, execute_tool


@dataclass
class AgentResult:
    ok: bool
    summary: str
    turns: int
    stop_reason: str
    log: list[dict] = field(default_factory=list)


class AgentLoop:
    def __init__(
        self,
        client,
        tools: list[str],
        workspace: Path,
        gate: PermissionGate,
        *,
        max_turns: int = 20,
        max_seconds: int = 600,
        audit_dir: Path | None = None,
        extra_tools: list[dict] | None = None,
        tool_handlers: dict | None = None,
    ) -> None:
        self._client = client
        self._allowed = set(tools or [])
        self._tools = [t for t in TOOL_SPECS if t["name"] in self._allowed]
        if extra_tools:
            self._tools.extend(extra_tools)
        self._handlers = dict(tool_handlers or {})
        self._workspace = Path(workspace)
        self._gate = gate
        self._max_turns = max(1, int(max_turns))
        self._max_seconds = max(1, int(max_seconds))
        self._audit_dir = Path(audit_dir) if audit_dir else None

    def _audit(self, record: dict) -> None:
        if self._audit_dir is None:
            return
        try:
            self._audit_dir.mkdir(parents=True, exist_ok=True)
            day = time.strftime("%Y%m%d")
            with (self._audit_dir / f"{day}.jsonl").open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass

    @staticmethod
    def _args_summary(args: dict) -> str:
        try:
            s = json.dumps(args, ensure_ascii=False)
        except (TypeError, ValueError):
            s = str(args)
        return s[:200]

    def run(
        self,
        system_prompt: str,
        task: str,
        stop_event: threading.Event,
        on_phase: Callable[[str], None] | None = None,
        *,
        actor: str = "lead",
    ) -> AgentResult:
        messages: list[dict] = [
            {"role": "user", "content": task},
        ]
        if system_prompt:
            messages.insert(0, {"role": "system", "content": system_prompt})
        # The uniform chat_with_tools message format has no "system" role on
        # Anthropic; fold the system prompt into the first user message there.
        deadline = time.monotonic() + self._max_seconds
        turns = 0
        log: list[dict] = []
        last_key: str | None = None
        repeat = 0
        if on_phase is not None:
            try:
                on_phase("working")
            except Exception:  # noqa: BLE001
                pass

        def _done(ok: bool, summary: str, reason: str) -> AgentResult:
            if on_phase is not None:
                try:
                    on_phase("done")
                except Exception:  # noqa: BLE001
                    pass
            return AgentResult(ok=ok, summary=summary, turns=turns, stop_reason=reason, log=log)

        while True:
            if stop_event is not None and stop_event.is_set():
                return _done(False, "", "stopped")
            if turns >= self._max_turns:
                return _done(False, "", "max_turns")
            if time.monotonic() >= deadline:
                return _done(False, "", "timeout")
            try:
                reply = self._client.chat_with_tools(messages, self._tools)
            except Exception as exc:  # noqa: BLE001
                print(f"[Agent] 模型调用失败：{exc}")
                return _done(False, str(exc), "error")
            turns += 1
            calls = list(reply.tool_calls or [])
            if not calls:
                return _done(True, (reply.content or "").strip(), "completed")
            messages.append(
                {
                    "role": "assistant",
                    "content": reply.content or "",
                    "tool_calls": [
                        {"id": tc.id, "name": tc.name, "arguments": tc.arguments} for tc in calls
                    ],
                }
            )
            for tc in calls:
                key = f"{tc.name}:{json.dumps(tc.arguments, sort_keys=True, ensure_ascii=False)}"
                if key == last_key:
                    repeat += 1
                else:
                    last_key = key
                    repeat = 1
                if repeat >= 3:
                    return _done(False, "", "loop_detected")
                if tc.name not in self._allowed:
                    content = f"错误：工具 {tc.name} 不在允许列表中"
                    approved = False
                else:
                    try:
                        gate_ok = self._gate.request(tc.name, tc.arguments)
                    except Exception as exc:  # noqa: BLE001
                        print(f"[Agent] 权限确认失败：{exc}")
                        gate_ok = False
                    if not gate_ok:
                        content = "错误：用户拒绝了该操作"
                        approved = False
                    else:
                        approved = True
                        if tc.name in self._handlers:
                            try:
                                res = self._handlers[tc.name](tc.arguments)
                            except Exception as exc:  # noqa: BLE001
                                res = ToolResult(ok=False, output="", error=str(exc))
                        else:
                            res = execute_tool(tc.name, tc.arguments, self._workspace)
                        content = res.output if res.ok else f"错误：{res.error}"
                content = content[: 16 * 1024]
                record = {
                    "ts": int(time.time()),
                    "actor": actor,
                    "tool": tc.name,
                    "args_summary": self._args_summary(tc.arguments),
                    "ok": approved and not content.startswith("错误："),
                    "approved": approved,
                }
                log.append(record)
                self._audit(record)
                messages.append(
                    {"role": "tool", "tool_call_id": tc.id, "name": tc.name, "content": content}
                )
