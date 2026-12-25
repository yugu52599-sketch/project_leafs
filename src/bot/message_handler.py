"""Core processing pipeline per incoming group message."""

from __future__ import annotations

import asyncio
import random
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from src.bot.image_utils import fetch_image_data_urls
from src.bot.onebot_parser import ParsedMessage, parse_message
from src.bot.rate_limiter import RateLimiter
from src.bot.reply_formatter import send_group_reply
from src.bot.trigger_detector import evaluate_triggers
from src.llm_client import ChatClient
from src.personality import (
    detect_voice_request,
    extract_visible_reply,
    inject_mortis_instruction,
    strip_mortis_marker,
    detect_persona_switch,
    persona_allows_voice_switch,
)


@dataclass
class QueuedMessage:
    """An incoming group message waiting for LLM processing."""

    parsed: ParsedMessage
    trigger_reason: str
    timestamp: float


@dataclass
class BotState:
    """Mutable state visible across all coroutines."""

    self_id: str = ""
    current_voice: str = "mutsumi"  # 'mutsumi' | 'mortis'
    # group_id → group_name lazy cache
    group_name_cache: dict[str, str] = field(default_factory=dict)
    # message IDs the bot has sent (for reply-chain detection)
    sent_message_ids: set[str] = field(default_factory=set)
    # active WebSocket connection to NapCatQQ (for sending replies)
    ws: object | None = None
    # auto-chime: per-group counter buffer of non-triggered messages
    chime_buffer: dict[str, list[ParsedMessage]] = field(default_factory=dict)
    # per-group rolling log of ALL messages (triggered or not)
    group_logs: dict[str, deque[ParsedMessage]] = field(default_factory=dict)
    # per-group conversation history for the LLM
    group_history: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    # per-group count of messages since the last memory summary
    group_pending: dict[str, int] = field(default_factory=dict)
    # group_id → monotonic timestamp of the last auto-reply attempt
    auto_reply_last: dict[str, float] = field(default_factory=dict)
    # group_id → id() of the newest queued auto message (stale ones are skipped)
    auto_pending: dict[str, int] = field(default_factory=dict)
    # persona manager (set after construction by qq_bot)
    persona_manager: object | None = None
    # MemoryStore for per-group summaries (set after construction by qq_bot)
    memory_store: object | None = None


def _record_group_message(
    state: BotState, parsed: ParsedMessage, max_log: int
) -> None:
    """Append every incoming group message to the per-group rolling log."""
    log = state.group_logs.get(parsed.group_id)
    if log is None or log.maxlen != max_log:
        log = deque(log or (), maxlen=max_log)
        state.group_logs[parsed.group_id] = log
    log.append(parsed)
    state.group_pending[parsed.group_id] = (
        state.group_pending.get(parsed.group_id, 0) + 1
    )


def _group_history(state: BotState, group_id: str) -> list[dict[str, str]]:
    """Return (and lazily create) the conversation history for one group."""
    return state.group_history.setdefault(group_id, [])


def message_text(m: ParsedMessage) -> str:
    """Message text with a deterministic placeholder for attached images."""
    text = m.clean_text.strip()
    if m.image_urls:
        marker = f"（图片×{len(m.image_urls)}）"
        return f"{text} {marker}".strip()
    return text


def _recent_context(
    state: BotState, parsed: ParsedMessage, limit: int
) -> str:
    """Render the messages that preceded *parsed* in its group."""
    if limit <= 0:
        return ""
    log = state.group_logs.get(parsed.group_id)
    if not log:
        return ""
    entries = list(log)
    # The current message is normally the last entry — don't repeat it.
    if entries and entries[-1] is parsed:
        entries = entries[:-1]
    entries = entries[-limit:]
    if not entries:
        return ""
    lines = ["[最近的群聊] 在你被叫到之前，群里的发言："]
    lines.extend(f"- {m.display_name}: {message_text(m)}" for m in entries)
    return "\n".join(lines)


