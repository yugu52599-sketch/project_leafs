"""Pure helpers for the desktop-pet window protocol (state JSON + command JSONL)."""

from __future__ import annotations

import json


def assign_windows(active_ids: list[str], detached: set[str]) -> dict[str, list[str]]:
    """Group characters into the main window (side-by-side) and detached windows."""
    ids = list(active_ids or [])
    detached = set(detached or ())
    out: dict[str, list[str]] = {}
    main = [cid for cid in ids if cid not in detached]
    if main:
        out["main"] = main
    for cid in ids:
        if cid in detached:
            out[f"detached:{cid}"] = [cid]
    return out


def parse_command_line(line: str) -> dict | None:
    if not line or not line.strip():
        return None
    try:
        cmd = json.loads(line)
    except json.JSONDecodeError:
        return None
    return cmd if isinstance(cmd, dict) else None


def window_size_for(count: int, base: tuple[int, int] = (360, 500), per_extra: int = 320) -> tuple[int, int]:
    n = max(1, int(count))
    return (base[0] + per_extra * (n - 1), base[1])
