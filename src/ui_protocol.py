"""Pure helpers for the desktop-pet window protocol (state JSON + command JSONL)."""

from __future__ import annotations

import json
import math

_SCALE_MIN = 0.6
_SCALE_MAX = 1.8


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


def menu_actions(state: dict) -> list[str]:
    """Build the right-click menu action list for the targeted character."""
    chars = state.get("characters") or {}
    target = state.get("target")
    status = str((chars.get(target) or {}).get("status", "idle"))
    detached = state.get("detached") or set()
    actions: list[str] = []
    actions.append("stop_chat" if state.get("chatting") else "group_chat")
    actions.append("interrupt" if status in ("thinking", "speaking", "working") else "text_input")
    actions.append("agent")
    actions.append("zoom_in")
    actions.append("zoom_out")
    if len(chars) > 1:
        actions.append("attach" if target in detached else "detach")
    actions.extend(["settings", "toggle_awareness", "quit"])
    return actions


# ── speech bubble / hover pill ───────────────────────────────


def bubble_linger_ms(text: str) -> int:
    """How long a bubble stays after speech ends: clamp(len * 150ms, 8s, 30s)."""
    return max(8000, min(30000, len(text or "") * 150))


def pill_buttons(chatting: bool, char_count: int) -> list[tuple[str, bool]]:
    """Ordered (action, enabled) pairs for the hover pill."""
    third = ("stop_chat", True) if chatting else ("group_chat", bool(char_count >= 2))
    return [("text_input", True), ("agent", True), third, ("console", True), ("menu", True)]


# ── hit rects / click-through ────────────────────────────────


def parse_hit_rects(raw: str) -> list[tuple[float, float, float, float]]:
    """Parse the page-reported JSON array of [x, y, w, h] rects; drop malformed entries."""
    if not raw or not raw.strip():
        return []
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    out: list[tuple[float, float, float, float]] = []
    for item in data:
        if not isinstance(item, (list, tuple)) or len(item) != 4:
            continue
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in item):
            continue
        x, y, w, h = (float(v) for v in item)
        if w <= 0 or h <= 0:
            continue
        out.append((x, y, w, h))
    return out


def point_in_rects(x: float, y: float, rects) -> bool:
    for rx, ry, rw, rh in rects:
        if rx <= x <= rx + rw and ry <= y <= ry + rh:
            return True
    return False


def should_be_click_through(
    *,
    cursor: tuple[float, float],
    win_origin: tuple[int, int],
    rects,
    has_rects: bool,
    dragging: bool,
    input_open: bool,
    enabled: bool,
) -> bool:
    """Whether the pet window should currently let mouse input fall through to the desktop."""
    if not enabled or dragging or input_open or not has_rects:
        return False
    local_x = cursor[0] - win_origin[0]
    local_y = cursor[1] - win_origin[1]
    return not point_in_rects(local_x, local_y, rects)


def step_drag(accum: tuple[float, float], dx: float, dy: float) -> tuple[int, int, tuple[float, float]]:
    """Turn fractional drag deltas into whole-pixel moves, carrying the remainder."""
    ax = accum[0] + dx
    ay = accum[1] + dy
    ix = round(ax)
    iy = round(ay)
    return ix, iy, (ax - ix, ay - iy)


# ── scale + window position memory ───────────────────────────


def clamp_scale(scale) -> float:
    try:
        value = float(scale)
    except (TypeError, ValueError):
        return 1.0
    if math.isnan(value) or math.isinf(value):
        return 1.0
    return max(_SCALE_MIN, min(_SCALE_MAX, value))


def scaled_window_size(base: tuple[int, int], scale: float) -> tuple[int, int]:
    return (max(1, round(base[0] * scale)), max(1, round(base[1] * scale)))


def anchored_origin(origin: tuple[int, int], old_size: tuple[int, int], new_size: tuple[int, int]) -> tuple[int, int]:
    """Keep the bottom-center of the window fixed while resizing."""
    return (
        origin[0] + (old_size[0] - new_size[0]) // 2,
        origin[1] + (old_size[1] - new_size[1]),
    )


def format_window_state(x: int, y: int, scale: float) -> str:
    return json.dumps({"main": [int(x), int(y)], "scale": round(float(scale), 3)})


def parse_window_state(raw: str) -> dict:
    out: dict = {"pos": None, "scale": None}
    try:
        data = json.loads(raw or "")
    except (json.JSONDecodeError, TypeError):
        return out
    if not isinstance(data, dict):
        return out
    main = data.get("main")
    if (
        isinstance(main, (list, tuple))
        and len(main) == 2
        and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
            for v in main
        )
    ):
        out["pos"] = (int(main[0]), int(main[1]))
    scale = data.get("scale")
    if isinstance(scale, (int, float)) and not isinstance(scale, bool) and math.isfinite(float(scale)):
        out["scale"] = float(scale)
    return out


def clamp_window_position(
    x: int, y: int, width: int, height: int, screens: list[tuple[int, int, int, int]]
) -> tuple[int, int]:
    """Keep a position that intersects any screen; otherwise clamp it onto the first screen."""
    if not screens:
        return int(x), int(y)
    for sx, sy, sw, sh in screens:
        if x < sx + sw and x + width > sx and y < sy + sh and y + height > sy:
            return int(x), int(y)
    sx, sy, sw, sh = screens[0]
    return (max(sx, min(int(x), sx + sw - width)), max(sy, min(int(y), sy + sh - height)))


def resolve_window_origin(
    configured: tuple[int, int],
    saved: tuple[int, int] | None,
    size: tuple[int, int],
    screens: list[tuple[int, int, int, int]],
) -> tuple[int, int]:
    """Explicit L2D_WINDOW_X/Y wins; else saved position clamped to screens; else configured."""
    if configured[0] >= 0 and configured[1] >= 0:
        return configured
    if saved is not None:
        return clamp_window_position(saved[0], saved[1], size[0], size[1], screens)
    return configured
