from pathlib import Path
from queue import Empty, Queue
import json
import subprocess
import sys
import threading
from threading import Thread
import time

import sounddevice as sd

from src.characters import active_packs, build_self_recognition, voice_keyword_map
from src.config import load_character_settings, load_settings
from src.llm_client import ChatClient
from src.memory_manager import MemoryStore, generate_summary
from src.personality import detect_voice_request, inject_mortis_instruction
from src.prompt_helpers import build_user_text
from src.screen_awareness import AwarenessLoop, ScreenAwareness
from src.screen_capture import capture_screen_data_url
from src.session_store import SessionStore
from src.tts_engine import create_speaker, create_mortis_speaker
from src.voice_pipeline import VoicePipeline


_SCREEN_REQUEST_KEYWORDS = [
    "屏幕", "截图", "看什么", "在干嘛", "在做什么", "正在看",
    "网页", "浏览器", "视频", "游戏", "窗口", "打开什么",
    "你看到", "你能看到", "画面", "桌面",
]


def _asks_screen(user_text: str) -> bool:
    lower = user_text.lower()
    return any(kw in lower for kw in _SCREEN_REQUEST_KEYWORDS)


def _start_desktop_ui(settings, state_path: Path, command_path: Path) -> subprocess.Popen | None:
    if not settings.enable_desktop_ui:
        return None
    cmd = [
        sys.executable,
        "-m",
        "src.desktop_ui",
        "--model",
        settings.l2d_model_path,
        "--state",
        str(state_path),
        "--commands",
        str(command_path),
        "--width",
        str(settings.l2d_window_width),
        "--height",
        str(settings.l2d_window_height),
        "--x",
        str(settings.l2d_window_x),
        "--y",
        str(settings.l2d_window_y),
    ]
    try:
        return subprocess.Popen(cmd, cwd=Path.cwd())
    except OSError as exc:
        print(f"[桌面UI错误] 启动失败：{exc}")
        return None


def _write_desktop_ui_state(state_path: Path, speaker: str, text: str, status: str = "idle") -> None:
    payload = {
        "speaker": speaker,
        "text": text,
        "status": status,
        "timestamp": int(time.time() * 1000),
    }
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _read_desktop_ui_command(command_path: Path, read_pos: int) -> tuple[dict | None, int]:
    """Read the next unprocessed command line from the command file.

    Uses offset-based forward-only reading — the UI process only appends,
    so this is race-safe without any locking.
    """
    try:
        with command_path.open("r", encoding="utf-8") as fp:
            fp.seek(read_pos)
            line = fp.readline()
            if not line:
                return None, read_pos
            new_pos = fp.tell()
    except OSError:
        return None, read_pos

    line = line.strip()
    if not line:
        return None, new_pos

    try:
        cmd = json.loads(line)
    except json.JSONDecodeError:
        return None, new_pos

    return cmd, new_pos


def _start_console_reader() -> Queue[str]:
    queue: Queue[str] = Queue()

    def worker() -> None:
        while True:
            try:
                cmd = input("> ").strip()
            except EOFError:
                return
            queue.put(cmd)

    Thread(target=worker, daemon=True).start()
    return queue


def _auto_topic_user_text(settings) -> str:
    custom = settings.auto_topic_prompt.strip()
    if custom:
        return custom
    return "请你主动开启一个自然的新话题，保持角色语气并简短表达。"


def _history_text(messages: list[dict[str, str]]) -> str:
    lines: list[str] = []
    for msg in messages[-20:]:
        role = msg.get("role", "")
        content = str(msg.get("content", ""))[:300]
        tag = "用户" if role == "user" else "角色"
        lines.append(f"[{tag}] {content}")
    return "\n".join(lines)


