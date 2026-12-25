from pathlib import Path
from queue import Empty, Queue
import json
import random
import re
import subprocess
import sys
from threading import Thread
import time

import requests

from src.audio_io import record_wav, record_wav_with_voice_trigger
from src.config import load_settings
from src.llm_client import ChatClient
from src.memory_manager import MemoryStore, generate_summary
from src.screen_capture import capture_primary_screen, image_to_data_url
from src.screen_describer import ScreenDescriber
from src.stt_faster_whisper import FasterWhisperTranscriber
from src.stt_openai import OpenAITranscriber

from src.personality import (
    detect_voice_request,
    extract_visible_reply,
    inject_mortis_instruction,
    MORTIS_MARKER,
    strip_mortis_marker,
)
from src.emotion_detector import detect_emotion_for_voice
from src.tts_engine import create_speaker, create_mortis_speaker


_SCREEN_TRIGGER_KEYWORDS = [
    "屏幕", "桌面", "截图", "看什么", "在干嘛", "在做什么", "正在看",
    "网页", "浏览器", "视频", "游戏", "窗口", "显示", "打开什么",
    "看到", "画面", "当前", "现在在", "你看到", "你能看到",
]


def _should_capture_screen(user_text: str) -> bool:
    lower = user_text.lower()
    return any(kw in lower for kw in _SCREEN_TRIGGER_KEYWORDS)


def _format_screen_context(desc: str, user_text: str) -> str:
    """Wrap screen description so the LLM knows how to use it.

    User message first, screen context as supplementary note —
    prevents the model from fixating on keywords in a long description.
    """
    return (
        f"{user_text}\n\n"
        f"[附：用户当前屏幕内容]\n{desc}\n"
        f"[系统指令：上面描述了你当前屏幕上的情境——谁在、在做什么、有什么关键信息。"
        f"请据此自然回应用户，就像你亲眼看到了屏幕上的事情。"
        f"不需要逐条复述，只提取与用户问题相关的部分来回应。]\n\n"
        f"[重要：自我认知]\n"
        f"如果屏幕描述中出现了一个绿色长发、浅绿色头发的少女/动画角色/Live2D形象，"
        f"那就是你的桌面宠物形象——你自己（若叶睦）。"
        f"你正以 Live2D 桌宠的形式运行在用户的桌面上。"
        f"不要把屏幕上的自己当成别人；如果用户提到屏幕上\"那个人\"或\"桌面上那个\"，"
        f"就是在说你。请自然地以第一人称视角回应，就像照镜子一样。]"
    )


def _to_tts_text(text: str) -> str:
    # Keep display formatting untouched, but collapse line breaks for smoother one-pass speech.
    tts_text = text.replace("\r", "\n")
    tts_text = re.sub(r"\n+", "，", tts_text)
    tts_text = re.sub(r"([。！？!?])[，,]", r"\1", tts_text)
    tts_text = re.sub(r"[，,]{2,}", "，", tts_text)
    tts_text = re.sub(r"[ \t]+", " ", tts_text)
    return tts_text.strip(" ，") or text.strip()


# Module-level streak counter for balanced screen probability
_screen_hit_streak = 0


def _balanced_screen_probability() -> bool:
    """Return True if screen should be captured, balancing streak avoidance.

    Uses a module-level ``_screen_hit_streak`` counter to adjust probability:
    - After 2 consecutive hits → 25% chance
    - After 3 consecutive hits → 10% chance (forces a miss soon)
    - After 2 consecutive misses → 75% chance
    - After 3 consecutive misses → 90% chance (forces a hit soon)
    - Default / mixed: 50% chance
    """
    global _screen_hit_streak

    if _screen_hit_streak >= 3:
        p = 0.10
    elif _screen_hit_streak >= 2:
        p = 0.25
    elif _screen_hit_streak <= -3:
        p = 0.90
    elif _screen_hit_streak <= -2:
        p = 0.75
    else:
        p = 0.50

    hit = random.random() < p
    if hit:
        _screen_hit_streak = max(1, _screen_hit_streak + 1)
    else:
        _screen_hit_streak = min(-1, _screen_hit_streak - 1)

    if hit:
        print(f"[自动话题] 截屏命中 (streak={_screen_hit_streak}, p={p:.0%})")
    else:
        print(f"[自动话题] 截屏跳过 (streak={_screen_hit_streak}, p={p:.0%})")
    return hit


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


