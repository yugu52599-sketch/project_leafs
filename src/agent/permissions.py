"""Permission classification, dangerous-command blacklist, diff previews and
the user approval gate for agent tool calls."""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Callable

from src.agent.tools import PathEscapeError, resolve_in_workspace

READ_ONLY_TOOLS = {"read_file", "list_dir", "grep", "web_fetch"}
WRITE_TOOLS = {"write_file", "edit_file"}
EXEC_TOOLS = {"run_command"}

_DANGEROUS_SOURCE = [
    # Recursive / forced deletes
    r"\brm\s+(?:-[a-z]+\s+)*-[a-z]*(?:r|f)[a-z]*",
    r"\bdel\s+/[fsq]\b",
    r"\b(?:rmdir|rd)\s+/s\b",
    r"\bremove-item\b[^\n]*-recurse\b",
    r"-recurse\b[^\n]*\bremove-item\b",
    # Disk / registry / system shutdown
    r"\bformat\s+(?:[a-z]:|/)",
    r"\bformat-volume\b",
    r"\bshutdown\b",
    r"\breg\s+delete\b",
    # Process killing
    r"\btaskkill\b",
    r"\bstop-process\b",
    # Dynamic code execution / download piped into execution
    r"\biex\b",
    r"\binvoke-expression\b",
    r"\b(?:curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n]*\|\s*(?:iex|invoke-expression)\b",
    # Redirecting output into system directories
    r">\s*[a-z]:[\\/](?:windows|system32)\b",
]

_DANGEROUS_REGEXES = [
    re.compile(source, re.IGNORECASE) for source in _DANGEROUS_SOURCE
]


def is_dangerous_command(cmd: str) -> bool:
    """Return True if ``cmd`` matches any destructive-command blacklist pattern."""
    if not cmd:
        return False
    text = str(cmd)
    return any(rx.search(text) for rx in _DANGEROUS_REGEXES)


def classify_tool(name: str, args: dict) -> str:
    """Classify a tool call as ``"auto"``, ``"ask"`` or ``"deny"``."""
    args = args if isinstance(args, dict) else {}
    if name in READ_ONLY_TOOLS:
        return "auto"
    if name == "run_command":
        cmd = args.get("command", "")
        if not isinstance(cmd, str):
            cmd = str(cmd)
        return "deny" if is_dangerous_command(cmd) else "ask"
    if name in WRITE_TOOLS:
        return "ask"
    if name == "dispatch_subagent":
        # Sub-agents' own tool calls pass through the shared gate individually.
        return "auto"
    return "deny"


def make_diff_preview(name: str, args: dict, workspace: Path) -> str:
    """Build a human-readable preview shown before asking the user."""
    args = args if isinstance(args, dict) else {}

    if name == "edit_file":
        path_str = str(args.get("path", ""))
        old = str(args.get("old", ""))
        new = str(args.get("new", ""))
        try:
            target = resolve_in_workspace(workspace, path_str)
            if target.is_file():
                before = target.read_text(encoding="utf-8", errors="replace")
                after = (
                    before.replace(old, new, 1)
                    if old and old in before
                    else before
                )
                diff = difflib.unified_diff(
                    before.splitlines(),
                    after.splitlines(),
                    fromfile=f"a/{path_str}",
                    tofile=f"b/{path_str}",
                    lineterm="",
                )
                text = "\n".join(diff)
                if text:
                    return text
        except (PathEscapeError, OSError):
            pass
        return f"--- {path_str}\n-{old}\n+{new}"

    if name == "write_file":
        path_str = str(args.get("path", ""))
        content = str(args.get("content", ""))
        lines = content.splitlines()
        head = "\n".join(lines[:20])
        preview = f"write {path_str} ({len(content)} chars, {len(lines)} lines)\n{head}"
        if len(lines) > 20:
            preview += f"\n... ({len(lines) - 20} more lines)"
        return preview

    if name == "run_command":
        return str(args.get("command", ""))

    return f"{name} {args}"


class PermissionGate:
    """Decide whether a tool call may run, asking the user when needed."""

    def __init__(
        self,
        workspace: Path,
        ask_fn: Callable[[str, dict, str], str],
        *,
        auto_allow_readonly: bool = True,
    ) -> None:
        self.workspace = Path(workspace)
        self.ask_fn = ask_fn
        self.auto_allow_readonly = auto_allow_readonly
        self.allow_session: set[str] = set()

    def request(self, name: str, args: dict) -> bool:
        args = args if isinstance(args, dict) else {}
        decision = classify_tool(name, args)
        if decision == "deny":
            # Dangerous / unknown tools can never be session-allowed.
            return False
        if name in self.allow_session:
            return True
        if decision == "auto" and self.auto_allow_readonly:
            return True

        preview = make_diff_preview(name, args, self.workspace)
        answer = self.ask_fn(name, args, preview)
        answer = str(answer or "").strip().lower()
        if answer == "once":
            return True
        if answer == "always":
            self.allow_session.add(name)
            return True
        return False
