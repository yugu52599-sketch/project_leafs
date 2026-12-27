from pathlib import Path
from queue import Empty, Queue
import json
import subprocess
import threading
from threading import Thread
import time

import sounddevice as sd

from src.agent.approval import new_request_id, wait_for_approval, write_approval_request
from src.agent.loop import AgentLoop
from src.agent.permissions import PermissionGate
from src.agent.subagent import _role_text, make_dispatch_tool
from src.agent.tools import TOOL_SPECS
from src.app_helpers import parse_input, route_user_input, should_auto_selfchat
from src.characters import (
    active_packs,
    build_self_recognition,
    memory_path,
    voice_configs,
    voice_keyword_map,
)
from src.config import load_character_settings, load_settings
from src.emotion_detector import detect_emotion_for_voice
from src.group_chat import (
    GLANCE_MARKER,
    GroupChatOrchestrator,
    Transcript,
    is_self_chat_trigger,
    route_user_message,
)
from src.llm_client import ChatClient
from src.llm_factory import create_client
from src.memory_manager import MemoryStore, generate_summary
from src.nsfw_prompt import finalize_system_prompt
from src.personality import (
    detect_voice_request,
    extract_visible_reply,
    inject_mortis_instruction,
    strip_mortis_prefix,
)
from src.prompt_helpers import build_user_text
from src.providers import ProviderStore
from src.screen_awareness import AwarenessLoop, ScreenAwareness
from src.screen_capture import capture_screen_data_url
from src.session_store import SessionStore
from src.tts_engine import create_speaker
from src.tts_manager import TTSManager
from src.voice_pipeline import VoicePipeline
from src.win_launch import notify_error, spawn_python


_SCREEN_REQUEST_KEYWORDS = [
    "屏幕", "截图", "看什么", "在干嘛", "在做什么", "正在看",
    "网页", "浏览器", "视频", "游戏", "窗口", "打开什么",
    "你看到", "你能看到", "画面", "桌面",
]


def _asks_screen(user_text: str) -> bool:
    lower = user_text.lower()
    return any(kw in lower for kw in _SCREEN_REQUEST_KEYWORDS)


def _start_desktop_ui(settings, state_path: Path, command_path: Path, chars_json: str = "") -> subprocess.Popen | None:
    if not settings.enable_desktop_ui:
        return None
    args = [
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
        "--scale",
        str(settings.pet_scale),
        "--max-detached",
        str(settings.max_detached_windows),
    ]
    if chars_json:
        args.extend(["--characters", chars_json])
    try:
        return spawn_python(args, "desktop_ui.log", cwd=Path.cwd())
    except OSError as exc:
        print(f"[桌面UI错误] 启动失败：{exc}")
        return None


_UI_STATE_LOCK = threading.Lock()
_UI_STATE_LAST_TS = 0