def main() -> None:
    raw_settings = load_settings()
    packs = active_packs(Path("characters"), raw_settings.active_characters)
    if packs and packs[0].desktop:
        settings = load_character_settings(raw_settings, packs[0])
    else:
        settings = raw_settings
    voice_keywords = voice_keyword_map(packs)
    self_recognition = build_self_recognition(packs)
    work_dir = Path("runtime")
    raw_reply_path = work_dir / "last_raw_reply.txt"
    ui_state_path = work_dir / "desktop_ui_state.json"
    ui_command_path = work_dir / "desktop_ui_commands.jsonl"
    ui_command_path.parent.mkdir(parents=True, exist_ok=True)
    # Clear stale commands from previous runs
    ui_command_path.write_text("", encoding="utf-8")

    # ── conversation memory ──
    memory_store = MemoryStore(work_dir / "memory.json")
    memory_store.load()
    memory_context = memory_store.enabled_context()

    system_prompt_with_memory = settings.system_prompt
    if memory_context:
        system_prompt_with_memory = settings.system_prompt + "\n\n" + memory_context
        print(f"[记忆] 已加载 {len(memory_store.enabled_entries())} 条对话记忆")

    chat = ChatClient(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        model=settings.openai_model,
        system_prompt=system_prompt_with_memory,
        reasoning_effort=settings.llm_reasoning_effort,
    )

    # ── crash recovery: summarize a leftover session, if any ──
    session_store = SessionStore(work_dir / "session_history.json")
    leftovers = session_store.load()
    if len(leftovers) >= 4:
        summary = generate_summary(chat, _history_text(leftovers))
        if summary:
            memory_store.add(summary)
            print(f"[记忆] 已补存上次会话摘要: {summary}")
        session_store.clear()

    speaker = create_speaker(settings) if settings.tts_enabled else None
    mortis_speaker = create_mortis_speaker(settings) if settings.tts_enabled else None
    voice_state = {"current": "mutsumi"}  # 'mutsumi' or 'mortis'
    history: list[dict[str, str]] = []
    ui_process = _start_desktop_ui(settings, ui_state_path, ui_command_path)
    console_queue = _start_console_reader()  # always available for text input
    awareness = ScreenAwareness(max_history=settings.screen_awareness_max_history)
    awareness_loop = None
    if settings.screen_awareness_enabled:
        awareness_loop = AwarenessLoop(awareness, chat, settings)
        awareness_loop.start()
        print("[屏幕感知] 已开启（后台智能心跳）")
    auto_topic_enabled = settings.auto_topic_enabled
    next_auto_topic_at = (
        time.monotonic() + settings.auto_topic_interval_seconds if auto_topic_enabled else None
    )

    # Command-file cursor state (offset-based forward reading, race-safe)
    _cmd_read_pos = 0
    _cmd_count = 0

    def _cleanup_command_file() -> None:
        """Truncate the command file to only unread content, then reset cursor."""
        nonlocal _cmd_read_pos, _cmd_count
        try:
            remaining = ui_command_path.read_text(encoding="utf-8")[_cmd_read_pos:]
            ui_command_path.write_text(remaining, encoding="utf-8")
        except OSError:
            pass
        _cmd_read_pos = 0
        _cmd_count = 0

    def _next_ui_command() -> dict | None:
        nonlocal _cmd_read_pos, _cmd_count
        cmd, _cmd_read_pos = _read_desktop_ui_command(ui_command_path, _cmd_read_pos)
        if cmd is not None:
            _cmd_count += 1
            if _cmd_count >= 80:
                _cleanup_command_file()
        return cmd

    def _console_input(timeout: float = 0.15) -> str | None:
        try:
            return console_queue.get(timeout=timeout)
        except Empty:
            return None

    def _parse_console(raw: str) -> tuple[str, str]:
        """Return (kind, payload): kind in text/quit/none."""
        low = raw.strip().lower()
        if low == "q":
            return "quit", ""
        if low.startswith("t ") or low.startswith("text "):
            payload = raw.split(" ", 1)[1].strip()
            if payload:
                return "text", payload
            print("[输入] 请输入要发送的文字。")
            return "none", ""
        if raw.strip():
            print("[输入] 请输入 t 文字 发送，或 q 退出。")
        return "none", ""

    print("语音助手已启动（文字输入模式）。")
    if settings.role_card_path:
        print(f"已加载角色卡: {settings.role_card_path}")
    if settings.preset_json_path:
        print(f"已加载 JSON 预设: {settings.preset_json_path}")
    if settings.world_book_path:
        print(f"已加载世界书: {settings.world_book_path}")
    print(f"语音播报开关: {'开启' if settings.tts_enabled else '关闭'}")
    if settings.tts_enabled:
        print(f"语音播报引擎: {settings.tts_provider}")
        if settings.tts_provider == "gpt_sovits":
            print(f"GPT-SoVITS 接口: {settings.gpt_sovits_url}")
    print("控制台输入 t 文字 发送；桌面 UI 输入栏 / 右键菜单也可；输入 q 退出。")
    if auto_topic_enabled:
        print(f"自动开启话题已开启：每 {settings.auto_topic_interval_seconds} 秒尝试主动发起一次。")
    if ui_process:
        print(f"桌面 Live2D UI 已启动: {settings.l2d_model_path}")

    pending_text = ""
    quit_requested = False
    try:
        while not quit_requested:
            user_text = pending_text
            pending_text = ""
            auto_topic_turn = False

            # ── wait for the next input ────────────────────────
            while not user_text and not quit_requested:
                if (
                    auto_topic_enabled
                    and next_auto_topic_at is not None
                    and time.monotonic() >= next_auto_topic_at
                ):
                    user_text = _auto_topic_user_text(settings)
                    auto_topic_turn = True
                    break
                cmd = _next_ui_command()
                if cmd is not None:
                    ui_type = str(cmd.get("type", "")).lower()
                    if ui_type == "text":
                        txt = str(cmd.get("text", "")).strip()
                        if txt:
                            user_text = txt
                            break
                    elif ui_type == "quit":
                        quit_requested = True
                        break
                    continue
                raw = _console_input()
                if raw is None:
                    continue
                kind, payload = _parse_console(raw)
                if kind == "quit":
                    quit_requested = True
                elif kind == "text":
                    user_text = payload
            if quit_requested:
                break

            if auto_topic_turn:
                print("[系统] 达到定时间隔，开始主动发起话题。")
            else:
                print(f"[你] {user_text}")
            if ui_process and not auto_topic_turn:
                _write_desktop_ui_state(ui_state_path, "user", user_text, "thinking")

            # ── ambient screen awareness ───────────────────────
            image_data_url = None
            asks_screen = _asks_screen(user_text)
            now = time.time()
            if awareness_loop is not None:
                cur = awareness.current
                stale = cur is None or (now - cur.ts) > settings.screen_awareness_stale_seconds
                if auto_topic_turn and cur is not None:
                    stale = stale or (now - cur.ts) > settings.screen_awareness_interval_seconds
                if stale:
                    awareness_loop.refresh_now()
                if asks_screen:
                    try:
                        image_data_url = capture_screen_data_url()
                    except Exception as exc:
                        print(f"[屏幕感知] 截图失败：{exc}")
                cur = awareness.current
                if cur is not None:
                    print(f"[屏幕感知] {cur.activity}（{cur.app}）")
            if auto_topic_turn and awareness.current is not None:
                user_text = user_text + "\n[系统提示：结合你刚才看到的用户状态，自然地主动开启话题或关心一句。]"
            awareness_text = awareness.inject_text(time.time()) if settings.screen_awareness_enabled else ""

            # ── voice state (keyword switch) ───────────────────
            voice_request = detect_voice_request(user_text, voice_keywords)
            if voice_request == "mortis":
                voice_state["current"] = "mortis"
                print("[系统] 检测到 Mortis 触发词 → 已切换到 Mortis 语音。")
            elif voice_request == "mutsumi":
                voice_state["current"] = "mutsumi"
                print("[系统] 检测到睦触发词 → 已切换回睦语音。")
            llm_input = build_user_text(
                user_text,
                awareness_text,
                screen_attached=bool(image_data_url),
                self_and_peers=self_recognition if image_data_url else "",
            )
            if voice_state["current"] == "mortis":
                llm_input = inject_mortis_instruction(llm_input)

            use_mortis = voice_state["current"] == "mortis" and mortis_speaker is not None
            active_speaker = mortis_speaker if use_mortis else speaker
            voice_mode = "mortis" if use_mortis else "mutsumi"

            # ── run the turn in a worker thread (interruptible) ──
            stop_event = threading.Event()
            result_box: dict[str, str] = {}
            if ui_process:
                _write_desktop_ui_state(ui_state_path, "assistant", "", "thinking")

            def _on_text_piece(piece: str) -> None:
                if ui_process and "spoke" not in result_box:
                    result_box["spoke"] = "1"
                    _write_desktop_ui_state(ui_state_path, "assistant", piece, "speaking")

            def _on_mortis_switch() -> None:
                if voice_state["current"] != "mortis":
                    voice_state["current"] = "mortis"
                    print("[系统] 检测到 Mortis 标记 → 已切换到 Mortis 语音。")

            def _run_turn() -> None:
                pipeline = VoicePipeline(
                    active_speaker,
                    voice_mode=voice_mode,
                    emotion_enabled=settings.emotion_voice_enabled,
                    on_text=_on_text_piece,
                )
                try:
                    stream = chat.reply_stream(llm_input, image_data_url=image_data_url, history=history)
                    result_box["text"] = pipeline.run(stream, stop_event, on_mortis_switch=_on_mortis_switch)
                except Exception as exc:  # noqa: BLE001
                    result_box["error"] = str(exc)

            print("[对话] 正在生成回复...")
            turn_thread = Thread(target=_run_turn, daemon=True)
            turn_thread.start()

            interrupted = False
            while turn_thread.is_alive():
                cmd = _next_ui_command()
                if cmd is not None:
                    ui_type = str(cmd.get("type", "")).lower()
                    if ui_type == "interrupt":
                        stop_event.set()
                        sd.stop()
                        interrupted = True
                    elif ui_type == "text":
                        txt = str(cmd.get("text", "")).strip()
                        if txt:
                            stop_event.set()
                            sd.stop()
                            pending_text = txt
                    elif ui_type == "quit":
                        stop_event.set()
                        sd.stop()
                        quit_requested = True
                raw = _console_input(timeout=0.1)
                if raw is not None:
                    kind, payload = _parse_console(raw)
                    if kind == "quit":
                        stop_event.set()
                        sd.stop()
                        quit_requested = True
                    elif kind == "text":
                        stop_event.set()
                        sd.stop()
                        pending_text = payload
            turn_thread.join(timeout=2.0)
            if quit_requested:
                break
            if result_box.get("error"):
                print(f"[对话错误] {result_box['error']}")
                if ui_process:
                    _write_desktop_ui_state(ui_state_path, "", "", "idle")
                continue

            visible_reply_text = result_box.get("text") or ""
            prefix = "[AI/打断]" if interrupted or stop_event.is_set() else ("[AI/Mortis]" if voice_state["current"] == "mortis" else "[AI]")
            print(f"{prefix} {visible_reply_text}")
            raw_reply_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                raw_reply_path.write_text(visible_reply_text, encoding="utf-8")
            except OSError:
                pass
            if visible_reply_text:
                if settings.memory_turns > 0:
                    history.append({"role": "user", "content": user_text})
                    history.append({"role": "assistant", "content": visible_reply_text})
                    max_messages = settings.memory_turns * 2
                    if len(history) > max_messages:
                        del history[: len(history) - max_messages]
                try:
                    session_store.append_turn(user_text, visible_reply_text)
                except OSError:
                    pass
            if ui_process:
                _write_desktop_ui_state(ui_state_path, "assistant", visible_reply_text, "idle")
            if auto_topic_enabled and next_auto_topic_at is not None:
                next_auto_topic_at = time.monotonic() + settings.auto_topic_interval_seconds
    finally:
        # ── save conversation memory on exit ──
        if history and len(history) >= 4:
            try:
                summary = generate_summary(chat, _history_text(history))
                if summary:
                    memory_store.add(summary)
                    print(f"[记忆] 已保存对话摘要: {summary}")
                session_store.clear()
            except Exception:
                pass  # don't block exit on memory save failure

        if awareness_loop is not None:
            awareness_loop.stop()

        if ui_process and ui_process.poll() is None:
            ui_process.terminate()


if __name__ == "__main__":
    main()