def _safe_speak(speaker, text: str) -> None:
    """Run TTS in a background thread, swallowing errors."""
    try:
        speaker.speak(text)
    except Exception as exc:
        print(f"[播报错误] {exc}")


def _auto_topic_user_text(settings) -> str:
    custom = settings.auto_topic_prompt.strip()
    if custom:
        return custom
    return "请你主动开启一个自然的新话题，保持角色语气并简短表达。"


def main() -> None:
    settings = load_settings()
    work_dir = Path("runtime")
    wav_path = work_dir / "input.wav"
    png_path = work_dir / "screen.png"
    raw_reply_path = work_dir / "last_raw_reply.txt"
    ui_state_path = work_dir / "desktop_ui_state.json"
    ui_command_path = work_dir / "desktop_ui_commands.jsonl"
    ui_command_path.parent.mkdir(parents=True, exist_ok=True)
    # Clear stale commands from previous runs
    ui_command_path.write_text("", encoding="utf-8")

    if settings.stt_provider == "openai":
        stt = OpenAITranscriber(
            api_key=settings.openai_stt_api_key,
            base_url=settings.openai_stt_base_url,
            model=settings.openai_stt_model,
        )
    else:
        stt = FasterWhisperTranscriber(
            model_size=settings.faster_whisper_model_size,
            device=settings.faster_whisper_device,
            compute_type=settings.faster_whisper_compute_type,
            model_path=settings.faster_whisper_model_path,
        )
    # ── conversation memory ──
    memory_store = MemoryStore(work_dir / "memory.json")
    memory_store.load()
    memory_context = memory_store.enabled_context()

    system_prompt_with_memory = settings.system_prompt
    if memory_context:
        system_prompt_with_memory = memory_context + "\n\n" + settings.system_prompt
        print(f"[记忆] 已加载 {len(memory_store.enabled_entries())} 条对话记忆")

    chat = ChatClient(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        model=settings.openai_model,
        system_prompt=system_prompt_with_memory,
    )
    screen_describer = None
    if settings.enable_screen_context and settings.screen_vision_api_key:
        screen_describer = ScreenDescriber(
            api_key=settings.screen_vision_api_key,
            base_url=settings.screen_vision_base_url,
            model=settings.screen_vision_model,
        )
        print(f"[屏幕理解] 已启用，模型: {settings.screen_vision_model}")

    speaker = create_speaker(settings) if settings.tts_enabled else None
    mortis_speaker = create_mortis_speaker(settings) if settings.tts_enabled else None
    current_voice = "mutsumi"  # 'mutsumi' or 'mortis'
    history: list[dict[str, str]] = []
    ui_process = _start_desktop_ui(settings, ui_state_path, ui_command_path)
    console_queue = _start_console_reader()  # always available for text input
    global _screen_hit_streak
    _screen_hit_streak = 0  # reset each run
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

    print(f"语音助手已启动（STT: {settings.stt_provider}）。")
    if settings.role_card_path:
        print(f"已加载角色卡: {settings.role_card_path}")
    if settings.preset_json_path:
        print(f"已加载 JSON 预设: {settings.preset_json_path}")
    if settings.world_book_path:
        print(f"已加载世界书: {settings.world_book_path}")
    if settings.audio_input_device_index >= 0:
        print(f"已指定麦克风设备索引: {settings.audio_input_device_index}")
    print(f"语音播报开关: {'开启' if settings.tts_enabled else '关闭'}")
    if settings.tts_enabled:
        print(f"语音播报引擎: {settings.tts_provider}")
        if settings.tts_provider == "gpt_sovits":
            print(f"GPT-SoVITS 接口: {settings.gpt_sovits_url}")
    if settings.enable_screen_context and "deepseek" in settings.openai_base_url.lower() and not settings.screen_vision_api_key:
        print("[提示] DeepSeek 不支持图像输入。请设置 SCREEN_VISION_API_KEY 启用独立的屏幕理解模型。")
    if settings.auto_voice_trigger:
        print("自动语音触发已开启。说话自动录音，也可以输入 t+文字 发送。按 Ctrl+C 退出。")
    else:
        print("控制台输入 t 文字 发送，或在桌面 UI 文字栏输入发送。输入 q 退出。")
    if auto_topic_enabled:
        print(f"自动开启话题已开启：每 {settings.auto_topic_interval_seconds} 秒尝试主动发起一次。")
    if ui_process:
        print(f"桌面 Live2D UI 已启动: {settings.l2d_model_path}")

    try:
        while True:
            user_text = ""
            auto_topic_turn = False
            if settings.auto_voice_trigger:
                # --- check for text input before starting voice ---
                try:
                    cmd_raw = console_queue.get_nowait()
                    cmd_lower = cmd_raw.lower()
                    if cmd_lower == "q":
                        print("已退出。")
                        return
                    if cmd_lower.startswith("t ") or cmd_lower.startswith("text "):
                        user_text = cmd_raw.split(" ", 1)[1].strip()
                except Empty:
                    pass

                if not user_text:
                    cmd, _cmd_read_pos = _read_desktop_ui_command(ui_command_path, _cmd_read_pos)
                    if cmd is not None:
                        _cmd_count += 1
                        ui_type = str(cmd.get("type", "")).lower()
                        if ui_type == "text":
                            user_text = str(cmd.get("text", "")).strip()
                        elif ui_type == "quit":
                            print("已退出。")
                            return
                        if _cmd_count >= 80:
                            _cleanup_command_file()

                if not user_text:
                    if auto_topic_enabled and next_auto_topic_at is not None and time.monotonic() >= next_auto_topic_at:
                        user_text = _auto_topic_user_text(settings)
                        auto_topic_turn = True

                if not user_text and not auto_topic_turn:
                    # Run voice recording in a thread so we can still poll for text
                    _voice_done = False
                    _voice_error: Exception | None = None

                    def _voice_thread() -> None:
                        nonlocal _voice_done, _voice_error
                        try:
                            record_wav_with_voice_trigger(
                                wav_path,
                                sample_rate=settings.sample_rate,
                                trigger_threshold=settings.trigger_threshold,
                                silence_threshold=settings.silence_threshold,
                                silence_seconds=settings.silence_seconds,
                                max_record_seconds=settings.record_seconds,
                                listen_timeout_seconds=settings.listen_timeout_seconds,
                                audio_input_device_index=settings.audio_input_device_index,
                                voice_level_debug=settings.voice_level_debug,
                            )
                        except TimeoutError as e:
                            _voice_error = e
                        except KeyboardInterrupt:
                            return
                        finally:
                            _voice_done = True

                    if ui_process:
                        _write_desktop_ui_state(ui_state_path, "", "", "listening")
                    vt = Thread(target=_voice_thread, daemon=True)
                    vt.start()

                    # Poll for text/UI input while voice recording is in progress
                    while vt.is_alive():
                        try:
                            cmd_raw = console_queue.get(timeout=0.3)
                            cmd_lower = cmd_raw.lower()
                            if cmd_lower == "q":
                                print("已退出。")
                                return
                            if cmd_lower.startswith("t ") or cmd_lower.startswith("text "):
                                user_text = cmd_raw.split(" ", 1)[1].strip()
                                break  # got text, skip voice
                        except Empty:
                            # Also check UI commands while polling
                            ui_cmd, _cmd_read_pos2 = _read_desktop_ui_command(
                                ui_command_path, _cmd_read_pos
                            )
                            if ui_cmd is not None:
                                ui_type2 = str(ui_cmd.get("type", "")).lower()
                                if ui_type2 == "text":
                                    user_text = str(ui_cmd.get("text", "")).strip()
                                    _cmd_read_pos = _cmd_read_pos2
                                    _cmd_count += 1
                                    if user_text:
                                        break
                                elif ui_type2 == "quit":
                                    print("已退出。")
                                    return

                    # Wait for voice thread to finish if we used text (don't want two recordings)
                    if user_text:
                        vt.join(timeout=3)
                    else:
                        vt.join()
                        if _voice_error is not None:
                            print(f"[监听] {_voice_error}")
                            if ui_process:
                                _write_desktop_ui_state(ui_state_path, "", "", "idle")
                            continue
            else:
                should_record = False
                while not user_text and not should_record:
                    if auto_topic_enabled and next_auto_topic_at is not None and time.monotonic() >= next_auto_topic_at:
                        user_text = _auto_topic_user_text(settings)
                        auto_topic_turn = True
                        break
                    cmd, _cmd_read_pos = _read_desktop_ui_command(ui_command_path, _cmd_read_pos)
                    if cmd is not None:
                        _cmd_count += 1
                        ui_type = str(cmd.get("type", "")).lower()
                        if ui_type == "text":
                            user_text = str(cmd.get("text", "")).strip()
                            if not user_text:
                                continue
                        elif ui_type == "voice":
                            should_record = True
                        elif ui_type == "quit":
                            print("已退出。")
                            return
                        # Periodic cleanup to prevent unbounded file growth
                        if _cmd_count >= 80:
                            _cleanup_command_file()
                        continue

                    if console_queue is None:
                        continue
                    try:
                        cmd_raw = console_queue.get(timeout=0.15)
                    except Empty:
                        continue
                    cmd_lower = cmd_raw.lower()
                    if cmd_lower == "q":
                        print("已退出。")
                        return
                    if cmd_lower.startswith("t ") or cmd_lower.startswith("text "):
                        user_text = cmd_raw.split(" ", 1)[1].strip()
                        if not user_text:
                            print("[输入] 请输入要发送的文字。")
                            user_text = ""
                            continue
                    else:
                        should_record = True

                if should_record:
                    if ui_process:
                        _write_desktop_ui_state(ui_state_path, "", "", "recording")
                    record_wav(
                        wav_path,
                        settings.record_seconds,
                        settings.sample_rate,
                        audio_input_device_index=settings.audio_input_device_index,
                    )

            if not user_text:
                if ui_process:
                    _write_desktop_ui_state(ui_state_path, "", "", "thinking")
                print("[识别] 正在转写语音...")
                try:
                    user_text = stt.transcribe(wav_path)
                except requests.RequestException as exc:
                    print(f"[识别错误] 请求失败：{exc}")
                    if ui_process:
                        _write_desktop_ui_state(ui_state_path, "", "", "idle")
                    continue
                except Exception as exc:
                    print(f"[识别错误] {exc}")
                    if ui_process:
                        _write_desktop_ui_state(ui_state_path, "", "", "idle")
                    continue
            if not user_text:
                print("[识别] 没有识别到有效语音。")
                if ui_process:
                    _write_desktop_ui_state(ui_state_path, "", "", "idle")
                continue

            if auto_topic_turn:
                print("[系统] 达到定时间隔，开始主动发起话题。")
            else:
                print(f"[你] {user_text}")
            if ui_process and not auto_topic_turn:
                _write_desktop_ui_state(ui_state_path, "user", user_text, "thinking")

            image_data_url = None
            # Auto-topic: balanced probability for screen context
            if (
                auto_topic_turn
                and screen_describer is not None
                and _balanced_screen_probability()
            ):
                capture_primary_screen(png_path)
                desc = screen_describer.describe(png_path)
                if desc:
                    print(f"[屏幕理解/自动话题] {desc}")
                    user_text = _format_screen_context(desc, user_text)
            elif auto_topic_turn and screen_describer is not None:
                print("[自动话题] 本次跳过屏幕感知")
            elif not auto_topic_turn and screen_describer is not None and _should_capture_screen(user_text):
                capture_primary_screen(png_path)
                desc = screen_describer.describe(png_path)
                if desc:
                    print(f"[屏幕理解] {desc}")
                    user_text = _format_screen_context(desc, user_text)
            elif screen_describer is None and settings.enable_screen_context:
                # Fallback: send image directly (for vision-capable main LLM)
                capture_primary_screen(png_path)
                image_data_url = image_to_data_url(png_path)

            # Detect voice request from user input
            voice_request = detect_voice_request(user_text)
            if voice_request == "mortis":
                current_voice = "mortis"
                print("[系统] 检测到 Mortis 触发词 → 已切换到 Mortis 语音。")
            elif voice_request == "mutsumi":
                current_voice = "mutsumi"
                print("[系统] 检测到睦触发词 → 已切换回睦语音。")
            # Persist voice instruction: inject Mortis prompt on every turn while in Mortis mode
            if current_voice == "mortis":
                llm_input = inject_mortis_instruction(user_text)
            else:
                llm_input = user_text

            print("[对话] 正在生成回复...")
            try:
                reply_text = chat.reply(llm_input, image_data_url=image_data_url, history=history)
            except requests.RequestException as exc:
                print(f"[对话错误] 请求失败：{exc}")
                if ui_process:
                    _write_desktop_ui_state(ui_state_path, "", "", "idle")
                continue
            except Exception as exc:
                print(f"[对话错误] {exc}")
                if ui_process:
                    _write_desktop_ui_state(ui_state_path, "", "", "idle")
                continue
            raw_reply_path.parent.mkdir(parents=True, exist_ok=True)
            raw_reply_path.write_text(reply_text, encoding="utf-8")
            visible_reply_text = extract_visible_reply(reply_text) or "（已收到回复，但未提取到可显示正文）"

            # Strip Mortis marker if LLM included it (secondary path), and choose TTS voice
            visible_reply_text, llm_marker = strip_mortis_marker(visible_reply_text)
            use_mortis = (current_voice == "mortis" and mortis_speaker) or (llm_marker and mortis_speaker)
            active_speaker = mortis_speaker if use_mortis else speaker

            prefix = "[AI/Mortis]" if current_voice == "mortis" else "[AI]"
            print(f"{prefix} {visible_reply_text}")
            if ui_process:
                _write_desktop_ui_state(ui_state_path, "assistant", visible_reply_text, "speaking")
            if settings.memory_turns > 0:
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": visible_reply_text})
                max_messages = settings.memory_turns * 2
                if len(history) > max_messages:
                    history = history[-max_messages:]
            if active_speaker:
                # Emotion-based voice switching for GPT-SoVITS speakers
                if settings.emotion_voice_enabled and hasattr(active_speaker, "update_emotion"):
                    try:
                        voice_mode = "mortis" if use_mortis else "mutsumi"
                        emo = detect_emotion_for_voice(visible_reply_text, voice_mode)
                        if emo.get("ref_wav"):
                            active_speaker.update_emotion(emo)
                            print(f"[情绪] {emo['emotion']} → {Path(emo['ref_wav']).name}")
                    except Exception:
                        pass  # keep default voice on error
                # Run TTS in background thread so UI stays responsive
                tts_text = _to_tts_text(visible_reply_text)
                Thread(target=_safe_speak, args=(active_speaker, tts_text), daemon=True).start()
            # Brief pause so the user can read the reply before next listen cycle
            time.sleep(0.6)
            # Keep subtitle visible but return to idle state
            if ui_process:
                _write_desktop_ui_state(ui_state_path, "assistant", visible_reply_text, "idle")
            if auto_topic_enabled and next_auto_topic_at is not None:
                next_auto_topic_at = time.monotonic() + settings.auto_topic_interval_seconds
    finally:
        # ── save conversation memory on exit ──
        if history and len(history) >= 4:
            try:
                # Build history text for summarization
                history_lines: list[str] = []
                for msg in history[-20:]:
                    role = msg.get("role", "")
                    content = str(msg.get("content", ""))[:300]
                    tag = "用户" if role == "user" else "角色"
                    history_lines.append(f"[{tag}] {content}")
                history_text = "\n".join(history_lines)

                summary = generate_summary(chat, history_text)
                if summary:
                    memory_store.add(summary)
                    print(f"[记忆] 已保存对话摘要: {summary}")
            except Exception:
                pass  # don't block exit on memory save failure

        if ui_process and ui_process.poll() is None:
            ui_process.terminate()


if __name__ == "__main__":
    main()