def _build_chime_context(entries: list[ParsedMessage]) -> str:
    """Build a chime prompt from the group's recent message log."""
    lines = ["[群聊消息流] 以下是群里最近的几条消息："]
    for m in entries:
        lines.append(f"- {m.display_name}: {message_text(m)}")
    lines.append(
        "\n[系统指令] 上面是群里最近的消息。你现在想插话吗？"
        "如果群聊内容跟你的角色相关，或者你能自然地接话，请用角色的语气简短回应。"
        "如果不想插话，直接回复一个字符：[PASS]。"
    )
    return "\n".join(lines)


def _build_auto_context(
    entries: list[ParsedMessage], *, continuous: bool = False
) -> str:
    """Build the free-chat prompt used when nobody addressed the bot."""
    lines = ["[群聊消息流] 群里最近的发言："]
    for m in entries:
        lines.append(f"- {m.display_name}: {message_text(m)}")
    if continuous:
        lines.append(
            "\n[系统指令] 这是连续群聊模式。你正在这个群里像普通群友一样聊天，"
            "没有人在特意叫你。请像真人一样回应最后一条消息：\n"
            "- 可以接话、附和、吐槽、表达自己的看法，也可以自然地问一句；\n"
            "- 回复 1-2 句，简短、口语化，不要 @ 任何人，不要复述上下文；\n"
            "- 不要每次都把话题拉到自己身上，也不要重复你刚说过的话；\n"
            "- 只有当消息完全无法接话（例如纯表情、无意义刷屏、与聊天无关的系统通知）时，"
            "才只回复：[PASS]。"
        )
    else:
        lines.append(
            "\n[系统指令] 这是自动对话模式，没有人在叫你。请结合上面的上下文判断：\n"
            "- 如果最后一条消息适合你自然接话（话题与你相关、在问大家、或你能接得自然），"
            "就以角色的语气简短回应 1-2 句，不要 @ 任何人；\n"
            "- 如果不适合接话，只回复一个字符：[PASS]。\n"
            "不要每句话都接，不要复述别人刚说过的话，也不要强行把话题拉到自己身上。"
        )
    return "\n".join(lines)


def _should_auto_reply(
    state: BotState, parsed: ParsedMessage, bot_settings
) -> bool:
    """Per-group mode/probability + cooldown gate for free-chat replies."""
    if not bot_settings.auto_reply_enabled:
        return False
    now = time.monotonic()
    last = state.auto_reply_last.get(parsed.group_id, 0.0)
    if now - last < bot_settings.auto_reply_cooldown_seconds:
        return False
    # Continuous mode considers every message that gets past the cooldown;
    # the LLM still has [PASS] for messages that truly need no reply.
    if (
        getattr(bot_settings, "auto_reply_mode", "chance") != "continuous"
        and random.random() >= bot_settings.auto_reply_probability
    ):
        return False
    state.auto_reply_last[parsed.group_id] = now
    return True


def _system_prompt_for_group(
    chat: ChatClient, state: BotState, group_id: str
) -> str:
    """Base persona prompt + memories that belong to this group."""
    base = chat.system_prompt
    store = state.memory_store
    if store is None:
        return base
    try:
        context = store.enabled_context(group_id=group_id)
    except TypeError:
        # Older MemoryStore without group filtering.
        context = store.enabled_context()
    if not context:
        return base
    return f"{context}\n\n{base}" if base else context


def format_llm_input(parsed: ParsedMessage) -> str:
    """Build the LLM user-message string with group + user context.

    Format: ``[群聊-{group_name}] {display_name}({user_id}): {text}``
    """
    return (
        f"[群聊-{parsed.group_name}] "
        f"{parsed.display_name}({parsed.user_id}): "
        f"{message_text(parsed)}"
    )


async def _process_queue(
    queue: asyncio.Queue[QueuedMessage],
    chat: ChatClient,
    state: BotState,
    bot_settings,  # BotSettings
) -> None:
    """Single worker: pops messages from the queue and processes them one
    at a time, ensuring sequential LLM calls.
    """
    while True:
        queued: QueuedMessage = await queue.get()
        try:
            await _process_one_message(queued, chat, state, bot_settings)
        except Exception:
            import traceback

            traceback.print_exc()
        finally:
            queue.task_done()


