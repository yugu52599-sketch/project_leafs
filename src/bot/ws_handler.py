"""WebSocket lifecycle — OneBot v11 reverse WebSocket server.

NapCatQQ connects to US (we are the server), which is the standard
OneBot v11 reverse-ws pattern and tends to be more reliable.
"""

from __future__ import annotations

import asyncio
import json
from urllib.parse import parse_qs, urlparse

from websockets.exceptions import ConnectionClosed
from websockets.server import serve

from src.bot.message_handler import BotState, handle_incoming_message
from src.bot.rate_limiter import RateLimiter


def _parse_ws_endpoint(ws_url: str) -> tuple[str, int]:
    """Host/port we listen on (NapCatQQ connects to us; path/query are ignored)."""
    parsed = urlparse((ws_url or "").strip())
    host = parsed.hostname or "127.0.0.1"
    try:
        port = int(parsed.port or 3001)
    except ValueError:
        port = 3001
    return host, port


def _client_token(ws) -> str:
    """Extract the access token a OneBot client presented (Bearer header or query)."""
    try:
        req = getattr(ws, "request", None)
        if req is None:
            return ""
        headers = getattr(req, "headers", None) or {}
        auth = headers.get("Authorization") or headers.get("authorization") or ""
        if isinstance(auth, str) and auth:
            if auth.lower().startswith("bearer "):
                return auth[7:].strip()
            return auth.strip()
        path = getattr(req, "path", "") or ""
        if "?" in path:
            qs = parse_qs(urlparse(path).query)
            values = qs.get("access_token") or qs.get("token") or []
            if values:
                return str(values[0])
    except Exception:  # noqa: BLE001
        pass
    return ""


async def connect_ws(
    bot_settings,
    state: BotState,
    rate_limiter: RateLimiter,
    message_queue: asyncio.Queue,
) -> None:
    """Start a WebSocket server.  NapCatQQ connects to us as a client."""

    host, port = _parse_ws_endpoint(bot_settings.ws_url)
    expected_token = str(getattr(bot_settings, "access_token", "") or "").strip()

    print(f"[Bot] WebSocket 服务器启动在: ws://{host}:{port}")
    if expected_token:
        print("[Bot] 已启用 Access Token 校验。")
    print("[Bot] 等待 NapCatQQ 连接...")

    async def _on_client(ws):
        """Handle a single client connection (NapCatQQ)."""
        if expected_token and _client_token(ws) != expected_token:
            print("[Bot] 拒绝连接：Access Token 不匹配。")
            try:
                await ws.close(code=1008, reason="invalid access token")
            except Exception:  # noqa: BLE001
                pass
            return
        remote = ws.remote_address
        print(f"[Bot] [OK] NapCatQQ 已连接: {remote}")
        state.ws = ws  # make available for sending replies
        try:
            async for raw_message in ws:
                try:
                    await _dispatch(
                        raw_message, ws, state, rate_limiter, bot_settings, message_queue
                    )
                except ConnectionClosed:
                    raise
                except Exception as exc:  # noqa: BLE001
                    # A bad frame must not drop the NapCatQQ connection.
                    print(f"[Bot] 处理消息失败: {type(exc).__name__}: {exc}")
        except ConnectionClosed as exc:
            print(f"[Bot] NapCatQQ 连接关闭: code={exc.code} reason={exc.reason}")
        except Exception as exc:
            print(f"[Bot] 连接异常: {type(exc).__name__}: {exc}")
        finally:
            if state.ws is ws:
                state.ws = None

    async with serve(_on_client, host, port):
        await asyncio.Future()  # run forever


async def _dispatch(
    raw_message: str | bytes,
    ws,
    state: BotState,
    rate_limiter: RateLimiter,
    bot_settings,
    message_queue: asyncio.Queue,
) -> None:
    """Parse a raw WebSocket frame and route to the appropriate handler."""

    try:
        event = json.loads(
            raw_message if isinstance(raw_message, str) else raw_message.decode("utf-8")
        )
    except (json.JSONDecodeError, UnicodeDecodeError):
        print(f"[Bot] 收到无效 JSON: {str(raw_message)[:200]}")
        return
    if not isinstance(event, dict):
        return

    # Action responses (e.g. send_group_msg) carry no post_type; remember the
    # returned message_id so reply-chain triggers can recognise replies to us.
    if "post_type" not in event and isinstance(event.get("echo"), str):
        echo = event["echo"]
        data = event.get("data")
        if echo.startswith("send_") and isinstance(data, dict) and data.get("message_id") is not None:
            state.sent_message_ids.add(str(data["message_id"]))
            while len(state.sent_message_ids) > 500:
                state.sent_message_ids.pop()
        return

    post_type = event.get("post_type", "")

    # ── meta_event ──
    if post_type == "meta_event":
        meta_type = event.get("meta_event_type", "")
        if meta_type == "lifecycle":
            state.self_id = str(event.get("self_id", ""))
            print(f"[Bot] 已获取机器人 QQ 号: {state.self_id}")
        elif meta_type == "heartbeat":
            pass
        return

    # ── message ──
    if post_type == "message":
        message_type = event.get("message_type", "")
        if message_type != "group":
            return

        await handle_incoming_message(
            event, state, bot_settings, rate_limiter, message_queue
        )
        return

    # ── notice / request ──
    # (ignored for now)
    return
