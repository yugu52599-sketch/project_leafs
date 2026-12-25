"""WebSocket lifecycle — OneBot v11 reverse WebSocket server.

NapCatQQ connects to US (we are the server), which is the standard
OneBot v11 reverse-ws pattern and tends to be more reliable.
"""

from __future__ import annotations

import asyncio
import json

import websockets
from websockets.server import serve
from websockets.exceptions import ConnectionClosed

from src.bot.message_handler import BotState, handle_incoming_message
from src.bot.rate_limiter import RateLimiter


async def connect_ws(
    bot_settings,
    state: BotState,
    rate_limiter: RateLimiter,
    message_queue: asyncio.Queue,
) -> None:
    """Start a WebSocket server.  NapCatQQ connects to us as a client."""

    ws_url = bot_settings.ws_url  # e.g. ws://127.0.0.1:3001
    # Parse host:port from the URL
    host = "127.0.0.1"
    port = 3001
    if "://" in ws_url:
        parts = ws_url.split("://")[1].split(":")
        host = parts[0]
    if ":" in ws_url.split("://")[1]:
        port = int(ws_url.split("://")[1].split(":")[1])

    print(f"[Bot] WebSocket 服务器启动在: ws://{host}:{port}")
    print("[Bot] 等待 NapCatQQ 连接...")

    async def _on_client(ws):
        """Handle a single client connection (NapCatQQ)."""
        remote = ws.remote_address
        print(f"[Bot] [OK] NapCatQQ 已连接: {remote}")
        state.ws = ws  # make available for sending replies
        try:
            async for raw_message in ws:
                await _dispatch(
                    raw_message, ws, state, rate_limiter, bot_settings, message_queue
                )
        except ConnectionClosed as exc:
            print(f"[Bot] NapCatQQ 连接关闭: code={exc.code} reason={exc.reason}")
        except Exception as exc:
            print(f"[Bot] 连接异常: {type(exc).__name__}: {exc}")
        finally:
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
    except json.JSONDecodeError:
        print(f"[Bot] 收到无效 JSON: {str(raw_message)[:200]}")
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