async def _process_one_message(
    queued: QueuedMessage,
    chat: ChatClient,
    state: BotState,
    bot_settings,
) -> None:
    parsed = queued.parsed
    group_id = parsed.group_id
    tag = f"[群{group_id}]" if group_id == parsed.group_name else f"[{parsed.group_name}]"

    print(
        f"{tag} {parsed.display_name}: {message_text(parsed)}"
        f"  [触发: {queued.trigger_reason}]"
    )

    # In continuous chats several auto messages can queue up while the LLM is
    # busy.  Only handle the newest one; older ones are already covered by the
    # context of the newer request.
    if queued.trigger_reason == "auto":
        newest = state.auto_pending.get(group_id)
        if newest is not None and newest != id(parsed):
            print(f"[自动回话] 群{parsed.group_name} 有更新的消息，跳过这条")
            return
        state.auto_pending.pop(group_id, None)

    # --- Persona switch detection (highest priority) ---
    pm = state.persona_manager
    if pm is not None:
        trigger_map = {
            pid: pdef.trigger_keywords
            for pid, pdef in pm.all_personas.items()
        }
        target = detect_persona_switch(parsed.clean_text, trigger_map, pm.active_id)
        if target:
            old_name = pm.active_name
            if pm.switch(target):
                print(f"[Bot] 人设切换: {old_name} → {pm.active_name}")
                # The active persona is global, so drop every group's chat
                # history — otherwise the new persona keeps imitating the
                # previous one's assistant turns.
                state.group_history.clear()
                # Reset voice to persona default
                persona = pm.active_persona
                if persona is not None:
                    if persona.force_voice:
                        state.current_voice = persona.force_voice
                    else:
                        state.current_voice = "mutsumi"
                # Send switch notice
                notice = persona.switch_notice if persona else ""
                if notice and state.ws is not None:
                    asyncio.ensure_future(
                        send_group_reply(state.ws, group_id, parsed.user_id, notice)
                    )
                return  # don't process further — switch is the action

    # --- Personality voice detection (gated by persona) ---
    persona = pm.active_persona if pm is not None else None
    allow_voice = (
        persona_allows_voice_switch(
            persona.supports_mortis_voice, persona.force_voice
        )
        if persona else True
    )
    if persona is not None and persona.force_voice:
        state.current_voice = persona.force_voice
    elif allow_voice:
        voice_request = detect_voice_request(parsed.clean_text)
        if voice_request == "mortis":
            state.current_voice = "mortis"
            print("[Bot] 检测到 Mortis 触发词 → 已切换到 Mortis 模式。")
        elif voice_request == "mutsumi":
            state.current_voice = "mutsumi"
            print("[Bot] 检测到睦触发词 → 已切换回睦模式。")

    # --- Download images attached to this message (if enabled) ---
    image_data_urls: list[str] = []
    if (
        queued.trigger_reason != "chime"
        and parsed.image_urls
        and bot_settings.image_enabled
    ):
        image_data_urls = await asyncio.to_thread(
            fetch_image_data_urls,
            parsed.image_urls,
            bot_settings.image_max_count,
        )

    # --- Build LLM input ---
    if queued.trigger_reason == "auto":
        recent_entries = list(state.group_logs.get(group_id, ()))
        if bot_settings.context_messages > 0:
            recent_entries = recent_entries[-bot_settings.context_messages:]
        llm_input = _build_auto_context(
            recent_entries,
            continuous=(
                getattr(bot_settings, "auto_reply_mode", "chance")
                == "continuous"
            ),
        )
    else:
        llm_input = format_llm_input(parsed)
        if queued.trigger_reason != "chime":
            recent = _recent_context(state, parsed, bot_settings.context_messages)
            if recent:
                llm_input = f"{recent}\n\n{llm_input}"

    if image_data_urls:
        llm_input += (
            f"\n[用户发送了 {len(image_data_urls)} 张图片，"
            "请结合图片内容自然回应]"
        )
    elif (
        parsed.image_urls
        and bot_settings.image_enabled
        and queued.trigger_reason != "chime"
    ):
        llm_input += "\n[用户发送了图片，但图片内容读取失败]"

    if state.current_voice == "mortis":
        llm_input = inject_mortis_instruction(llm_input)

    # --- Call LLM (offloaded to thread to avoid blocking the event loop) ---
    history = _group_history(state, group_id)
    system_prompt = _system_prompt_for_group(chat, state, group_id)
    print("[Bot] 正在生成回复...")
    try:
        reply_text = await asyncio.to_thread(
            chat.reply,
            llm_input,
            image_data_urls or None,
            history,
            system_prompt,
        )
    except Exception as exc:
        if image_data_urls:
            # A text-only model (or a rejected image) shouldn't kill the reply.
            print(f"[Bot] 带图请求失败，改用纯文本重试: {exc}")
            try:
                reply_text = await asyncio.to_thread(
                    chat.reply, llm_input, None, history, system_prompt
                )
            except Exception as retry_exc:
                print(f"[Bot] LLM 调用失败: {retry_exc}")
                return
        else:
            print(f"[Bot] LLM 调用失败: {exc}")
            return

    # --- Extract + clean reply ---
    # Apply persona-specific regex cleaning first, then standard extraction
    if pm is not None:
        reply_text = pm.clean_reply(reply_text)
    reply_mode = persona.reply_mode if persona is not None else "dialogue"
    visible = extract_visible_reply(
        reply_text, dialogue_only=(reply_mode != "narration")
    ) or ""

    # Auto modes: skip if the LLM returned [PASS]
    if queued.trigger_reason in ("chime", "auto"):
        if not visible or visible.strip().upper() == "[PASS]":
            label = "插话" if queued.trigger_reason == "chime" else "自动回话"
            print(f"[{label}] 群{group_id} LLM 选择不响应 [PASS]")
            return
        state.chime_buffer.pop(group_id, None)

    if not visible:
        visible = "（已收到回复，但未提取到可显示正文）"

    visible, llm_marker = strip_mortis_marker(visible)
    if llm_marker:
        state.current_voice = "mortis"

    if state.current_voice == "mortis":
        prefix = "[Mortis]"
    elif pm is not None and pm.active_persona is not None:
        prefix = f"[{pm.active_name}]"
    else:
        prefix = "[睦]"
    print(f"{prefix} {visible[:120]}")

    # --- Update this group's conversation history ---
    # Each group keeps its own history so contexts never bleed across groups.
    # Store a compact form — the full context block is rebuilt on every call
    # and would otherwise balloon the history during continuous chat.
    if bot_settings.memory_turns > 0:
        if queued.trigger_reason in ("auto", "chime"):
            log = state.group_logs.get(group_id)
            latest = log[-1] if log else parsed
            history_user = (
                f"[群聊] {latest.display_name}: {message_text(latest)}"
            )
        else:
            history_user = format_llm_input(parsed)
        history.append({"role": "user", "content": history_user})
        history.append({"role": "assistant", "content": visible})
        max_messages = bot_settings.memory_turns * 2
        if len(history) > max_messages:
            del history[: len(history) - max_messages]

    # --- Send reply to QQ (via WebSocket action) ---
    if state.ws is None:
        print("[Bot] 未连接 NapCat，无法发送回复")
        return

    # Auto modes don't @mention anyone (spontaneous interjection)
    target_user = (
        "" if queued.trigger_reason in ("chime", "auto") else parsed.user_id
    )
    success = await send_group_reply(
        state.ws,
        group_id,
        target_user,
        visible,
        max_segment_len=bot_settings.max_reply_length,
    )

    # --- Track sent message for reply-chain detection ---
    # NOTE: NapCatQQ returns the sent message_id in the response body.
    # If we can extract it, store it.  For now we track the timestamp
    # as a best-effort fallback and rely on reply-target matching in
    # onebot_parser (which uses the explicit reply CQ code id).
    if success:
        pass  # message_id tracking would go here if available