def _write_ui_state(state_path: Path, char_states: dict, chatting: bool = False) -> None:
    """Write the UI state atomically with a strictly increasing timestamp.

    The desktop UI ignores payloads with timestamp <= last seen, so two pushes in
    the same millisecond used to drop the second one (e.g. speaking → idle).
    """
    global _UI_STATE_LAST_TS
    with _UI_STATE_LOCK:
        ts = int(time.time() * 1000)
        if ts <= _UI_STATE_LAST_TS:
            ts = _UI_STATE_LAST_TS + 1
        _UI_STATE_LAST_TS = ts
        payload = {
            "timestamp": ts,
            "characters": char_states,
            "chatting": bool(chatting),
        }
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = state_path.with_name(state_path.name + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            tmp.replace(state_path)
        except OSError:
            pass


def _read_desktop_ui_command(command_path: Path, read_pos: int) -> tuple[dict | None, int]:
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
    if not isinstance(cmd, dict):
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


def _desktop_chars_json(packs) -> str:
    defs = []
    for p in packs:
        d = p.desktop or {}
        l2d = d.get("live2d") or {}
        defs.append(
            {
                "id": p.id,
                "name": p.name,
                "model_path": l2d.get("model_path", ""),
                "idle_motion": l2d.get("idle_motion") or None,
                "expressions": l2d.get("expressions") or {},
                "motions": l2d.get("motions") or {},
                "accent_color": p.accent_color,
            }
        )
    return json.dumps(defs, ensure_ascii=False)


def main() -> None:
    runtime_dir = Path("runtime")
    raw_settings = load_settings()
    providers = ProviderStore(runtime_dir / "providers.json")
    providers.load()
    providers.ensure_from_env(raw_settings.openai_api_key, raw_settings.openai_base_url, raw_settings.openai_model)
    chat_profile = providers.active("chat")
    if not raw_settings.openai_api_key and (chat_profile is None or not chat_profile.api_key):
        notify_error(
            "配置",
            "未配置 API Key：请在 .env 的 OPENAI_API_KEY 或启动器「大脑 → 供应商」里填写后重试。",
        )
        return

    packs = active_packs(Path("characters"), raw_settings.active_characters)
    if not packs:
        notify_error("角色", "没有可用的角色包（characters/<id>/character.json）。")
        return
    cap = raw_settings.max_onscreen_characters
    if len(packs) > cap:
        dropped = "、".join(p.name for p in packs[cap:])
        print(
            f"[角色] 同屏上限为 {cap}，未显示：{dropped}"
            "（可在启动器「角色」页或 .env 的 MAX_ONSCREEN_CHARACTERS 调大）"
        )
    packs = packs[:cap]
    packs_by_id = {p.id: p for p in packs}
    char_order = [p.id for p in packs]
    primary = packs[0]
    settings = load_character_settings(raw_settings, primary) if primary.desktop else raw_settings
    char_settings = {
        p.id: (load_character_settings(settings, p) if p.desktop else settings) for p in packs
    }
    voice_keywords = voice_keyword_map(packs)

    # ── per-character memory + clients (system prompt = static first, memory after) ──
    memories: dict[str, MemoryStore] = {}
    for p in packs:
        store = MemoryStore(memory_path(runtime_dir, p.id))
        store.load()
        memories[p.id] = store

    def _make_char_clients() -> dict[str, object]:
        out: dict[str, object] = {}
        for p in packs:
            sp = char_settings[p.id].system_prompt
            ctx = memories[p.id].enabled_context()
            if ctx:
                # Keep the NSFW override last: memory goes before it, not after.
                sp = finalize_system_prompt(sp + "\n\n" + ctx)
            if chat_profile is not None:
                model = chat_profile.models.get("chat") or settings.openai_model
                out[p.id] = create_client(
                    chat_profile, model=model, system_prompt=sp,
                    reasoning_effort=settings.llm_reasoning_effort,
                )
            else:
                out[p.id] = ChatClient(
                    settings.openai_api_key,
                    settings.openai_base_url,
                    settings.openai_model,
                    sp,
                    reasoning_effort=settings.llm_reasoning_effort,
                )
        return out

    clients = _make_char_clients()
    chat = clients[primary.id]

    ui_state_path = runtime_dir / "desktop_ui_state.json"
    ui_command_path = runtime_dir / "desktop_ui_commands.jsonl"
    heartbeat_path = runtime_dir / "app_heartbeat"
    ui_command_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        ui_command_path.write_text("", encoding="utf-8")
    except OSError:
        pass

    # ── crash recovery: summarize a leftover session into every active character ──
    session_store = SessionStore(runtime_dir / "session_history.json")
    leftovers = session_store.load()
    if len(leftovers) >= 4:
        summary = generate_summary(chat, _history_text(leftovers))
        if summary:
            for store in memories.values():
                store.add(summary)
            print(f"[记忆] 已补存上次会话摘要: {summary}")
            session_store.clear()
            # 让补存的摘要立刻生效于本次会话的系统提示词
            clients = _make_char_clients()
            chat = clients[primary.id]
        else:
            print("[记忆] 上次会话摘要生成失败，保留 session_history.json 以便下次重试。")

    # ── state / awareness / tts ──
    default_voice_ids: dict[str, str] = {}
    for p in packs:
        vs = voice_configs(p)
        default_voice_ids[p.id] = next((v.id for v in vs if v.default), vs[0].id if vs else "")
    char_states: dict[str, dict] = {
        cid: {
            "status": "idle",
            "emotion": "",
            "voice": default_voice_ids.get(cid, ""),
            "text": "",
            "text_id": 0,
        }
        for cid in char_order
    }

    chat_ctx = {"chatting": False}

    def push_state() -> None:
        _write_ui_state(
            ui_state_path,
            {cid: dict(st) for cid, st in char_states.items()},
            chatting=chat_ctx["chatting"],
        )

    awareness = ScreenAwareness(max_history=settings.screen_awareness_max_history)
    awareness_loop = None
    if settings.screen_awareness_enabled:
        vision_profile = providers.active("vision") or chat_profile
        if vision_profile is not None:
            v_model = (
                vision_profile.models.get("vision")
                or vision_profile.models.get("chat")
                or settings.openai_model
            )
            vision_client = create_client(
                vision_profile, model=v_model, system_prompt="",
                reasoning_effort=settings.llm_reasoning_effort,
            )
        else:
            vision_client = chat
        awareness_loop = AwarenessLoop(awareness, vision_client, settings)
        awareness_loop.start()
        print("[屏幕感知] 已开启（后台智能心跳）")

    tts_manager = TTSManager(settings)
    voice_state = {"current": default_voice_ids.get(primary.id, "")}
    # Mortis 双人格只属于支持 mortis 语音的主角包（睦）；其他主角不注入 Mortis 指令。
    supports_mortis = any(v.id == "mortis" for v in voice_configs(primary))
    rvc_warned: set[str] = set()

    def _tts_idle_loop() -> None:
        while True:
            time.sleep(60.0)
            try:
                if tts_manager.stop_if_idle():
                    print("[TTS] 闲置超时，已停止 TTS 服务。")
            except Exception:  # noqa: BLE001
                pass

    Thread(target=_tts_idle_loop, daemon=True).start()
    transcript = Transcript(max_entries=40)
    turn_ctx: dict = {"image": None, "replies": [], "primary": primary.id, "awareness": True}

    def pick_speaker(cid: str):
        pack = packs_by_id.get(cid)
        voices = voice_configs(pack) if pack else []
        if not voices:
            return None, default_voice_ids.get(cid, "")
        if cid == primary.id and supports_mortis and voice_state["current"] == "mortis":
            voice = next((v for v in voices if v.id == "mortis"), None)
            if voice is None:
                voice = next((v for v in voices if v.default), voices[0])
        else:
            voice = next((v for v in voices if v.default), voices[0])
        speaker = None
        if settings.tts_enabled and settings.tts_provider in ("gpt_sovits", "rvc"):
            tts_manager.note_activity()
            if not tts_manager.ensure_running(timeout=90.0):
                print("[TTS] TTS 服务未就绪，本次只输出文字。")
                return None, voice.id
            speaker = tts_manager.speaker_for(voice)
            if speaker is None and settings.tts_provider == "rvc" and voice.id not in rvc_warned:
                rvc_warned.add(voice.id)
                print(f"[TTS] 语音 {voice.id} 未配置 RVC 模型，本次只输出文字。")
        elif settings.tts_enabled and settings.tts_provider == "pyttsx3":
            try:
                speaker = create_speaker(settings)
            except Exception:  # noqa: BLE001
                speaker = None
        return speaker, voice.id

    def reply_fn(cid: str, transcript_text: str, instruction: str, stop_event) -> str:
        client = clients[cid]
        primary_cid = turn_ctx.get("primary") or primary.id
        glance = GLANCE_MARKER in (instruction or "")
        # 屏幕感知：主回应者总是带；她们闲聊时只在被标记为「瞟一眼用户」的那一轮带，
        # 其他闲聊/接话轮不带，避免每句都在分析屏幕。
        awareness_on = settings.screen_awareness_enabled and (
            glance or (turn_ctx.get("awareness", True) and cid == primary_cid)
        )
        awareness_text = awareness.inject_text(time.time()) if awareness_on else ""
        image = None
        if turn_ctx.get("image") and cid == primary_cid:
            image = turn_ctx["image"]
            turn_ctx["image"] = None
        user_text = build_user_text(
            transcript_text,
            awareness_text,
            screen_attached=bool(image),
            self_and_peers=build_self_recognition(packs, self_id=cid) if image else "",
        )
        user_text = user_text + "\n\n[系统指令] " + instruction
        if cid == primary.id and supports_mortis and voice_state["current"] == "mortis":
            user_text = inject_mortis_instruction(user_text)
        char_states[cid]["status"] = "thinking"
        push_state()
        parts: list[str] = []
        stream = None
        try:
            stream = client.reply_stream(user_text, image_data_url=image, history=None)
            for chunk in stream:
                if stop_event.is_set():
                    break
                parts.append(chunk)
        except Exception as exc:  # noqa: BLE001
            print(f"[对话错误] {cid}: {exc}")
            char_states[cid]["status"] = "idle"
            push_state()
            return ""
        finally:
            close = getattr(stream, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass
        if stop_event.is_set():
            # 被打断：丢弃半截回复，别写进对话流/气泡/记忆
            char_states[cid]["status"] = "idle"
            push_state()
            return ""
        raw = "".join(parts)
        is_mortis, raw = strip_mortis_prefix(raw)
        if is_mortis and cid == primary.id and supports_mortis and voice_state["current"] != "mortis":
            voice_state["current"] = "mortis"
            print("[系统] 检测到 Mortis 标记 → 已切换到 Mortis 语音。")
        # 清洗后为空（例如只有 <think> 隐藏块）就当作没有可见回复，不能回退到 raw。
        visible = extract_visible_reply(raw, dialogue_only=False).strip()
        if visible:
            turn_ctx.setdefault("replies", []).append(visible)
        else:
            char_states[cid]["status"] = "idle"
            push_state()
        return visible

    def speak_fn(cid: str, text: str, stop_event) -> None:
        # Publish the speech text + speaking status FIRST: pick_speaker() may block
        # for tens of seconds while the local RVC service cold-starts.
        char_states[cid]["text"] = text
        char_states[cid]["text_id"] = int(char_states[cid].get("text_id", 0)) + 1
        for other in char_order:
            if other != cid and char_states[other]["status"] in ("speaking", "thinking"):
                char_states[other]["status"] = "idle"
        char_states[cid]["status"] = "speaking"
        push_state()
        speaker, voice_mode = pick_speaker(cid)
        if stop_event.is_set():
            char_states[cid]["status"] = "idle"
            push_state()
            return
        emotion = ""
        try:
            pack = packs_by_id.get(cid)
            vc = next((v for v in voice_configs(pack) if v.id == voice_mode), None) if pack else None
            emotion = detect_emotion_for_voice(
                text, voice_mode, emotion_ref_dir=(vc.emotion_ref_dir or "") if vc else ""
            ).get("emotion", "")
        except Exception:  # noqa: BLE001
            emotion = ""
        char_states[cid]["emotion"] = emotion
        char_states[cid]["voice"] = voice_mode
        push_state()
        try:
            tts_manager.note_activity()
        except Exception:  # noqa: BLE001
            pass
        try:
            if stop_event.is_set():
                pass
            elif speaker is not None and not hasattr(speaker, "synthesize"):
                speaker.speak(text)
            else:
                pipeline = VoicePipeline(
                    speaker,
                    voice_mode=voice_mode,
                    emotion_enabled=settings.emotion_voice_enabled,
                )
                pipeline.run(iter([text]), stop_event)
        except Exception as exc:  # noqa: BLE001
            print(f"[播报错误] {cid}: {exc}")
        finally:
            char_states[cid]["status"] = "idle"
            push_state()

    orchestrator = GroupChatOrchestrator(
        packs,
        transcript,
        reply_fn,
        speak_fn,
        chime_probability=settings.group_chime_probability,
        max_chain=settings.group_max_chime_chain,
        max_rounds=settings.group_chat_max_rounds,
        turn_gap=settings.group_chat_turn_gap,
    )

    # ── desktop UI + console ──
    ui_process = _start_desktop_ui(
        settings, ui_state_path, ui_command_path, chars_json=_desktop_chars_json(packs)
    )
    push_state()
    console_queue = _start_console_reader()
    auto_topic_enabled = settings.auto_topic_enabled
    next_auto_topic_at = (
        time.monotonic() + settings.auto_topic_interval_seconds if auto_topic_enabled else None
    )

    _cmd_read_pos = 0
    _cmd_count = 0

    def _cleanup_command_file() -> None:
        nonlocal _cmd_read_pos, _cmd_count
        try:
            raw = ui_command_path.read_bytes()
            remaining = raw[_cmd_read_pos:]
            ui_command_path.write_bytes(remaining)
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

    _last_heartbeat = 0.0

    def touch_heartbeat(force: bool = False) -> None:
        """Mark the app as alive for the desktop UI console panel (every ~3s)."""
        nonlocal _last_heartbeat
        now = time.monotonic()
        if not force and now - _last_heartbeat < 3.0:
            return
        _last_heartbeat = now
        try:
            heartbeat_path.write_text(str(int(time.time())), encoding="utf-8")
        except OSError:
            pass

    def toggle_awareness() -> None:
        if awareness_loop is None:
            return
        if awareness_loop.paused:
            awareness_loop.resume()
            print("[屏幕感知] 已恢复。")
        else:
            awareness_loop.pause()
            awareness.clear()
            print("[屏幕感知] 已暂停。")

    def _reset_auto_topic() -> None:
        nonlocal next_auto_topic_at
        if auto_topic_enabled and next_auto_topic_at is not None:
            next_auto_topic_at = time.monotonic() + settings.auto_topic_interval_seconds

    pending_text = ""
    pending_target = ""
    pending_work = ""
    pending_selfchat = False
    quit_requested = False
    agent_mode = {"armed": False}

    def _arm_agent() -> None:
        """Arm agent mode from the desktop 「帮忙」 button; the next input is the task."""
        if not settings.agent_enabled:
            print("[Agent] 工作模式未启用（启动器 → 大脑 → Agent → 启用 Agent 工作模式）。")
            return
        agent_mode["armed"] = True
        print("[Agent] 已就绪：请直接在输入框写下想让她帮忙做的事。")

    def _route_user_input(text: str, target: str = "") -> bool:
        """Send one text input to agent (when armed) or normal chat."""
        nonlocal pending_text, pending_target, pending_work
        kind, payload = route_user_input(
            text, armed=agent_mode["armed"], agent_enabled=settings.agent_enabled
        )
        if kind == "ignore":
            return False
        if kind == "work":
            agent_mode["armed"] = False
            pending_work = payload
            return True
        pending_text = payload
        pending_target = target
        return True

    # ── Agent work mode helpers ──
    approval_req_path = runtime_dir / "agent_approval.json"
    approval_res_path = runtime_dir / "agent_approval_result.json"
    agent_logs_dir = runtime_dir / "agent_logs"
    lead_tools = list((primary.agent or {}).get("tools") or [t["name"] for t in TOOL_SPECS])
    current_stop = {"event": None}

    def _ask_approval(actor: str, tool: str, args: dict, preview: str) -> str:
        if not settings.agent_require_approval:
            return "once"
        req_id = new_request_id()
        summary = json.dumps(args, ensure_ascii=False)[:200]
        try:
            write_approval_request(approval_req_path, req_id, actor, tool, summary, preview)
        except OSError as exc:
            print(f"[Agent] 写入确认请求失败：{exc}")
            return "deny"
        print(f"[Agent] 需要确认：{actor} 想执行 {tool} —— {summary[:120]}")
        try:
            return wait_for_approval(
                approval_req_path,
                approval_res_path,
                req_id,
                timeout=120.0,
                cancel_event=current_stop.get("event"),
            )
        except Exception:  # noqa: BLE001
            return "deny"

    def _make_loop_factory(workspace: Path, gate: PermissionGate, stop_holder: dict):
        def _make_loop(pack, *, tools, system_prompt, actor, max_turns):
            profile = providers.active("agent")
            model = ""
            if profile is not None:
                model = profile.models.get("agent") or profile.models.get("chat") or settings.openai_model
                client = create_client(
                    profile, model=model, system_prompt="",
                    reasoning_effort=settings.llm_reasoning_effort,
                )
            else:
                client = ChatClient(
                    settings.openai_api_key,
                    settings.openai_base_url,
                    settings.openai_model,
                    "",
                    reasoning_effort=settings.llm_reasoning_effort,
                )
            extra: list[dict] = []
            handlers: dict = {}
            if "dispatch_subagent" in tools:
                spec, handler = make_dispatch_tool(
                    packs,
                    primary.id,
                    make_loop=lambda p, **kw: _make_loop(p, **kw),
                    transcript=transcript,
                    stop_event=stop_holder.get("stop"),
                    lead_tools=lead_tools,
                    lead_max_turns=settings.agent_max_turns,
                )
                extra.append(spec)
                handlers["dispatch_subagent"] = handler
            return AgentLoop(
                client,
                tools=list(tools),
                workspace=workspace,
                gate=gate,
                max_turns=max_turns,
                max_seconds=settings.agent_max_seconds,
                audit_dir=agent_logs_dir,
                extra_tools=extra,
                tool_handlers=handlers,
            )

        return _make_loop

    def make_work_worker(task: str):
        def worker(stop_event) -> None:
            if not settings.agent_enabled:
                print("[Agent] 工作模式未启用（启动器 → 大脑 → Agent → 启用 Agent 工作模式）。")
                return
            workspace = Path(settings.agent_workspace).expanduser()
            try:
                workspace.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            stop_holder = {"stop": stop_event}
            gate = PermissionGate(
                workspace,
                ask_fn=lambda name, args, preview: _ask_approval(primary.id, name, args, preview),
            )
            make_loop = _make_loop_factory(workspace, gate, stop_holder)
            persona_note = str((primary.agent or {}).get("persona_note") or "")
            lead_system_prompt = (
                _role_text(primary)
                + "\n\n[工作模式·主代理] 你现在在帮用户处理一个实际任务。可以调用工具读写文件、执行命令（需用户批准）、"
                "查阅网页；需要时用 dispatch_subagent 把子任务交给在场且被设为 sub 的子代理角色，汇总后向用户汇报。"
                "完成后用你自己的角色口吻简短汇报结果（300 字以内），不要替别人发言。"
                + (("\n" + persona_note) if persona_note else "")
            )

            def on_phase(phase: str) -> None:
                if phase == "working":
                    char_states[primary.id]["status"] = "working"
                elif phase == "done" and char_states[primary.id]["status"] == "working":
                    char_states[primary.id]["status"] = "idle"
                push_state()

            print(f"[Agent] 开始工作：{task}")
            lead_loop = make_loop(
                primary,
                tools=lead_tools + ["dispatch_subagent"],
                system_prompt=lead_system_prompt,
                actor=primary.id,
                max_turns=settings.agent_max_turns,
            )
            res = lead_loop.run(lead_system_prompt, task, stop_event, on_phase=on_phase)
            if res.summary:
                print(f"[Agent] {primary.name}：{res.summary}")
                transcript.append("user", task, time.time())
                transcript.append(primary.id, res.summary)
                try:
                    session_store.append_turn(task, res.summary)
                except OSError:
                    pass
                speak_fn(primary.id, res.summary, stop_event)
            else:
                print(f"[Agent] 任务结束（{res.stop_reason}），没有汇报。")

        return worker

    def run_self_chat_worker() -> None:
        chat_ctx["chatting"] = True
        # 她们之间闲聊时不注入屏幕感知，让她们像人一样互相聊天、发散话题。
        turn_ctx["awareness"] = False
        push_state()
        try:
            run_worker(lambda stop: orchestrator.start_self_chat(stop))
        finally:
            turn_ctx["awareness"] = True
            chat_ctx["chatting"] = False
            push_state()

    def run_worker(worker_fn) -> bool:
        """Run a chat turn in a worker thread; poll for interrupt/new text meanwhile."""
        nonlocal pending_text, pending_target, pending_work, pending_selfchat, quit_requested
        stop_event = threading.Event()
        current_stop["event"] = stop_event
        th = Thread(target=worker_fn, args=(stop_event,), daemon=True)
        th.start()
        while th.is_alive():
            touch_heartbeat()
            cmd = _next_ui_command()
            if cmd is not None:
                ctype = str(cmd.get("type", "")).lower()
                if ctype == "interrupt":
                    stop_event.set()
                    sd.stop()
                    orchestrator.stop()
                elif ctype == "text":
                    txt = str(cmd.get("text", "")).strip()
                    if txt:
                        stop_event.set()
                        sd.stop()
                        orchestrator.stop()
                        _route_user_input(txt, str(cmd.get("target") or ""))
                elif ctype == "group_chat_start":
                    stop_event.set()
                    sd.stop()
                    orchestrator.stop()
                    pending_selfchat = True
                elif ctype == "group_chat_stop":
                    stop_event.set()
                    sd.stop()
                    orchestrator.stop()
                elif ctype == "toggle_awareness":
                    toggle_awareness()
                elif ctype == "work_mode_on":
                    stop_event.set()
                    sd.stop()
                    orchestrator.stop()
                    _arm_agent()
                elif ctype == "quit":
                    stop_event.set()
                    sd.stop()
                    orchestrator.stop()
                    quit_requested = True
                elif ctype == "console_input":
                    raw = str(cmd.get("text", "")).strip()
                    if raw:
                        kind, payload = parse_input(raw, settings)
                        if kind == "quit":
                            stop_event.set()
                            sd.stop()
                            orchestrator.stop()
                            quit_requested = True
                        elif kind == "text" and payload:
                            stop_event.set()
                            sd.stop()
                            orchestrator.stop()
                            _route_user_input(payload, "")
            raw = _console_input(timeout=0.1)
            if raw is not None:
                kind, payload = parse_input(raw, settings)
                if kind == "quit":
                    stop_event.set()
                    sd.stop()
                    orchestrator.stop()
                    quit_requested = True
                elif kind == "text" and payload:
                    stop_event.set()
                    sd.stop()
                    orchestrator.stop()
                    _route_user_input(payload, "")
        th.join(timeout=3.0)
        return stop_event.is_set()

    print("语音助手已启动（多角色群聊模式）。")
    print(f"同屏角色: {'、'.join(p.name for p in packs)}（主角色: {primary.name}）")
    print(f"语音播报开关: {'开启' if settings.tts_enabled else '关闭'}（{settings.tts_provider}）")
    print("控制台直接输入文字回车发送；桌宠：悬停点「打字」输入；点「帮忙」后再输入任务 = Agent；q 退出。")
    if auto_topic_enabled:
        print(f"自动话题/自动互聊已开启：每 {settings.auto_topic_interval_seconds} 秒尝试一次。")
    if ui_process:
        print(f"桌面 Live2D UI 已启动: {'、'.join(p.name for p in packs)}")
    touch_heartbeat(force=True)

    try:
        while not quit_requested:
            if pending_work:
                task = pending_work
                pending_work = ""
                run_worker(make_work_worker(task))
                _reset_auto_topic()
                continue
            if pending_selfchat:
                pending_selfchat = False
                print("[系统] 开始「她们聊聊」。")
                run_self_chat_worker()
                _reset_auto_topic()
                continue

            user_text = pending_text
            pending_text = ""
            user_target = pending_target
            pending_target = ""
            auto_topic_turn = False
            start_self_chat_now = False

            while not user_text and not start_self_chat_now and not quit_requested:
                touch_heartbeat()
                if (
                    auto_topic_enabled
                    and next_auto_topic_at is not None
                    and time.monotonic() >= next_auto_topic_at
                ):
                    if should_auto_selfchat(time.monotonic(), next_auto_topic_at, len(packs)):
                        start_self_chat_now = True
                        print("[系统] 达到定时间隔，角色们自动开始互聊。")
                    else:
                        user_text = _auto_topic_user_text(settings)
                        auto_topic_turn = True
                    break
                cmd = _next_ui_command()
                if cmd is not None:
                    ctype = str(cmd.get("type", "")).lower()
                    if ctype == "text":
                        txt = str(cmd.get("text", "")).strip()
                        if txt and _route_user_input(txt, str(cmd.get("target") or "")):
                            break
                    elif ctype == "quit":
                        quit_requested = True
                        break
                    elif ctype == "group_chat_start":
                        start_self_chat_now = True
                        break
                    elif ctype == "toggle_awareness":
                        toggle_awareness()
                    elif ctype == "work_mode_on":
                        _arm_agent()
                    elif ctype == "console_input":
                        raw = str(cmd.get("text", "")).strip()
                        if raw:
                            kind, payload = parse_input(raw, settings)
                            if kind == "quit":
                                quit_requested = True
                                break
                            elif kind == "text" and payload:
                                if _route_user_input(payload, ""):
                                    break
                    continue
                raw = _console_input()
                if raw is None:
                    continue
                kind, payload = parse_input(raw, settings)
                if kind == "quit":
                    quit_requested = True
                elif kind == "text" and payload:
                    if _route_user_input(payload, ""):
                        break
            if quit_requested:
                break
            if start_self_chat_now:
                run_self_chat_worker()
                _reset_auto_topic()
                continue
            if not user_text:
                continue

            if is_self_chat_trigger(user_text, settings.group_chat_trigger_keywords) and len(packs) >= 2:
                print("[系统] 触发「她们聊聊」。")
                run_self_chat_worker()
                _reset_auto_topic()
                continue

            if auto_topic_turn:
                print("[系统] 达到定时间隔，开始主动发起话题。")
            else:
                print(f"[你] {user_text}")

            # ── voice keywords ──
            voice_request = detect_voice_request(user_text, voice_keywords)
            if supports_mortis and voice_request == "mortis":
                voice_state["current"] = "mortis"
                print("[系统] 检测到 Mortis 触发词 → 已切换到 Mortis 语音。")
            elif supports_mortis and voice_request == "mutsumi":
                voice_state["current"] = "mutsumi"
                print("[系统] 检测到睦触发词 → 已切换回睦语音。")

            # ── ambient screen awareness ──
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
                cur = awareness.current
                if cur is not None:
                    print(f"[屏幕感知] {cur.activity}（{cur.app}）")
            # 用户明确问“屏幕上有什么”时，即使持续感知关闭也要截图。
            if asks_screen:
                try:
                    image_data_url = capture_screen_data_url()
                except Exception as exc:  # noqa: BLE001
                    print(f"[屏幕感知] 截图失败：{exc}")
            if auto_topic_turn and awareness.current is not None:
                user_text = user_text + "\n[系统提示：结合你刚才看到的用户状态，自然地主动开启一个话题或关心一句。]"

            turn_ctx["image"] = image_data_url
            turn_ctx["replies"] = []
            turn_ctx["awareness"] = True
            turn_ctx["primary"] = (
                user_target
                if user_target in packs_by_id
                else (route_user_message(user_text, packs) or primary.id)
            )
            run_worker(
                lambda stop: orchestrator.handle_user_message(
                    user_text, stop, target=(user_target if user_target in packs_by_id else None)
                )
            )
            turn_ctx["image"] = None
            replies = [r for r in turn_ctx.pop("replies", []) if r]
            if replies:
                combined = "\n".join(replies)
                print(f"[AI] {combined}")
                try:
                    session_store.append_turn(user_text, combined)
                except OSError:
                    pass
            _reset_auto_topic()
    finally:
        # ── save conversation memory on exit ──
        try:
            entries = transcript.recent(40)
            if len(entries) >= 4:
                text = "\n".join(
                    f"[{transcript.names.get(e.speaker, e.speaker)}] {e.text[:300]}" for e in entries
                )
                summary = generate_summary(chat, text)
                if summary:
                    for store in memories.values():
                        store.add(summary)
                    print(f"[记忆] 已保存对话摘要: {summary}")
                    session_store.clear()
                else:
                    print("[记忆] 对话摘要生成失败，已保留本次会话记录以便下次补存。")
        except Exception:  # noqa: BLE001
            pass

        if awareness_loop is not None:
            awareness_loop.stop()
        try:
            tts_manager.shutdown()
        except Exception:  # noqa: BLE001
            pass
        if ui_process and ui_process.poll() is None:
            ui_process.terminate()
        try:
            heartbeat_path.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    main()
