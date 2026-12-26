"""Lead agent dispatches sub-tasks to on-screen sub-agent characters."""

from __future__ import annotations

import threading
from pathlib import Path

from src.agent.tools import ToolResult
from src.config import _load_context_text

DISPATCH_TOOL_SPEC = {
    "name": "dispatch_subagent",
    "description": "把子任务交给在场且被设为子代理（agent.role=sub）的角色，返回其最终汇报。",
    "parameters": {
        "type": "object",
        "properties": {
            "character_id": {"type": "string", "description": "子代理角色 id"},
            "task": {"type": "string", "description": "交给子代理的任务描述"},
        },
        "required": ["character_id", "task"],
    },
}


def _role_text(pack) -> str:
    root = getattr(pack, "root", None)
    for section in ("desktop", "bot"):
        block = getattr(pack, section, None)
        if not isinstance(block, dict):
            continue
        rc = block.get("role_card_path")
        if not rc:
            continue
        p = Path(rc)
        candidates = [p] if p.is_absolute() else [Path.cwd() / p]
        if root is not None:
            candidates.append(Path(root) / p.name)
        for cand in candidates:
            if cand.is_file():
                text = _load_context_text(str(cand))
                if text:
                    return text
    return getattr(pack, "name", "")


def make_dispatch_tool(
    chars: list,
    lead_id: str,
    *,
    make_loop,
    transcript=None,
    stop_event=None,
    lead_tools: list[str] | None = None,
    lead_max_turns: int = 20,
    sub_max_turns: int = 8,
):
    by_id = {c.id: c for c in chars}
    lead = by_id.get(lead_id)

    def handler(args: dict) -> ToolResult:
        args = args if isinstance(args, dict) else {}
        cid = str(args.get("character_id", "")).strip()
        task = str(args.get("task", "")).strip()
        if not task:
            return ToolResult(ok=False, output="", error="缺少 task")
        pack = by_id.get(cid)
        if pack is None:
            return ToolResult(ok=False, output="", error=f"角色 {cid} 不在场")
        if cid == lead_id:
            return ToolResult(ok=False, output="", error="不能派任务给自己")
        role = str((pack.agent or {}).get("role", "companion"))
        if role != "sub":
            return ToolResult(ok=False, output="", error=f"{pack.name} 不是子代理角色（agent.role={role}）")
        raw_tools = [str(t) for t in ((pack.agent or {}).get("tools") or [])]
        tools = [t for t in raw_tools if (lead_tools is None or t in lead_tools)]
        system_prompt = (
            _role_text(pack)
            + "\n\n[工作模式·子代理] 你被主角色委派了一个子任务。直接使用可用工具去完成它，"
            "然后用你自己的角色口吻简短汇报结果（300 字以内）。不要替别人发言，不要跑题。"
        ).strip()
        loop = make_loop(
            pack,
            tools=tools,
            system_prompt=system_prompt,
            actor=pack.id,
            max_turns=min(int(lead_max_turns), int(sub_max_turns)),
        )
        ev = stop_event if stop_event is not None else threading.Event()
        res = loop.run(system_prompt, task, ev)
        if transcript is not None:
            lead_name = lead.name if lead is not None else lead_id
            transcript.append("task", f"{lead_name} → {pack.name}: {task}")
            if res.summary:
                transcript.append(pack.id, res.summary)
        output = res.summary or (
            "（子代理未给出结论）" if res.ok else f"（子代理中止：{res.stop_reason}）"
        )
        error = "" if res.ok else (res.summary or f"子代理中止：{res.stop_reason}")
        return ToolResult(ok=res.ok, output=output[:4096], error=error)

    return DISPATCH_TOOL_SPEC, handler