# ── Incoming message entry-point (called from ws_handler) ──────


async def handle_incoming_message(
    event: dict,
    state: BotState,
    bot_settings,
    rate_limiter: RateLimiter,
    message_queue: asyncio.Queue[QueuedMessage],
) -> None:
    """Called by the WebSocket handler for every group message event.

    Runs trigger detection and rate limiting, then enqueues the message
    for LLM processing.
    """
    parsed = parse_message(
        event,
        state.self_id,
        state.group_name_cache,
        state.sent_message_ids,
    )
    if parsed is None:
        return

    # --- Record EVERY group message (triggered or not) ---
    # This is what lets the bot follow the group conversation and summarize it
    # later, instead of only remembering messages it happened to answer.
    _record_group_message(state, parsed, bot_settings.group_log_size)

    # --- Gather persona trigger keywords ---
    persona_keywords: list[str] = []
    pm = state.persona_manager
    if pm is not None:
        for pdef in pm.all_personas.values():
            persona_keywords.extend(pdef.trigger_keywords)

    # --- Trigger check ---
    result = evaluate_triggers(
        parsed,
        state.sent_message_ids,
        trigger_mention=bot_settings.trigger_mention,
        trigger_keyword=bot_settings.trigger_keyword,
        trigger_reply=bot_settings.trigger_reply,
        extra_keywords=persona_keywords if persona_keywords else None,
    )

    # No direct trigger → free-chat mode may reply on its own.
    if not result.should_respond and _should_auto_reply(
        state, parsed, bot_settings
    ):
        try:
            message_queue.put_nowait(
                QueuedMessage(
                    parsed=parsed,
                    trigger_reason="auto",
                    timestamp=time.monotonic(),
                )
            )
            state.auto_pending[parsed.group_id] = id(parsed)
            print(
                f"[自动回话] 群{parsed.group_name} 考虑接话: "
                f"{message_text(parsed)[:60]}"
            )
        except asyncio.QueueFull:
            print("[Bot] 消息队列已满，丢弃自动回话")
        return

    # If no direct trigger, check auto-chime
    if not result.should_respond and bot_settings.auto_chime_enabled:
        # Add to per-group buffer
        gid = parsed.group_id
        buf = state.chime_buffer.setdefault(gid, [])
        buf.append(parsed)
        # Trim to threshold
        if len(buf) > bot_settings.auto_chime_threshold:
            buf[:] = buf[-bot_settings.auto_chime_threshold :]

        # Show buffer progress every few messages
        if len(buf) % 3 == 0:
            print(f"[插话] 群{parsed.group_name} 缓冲 {len(buf)}/{bot_settings.auto_chime_threshold}")

        # Check if should chime
        if len(buf) >= bot_settings.auto_chime_threshold:
            roll = random.random()
            if roll < bot_settings.auto_chime_probability:
                print(f"[插话] 群{parsed.group_name} 概率命中 ({roll:.2f}<{bot_settings.auto_chime_probability})，请求LLM...")
                # Build the chime prompt from the group's rolling message log
                # (the buffer above only counts messages since the last roll).
                recent = list(state.group_logs.get(gid, ()))
                if bot_settings.context_messages > 0:
                    recent = recent[-bot_settings.context_messages:]
                chime_text = _build_chime_context(recent)
                chime_parsed = ParsedMessage(
                    group_id=gid,
                    group_name=parsed.group_name,
                    user_id="0",
                    user_nickname="群聊",
                    user_card="",
                    raw_message=chime_text,
                    clean_text=chime_text,
                    is_at_bot=False,
                    reply_target_id="",
                    timestamp=int(time.time() * 1000),
                )
                # Enqueue directly
                try:
                    message_queue.put_nowait(
                        QueuedMessage(
                            parsed=chime_parsed,
                            trigger_reason="chime",
                            timestamp=time.monotonic(),
                        )
                    )
                    buf.clear()
                except asyncio.QueueFull:
                    pass
                return
            else:
                print(f"[插话] 群{parsed.group_name} 概率未命中 ({roll:.2f}>={bot_settings.auto_chime_probability})，清空缓冲")
                buf.clear()
                return
        return

    if not result.should_respond:
        return

    # A direct trigger resets the auto-chime counter for this group.
    state.chime_buffer.pop(parsed.group_id, None)

    # --- Rate limiting ---
    if not rate_limiter.allow_group(parsed.group_id):
        print(
            f"[Bot] 群{parsed.group_id} 频率限制，"
            f"跳过回复（触发: {result.reason}）"
        )
        return

    # --- Enqueue ---
    try:
        message_queue.put_nowait(
            QueuedMessage(
                parsed=parsed,
                trigger_reason=result.reason,
                timestamp=time.monotonic(),
            )
        )
    except asyncio.QueueFull:
        print(f"[Bot] 消息队列已满，丢弃消息（{result.reason}）")
