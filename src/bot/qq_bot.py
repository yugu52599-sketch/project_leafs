"""Project Leaf QQ Bot — async main application.

Wires together:
- Configuration (Settings + BotSettings)
- System prompt composition (role card / preset / world book / memory)
- Shared ChatClient
- WebSocket connection to NapCatQQ
- Message processing pipeline
- Graceful shutdown with memory persistence
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from src.config import load_settings, load_bot_settings
from src.llm_client import ChatClient
from src.memory_manager import MemoryStore, generate_summary
from src.nsfw_prompt import finalize_system_prompt
from src.bot.persona_manager import PersonaManager
from src.bot.message_handler import (
    BotState,
    QueuedMessage,
    _process_queue,
    message_text,
)
from src.bot.rate_limiter import RateLimiter
from src.bot.ws_handler import connect_ws


async def _summarize_group_memories(
    chat: ChatClient,
    state: BotState,
    bot_settings,
    memory_store: MemoryStore,
    *,
    min_messages: int | None = None,
) -> None:
    """Compress each group's recent message log into a memory summary.

    Runs periodically so memory survives hard kills, not just graceful exits.
    """
    threshold = (
        min_messages
        if min_messages is not None
        else bot_settings.memory_summary_min_messages
    )
    for group_id, pending in list(state.group_pending.items()):
        if pending < threshold:
            continue
        log = state.group_logs.get(group_id)
        if not log:
            continue
        # Summarize only messages that arrived since the last summary.
        entries = list(log)[-pending:]
        group_name = entries[-1].group_name if entries else group_id
        text = "\n".join(
            f"{m.display_name}: {message_text(m)}" for m in entries
        )
        summary = await asyncio.to_thread(generate_summary, chat, text)
        if not summary:
            continue
        memory_store.add(summary, group_id=group_id, group_name=group_name)
        state.group_pending[group_id] = 0
        print(f"[记忆] 群 {group_name} 摘要已保存: {summary[:60]}")


async def _memory_worker(
    chat: ChatClient,
    state: BotState,
    bot_settings,
    memory_store: MemoryStore,
) -> None:
    """Periodically summarize group chatter into persistent memory."""
    while True:
        await asyncio.sleep(bot_settings.memory_summary_interval_seconds)
        try:
            await _summarize_group_memories(
                chat, state, bot_settings, memory_store
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            import traceback

            traceback.print_exc()


async def run_bot() -> None:
    """Entry point.  Loads config, builds components, and starts the event loop."""

    # ── Load settings ─────────────────────────────────────────
    settings = load_settings()
    bot_settings = load_bot_settings()

    # ── Persona manager (character packs under characters/) ───
    persona_dir = Path(__file__).resolve().parents[2] / "characters"
    persona_manager = PersonaManager(persona_dir)

    # Determine initial persona: env var > manifest active > None
    initial_persona = bot_settings.bot_persona

    # Build initial system prompt (persona manager loads manifest here)
    persona_manager.load()

    # Compose initial system prompt — still respects legacy QQ_BOT_SYSTEM_PROMPT if set
    if bot_settings.bot_system_prompt:
        system_prompt = bot_settings.bot_system_prompt
        print("[Bot] 使用独立 Bot 人设（QQ_BOT_SYSTEM_PROMPT）")
    elif initial_persona and initial_persona in persona_manager.all_personas:
        persona_manager._active_id = initial_persona
        system_prompt = persona_manager._build_system_prompt()
        print(f"[Bot] 使用指定人设: {persona_manager.active_name}")
    elif persona_manager.active_id:
        system_prompt = persona_manager._build_system_prompt()
    elif bot_settings.bot_role_card_path:
        from src.config import _load_context_text as _lct
        bot_role_text = _lct(bot_settings.bot_role_card_path)
        world_book_text = _lct(settings.world_book_path) if settings.world_book_path else ""
        parts: list[str] = []
        if settings.system_prompt:
            parts.append(settings.system_prompt)
        if bot_role_text:
            parts.append("[primary-role-card]\n以下角色卡是最高优先级设定。" + bot_role_text)
        if world_book_text:
            parts.append("[world-book]\n以下内容补充世界观背景。" + world_book_text)
        system_prompt = "\n\n".join(parts).strip()
        print(f"[Bot] 使用独立 Bot 角色卡（无 persona）: {bot_settings.bot_role_card_path}")
    else:
        system_prompt = settings.system_prompt
        print("[Bot] 使用共享人设（与桌面端相同）")

    # The NSFW override is always the last block of the prompt so it wins over
    # any earlier role-card / preset boundary, whichever branch built the prompt.
    system_prompt = finalize_system_prompt(system_prompt)

    # ── Conversation memory ───────────────────────────────────
    work_dir = Path("runtime")
    work_dir.mkdir(parents=True, exist_ok=True)
    memory_store = MemoryStore(work_dir / "bot_memory.json")
    memory_store.load()
    mem_count = len(memory_store.enabled_entries())
    if mem_count:
        # Memories are injected per group at call time, not baked into the
        # base prompt, so one group's history never leaks into another.
        print(f"[记忆] 已加载 {mem_count} 条 Bot 对话记忆（按群注入）")

    # ── Shared LLM client ─────────────────────────────────────
    chat = ChatClient(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        model=settings.openai_model,
        system_prompt=system_prompt,
    )

    # ── Wire persona manager (now that chat + memory exist) ───
    persona_manager.wire(chat, memory_store, settings.system_prompt)
    # Re-apply the persona prompt to the client. Conversation memory is
    # injected per group at call time, not baked into the base prompt.
    if persona_manager.active_id and not bot_settings.bot_system_prompt:
        persona_manager.rebuild()

    # ── Bot state (per-group logs/history/memory live here) ───
    state = BotState()
    state.persona_manager = persona_manager
    state.memory_store = memory_store

    # ── Rate limiter ──────────────────────────────────────────
    rate_limiter = RateLimiter(
        per_group_cooldown=bot_settings.group_cooldown_seconds,
        global_rpm=bot_settings.global_requests_per_minute,
    )

    # ── Message queue + processor worker ──────────────────────
    message_queue: asyncio.Queue[QueuedMessage] = asyncio.Queue(maxsize=100)

    processor_task = asyncio.create_task(
        _process_queue(message_queue, chat, state, bot_settings)
    )

    # ── WebSocket connection ──────────────────────────────────
    ws_task = asyncio.create_task(
        connect_ws(bot_settings, state, rate_limiter, message_queue)
    )

    # ── Persona command watcher (launcher hot-switch) ─────────
    cmd_watch_task = asyncio.create_task(persona_manager.watch_commands())

    # ── Periodic group-memory summarizer ──────────────────────
    memory_task = asyncio.create_task(
        _memory_worker(chat, state, bot_settings, memory_store)
    )

    # ── Print startup banner ──────────────────────────────────
    print("=" * 50)
    print(f"  Project Leaf QQ Bot  —  {persona_manager.active_name}")
    print(f"  模型: {settings.openai_model}")
    print(f"  WebSocket: {bot_settings.ws_url}")
    print(f"  触发方式:", end="")
    flags = []
    if bot_settings.trigger_mention:
        flags.append("@提及")
    if bot_settings.trigger_keyword:
        flags.append("关键词")
    if bot_settings.trigger_reply:
        flags.append("回复链")
    print(" + ".join(flags))
    print(f"  群冷却: {bot_settings.group_cooldown_seconds}s")
    print(f"  全局速率: {bot_settings.global_requests_per_minute} req/min")
    print(f"  记忆轮数: {bot_settings.memory_turns}")
    print(
        f"  群聊上下文: 每群保留 {bot_settings.group_log_size} 条"
        f" / 回复带最近 {bot_settings.context_messages} 条"
    )
    print(
        f"  记忆摘要: 每 {bot_settings.memory_summary_interval_seconds}s"
        f" / 至少 {bot_settings.memory_summary_min_messages} 条新消息"
    )
    auto_mode = getattr(bot_settings, "auto_reply_mode", "chance")
    if not bot_settings.auto_reply_enabled:
        print("  自动回话: 关")
    elif auto_mode == "continuous":
        print(
            "  自动回话: 连续聊天"
            f"（群冷却 {bot_settings.auto_reply_cooldown_seconds:.0f}s）"
        )
    else:
        print(
            f"  自动回话: 概率接话（{bot_settings.auto_reply_probability:.0%}"
            f" / 冷却 {bot_settings.auto_reply_cooldown_seconds:.0f}s）"
        )
    print(
        f"  自动插话: {'开' if bot_settings.auto_chime_enabled else '关'}"
        f"（{bot_settings.auto_chime_threshold} 条 / "
        f"{bot_settings.auto_chime_probability:.0%}）"
    )
    print(
        f"  图片识别: {'开' if bot_settings.image_enabled else '关'}"
        f"（每条最多 {bot_settings.image_max_count} 张）"
    )
    if persona_manager.active_id:
        p = persona_manager.active_persona
        print(f"  当前人设: {p.display_name if p else '?'}")
        if p and p.role_card_path:
            print(f"  角色卡: {p.role_card_path}")
        if p and p.preset_json_path:
            print(f"  预设: {p.preset_json_path}")
    print("=" * 50)

    # ── Run until cancelled ───────────────────────────────────
    try:
        await asyncio.gather(ws_task, processor_task, cmd_watch_task, memory_task)
    except asyncio.CancelledError:
        pass
    finally:
        # ── Flush any un-summarized group logs on exit ────────
        try:
            await _summarize_group_memories(
                chat, state, bot_settings, memory_store, min_messages=4
            )
        except (Exception, asyncio.CancelledError):
            pass  # don't block exit on memory save failure

        # Clean up tasks
        for task in (ws_task, processor_task, cmd_watch_task, memory_task):
            if not task.done():
                task.cancel()
        print("[Bot] 已退出。")
