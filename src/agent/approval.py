"""File-based approval protocol between the app (agent loop) and the desktop UI.

app writes runtime/agent_approval.json -> desktop UI shows the approval bar and
writes runtime/agent_approval_result.json -> app polls the result file.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path


def new_request_id() -> str:
    return uuid.uuid4().hex[:12]


def write_approval_request(
    path: Path,
    request_id: str,
    actor: str,
    tool: str,
    args_summary: str,
    preview: str,
    ts: float | None = None,
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "id": request_id,
        "actor": actor,
        "tool": tool,
        "args_summary": args_summary,
        "preview": preview,
        "ts": int(ts if ts is not None else time.time()),
    }
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def read_approval_result(path: Path, request_id: str) -> str | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(data, dict) and str(data.get("id")) == str(request_id):
        decision = str(data.get("decision", "")).lower()
        if decision in ("once", "always", "deny"):
            return decision
    return None


def wait_for_approval(
    request_path: Path,
    result_path: Path,
    request_id: str,
    *,
    timeout: float = 120.0,
    poll: float = 0.2,
    cancel_event=None,
) -> str:
    request_path = Path(request_path)
    deadline = time.monotonic() + max(0.0, timeout)
    try:
        while time.monotonic() < deadline:
            decision = read_approval_result(result_path, request_id)
            if decision is not None:
                return decision
            if cancel_event is not None and cancel_event.is_set():
                return "deny"
            time.sleep(poll)
    finally:
        try:
            request_path.unlink()
        except OSError:
            pass
    return "deny"
