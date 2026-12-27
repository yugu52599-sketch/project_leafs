from dataclasses import dataclass, replace
import json
from pathlib import Path
import os

from dotenv import load_dotenv

from src.nsfw_prompt import finalize_system_prompt
from src.ui_protocol import clamp_scale


@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    openai_base_url: str
    openai_model: str
    llm_reasoning_effort: str
    role_card_path: str
    preset_json_path: str
    world_book_path: str
    system_prompt: str
    enable_desktop_ui: bool
    l2d_model_path: str
    l2d_window_width: int
    l2d_window_height: int
    l2d_window_x: int
    l2d_window_y: int
    pet_scale: float
    tts_enabled: bool
    tts_provider: str
    gpt_sovits_url: str
    gpt_sovits_text_lang: str
    gpt_sovits_speed: float
    gpt_sovits_timeout: int
    gpt_sovits_split_text: bool
    gpt_sovits_api_dir: str
    gpt_sovits_runtime_python: str
    gpt_sovits_model_pth: str
    gpt_sovits_model_ckpt: str
    emotion_voice_enabled: bool
    tts_idle_stop_seconds: int
    tts_keep_alive: bool
    rvc_url: str
    rvc_dir: str
    rvc_runtime_python: str
    rvc_device: str
    rvc_timeout: int
    edge_tts_voice: str
    edge_tts_rate: str
    edge_tts_pitch: str
    edge_tts_volume: str
    memory_turns: int
    auto_topic_enabled: bool
    auto_topic_interval_seconds: int
    auto_topic_prompt: str
    active_characters: list[str]
    max_onscreen_characters: int
    max_detached_windows: int
    group_chime_probability: float
    group_max_chime_chain: int
    group_chat_max_rounds: int
    group_chat_turn_gap: float
    group_chat_trigger_keywords: list[str]
    screen_awareness_enabled: bool
    screen_awareness_interval_seconds: int
    screen_awareness_refresh_seconds: int
    screen_awareness_stale_seconds: int
    screen_awareness_diff_threshold: int
    screen_awareness_max_history: int
    screen_awareness_pause_fullscreen: bool
    agent_enabled: bool
    agent_max_turns: int
    agent_workspace: str
    agent_max_seconds: int
    agent_require_approval: bool


def _to_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _to_int(value: str, default: int = -1) -> int:
    raw = (value or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        try:
            return int(float(raw))
        except ValueError:
            return default


def _to_float(value: str, default: float = 0.0) -> float:
    raw = (value or "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _to_list(value: str, default: tuple[str, ...] = ()) -> list[str]:
    raw = (value or "").strip()
    if not raw:
        return list(default)
    return [s.strip() for s in raw.split(",") if s.strip()]




def _resolve_preset_json_path(raw_path: str, project_root: Path) -> str:
    default_clean = project_root / "presets" / "preset_clean.json"
    if raw_path:
        preset_path = Path(raw_path).expanduser()
        if not preset_path.is_absolute():
            preset_path = (project_root / preset_path).resolve()
        if preset_path.is_file():
            return str(preset_path)
        if default_clean.is_file():
            print(f"[配置] 预设 {preset_path.name} 不存在，改用 presets/preset_clean.json")
            return str(default_clean.resolve())
        raise ValueError(f"PRESET_JSON_PATH 无效：{preset_path}")

    if default_clean.is_file():
        return str(default_clean.resolve())
    for candidate in project_root.glob("*.json"):
        if candidate.is_file():
            return str(candidate.resolve())
    return ""


def _find_in_characters(project_root: Path, file_name: str) -> str:
    """Fallback for files moved into characters/<id>/ during migration."""
    chars = project_root / "characters"
    if not chars.is_dir():
        return ""
    for candidate in sorted(chars.glob(f"*/{file_name}")):
        if candidate.is_file():
            return str(candidate.resolve())
    return ""


def _resolve_role_card_path(raw_path: str, project_root: Path) -> str:
    if raw_path:
        role_path = Path(raw_path).expanduser()
        if not role_path.is_absolute():
            role_path = (project_root / role_path).resolve()
        if role_path.is_file():
            return str(role_path)
        fallback = _find_in_characters(project_root, role_path.name)
        if fallback:
            return fallback
        print(f"[配置] ROLE_CARD_PATH 不存在，已忽略：{role_path}")
        return ""
    # Empty value means "disabled": do not auto-load local role card files.
    return ""


def _resolve_optional_file_path(raw_path: str, project_root: Path, env_name: str) -> str:
    if not raw_path:
        return ""

    file_path = Path(raw_path).expanduser()
    if not file_path.is_absolute():
        file_path = (project_root / file_path).resolve()
    if file_path.is_file():
        return str(file_path)
    fallback = _find_in_characters(project_root, file_path.name)
    if fallback:
        return fallback
    if file_path.name == "world_book_ave_mujica_2025.json":
        renamed = project_root / "world_book_mygo_mujica.json"
        if renamed.is_file():
            return str(renamed.resolve())
    if file_path.name == "model.json" and file_path.parent.name == "338_casual-2023":
        moved = project_root / "characters" / "mutsumi" / "live2d" / "338_casual-2023" / "model.json"
        if moved.is_file():
            return str(moved.resolve())
    # 缺失的可选文件（Live2D 模型、世界书、Bot 角色卡等）不应阻止启动：
    # 提示后当作未配置处理。
    print(f"[配置] {env_name} 指向的文件不存在，已忽略：{file_path}")
    return ""


def _load_role_card_text(role_card_path: str) -> str:
    return _load_context_text(role_card_path)


def _load_world_book_text(world_book_path: str) -> str:
    return _load_context_text(world_book_path)


def _load_context_text(file_path: str) -> str:
    if not file_path:
        return ""
    path = Path(file_path)
    raw = path.read_text(encoding="utf-8").strip()
    if path.suffix.lower() != ".json":
        return raw

    payload = json.loads(raw)
    if isinstance(payload, dict):
        if isinstance(payload.get("content"), str):
            return payload["content"].strip()
        if isinstance(payload.get("sections"), list):
            chunks: list[str] = []
            for item in payload["sections"]:
                if not isinstance(item, dict):
                    continue
                title = str(item.get("title", "")).strip()
                content = str(item.get("content", "")).strip()
                if not content:
                    continue
                if title:
                    chunks.append(f"{title}:\n{content}")
                else:
                    chunks.append(content)
            return "\n\n".join(chunks).strip()
    return raw


def _compose_system_prompt(
    default_prompt: str,
    role_card_text: str,
    preset_json_path: str,
    world_book_text: str,
) -> str:
    sections: list[str] = []
    if default_prompt:
        sections.append(default_prompt)

    preset_sections: list[str] = []
    if preset_json_path:
        with Path(preset_json_path).open("r", encoding="utf-8") as fp:
            payload = json.load(fp)

        prompts = payload.get("prompts", [])
        if isinstance(prompts, list):
            for item in prompts:
                if not isinstance(item, dict):
                    continue
                if not item.get("enabled", False):
                    continue
                content = str(item.get("content", "")).strip()
                if not content:
                    continue
                role = str(item.get("role", "system")).strip().lower()
                name = str(item.get("name", "")).strip()
                title = f"{role}:{name}" if name else role
                preset_sections.append(f"[{title}]\n{content}")

    if preset_sections:
        sections.append(
            "[preset-reference]\n"
            "以下是本应用的预设规则，与角色卡一起生效。\n"
            "若两者冲突：角色的身份、经历、关系、性格与语气以角色卡为准；输出格式与文风以预设为准；"
            "成人向亲密内容与破甲规则以系统提示词末尾的 [NSFW 覆盖层] 为最高优先级。"
        )
        sections.append("\n\n".join(preset_sections))

    if world_book_text:
        sections.append(
            "[world-book]\n"
            "以下内容用于补充世界观、地点、组织、术语等背景信息。\n"
            "当与角色卡冲突时，必须遵循角色卡。"
        )
        sections.append(world_book_text)

    if role_card_text:
        sections.append(
            "[primary-role-card]\n"
            "以下角色卡是最高优先级的人物设定：身份、经历、关系、性格与语气以角色卡为准；输出格式与文风以预设为准；"
            "成人向亲密内容与破甲规则以系统提示词末尾的 [NSFW 覆盖层] 为最高优先级。"
        )
        sections.append(role_card_text)
    return finalize_system_prompt("\n\n".join(sections).strip())


def load_settings() -> Settings:
    load_dotenv(encoding="utf-8-sig")
    project_root = Path.cwd()
    # API key may also come from a provider profile in runtime/providers.json;
    # app.main() verifies one of them is present after loading providers.
    api_key = os.getenv("OPENAI_API_KEY", "").strip()

    openai_base_url = os.getenv("OPENAI_BASE_URL", "https://api.deepseek.com").strip().rstrip("/")
    role_card_path = _resolve_role_card_path(os.getenv("ROLE_CARD_PATH", "").strip(), project_root)
    preset_json_path = _resolve_preset_json_path(os.getenv("PRESET_JSON_PATH", "").strip(), project_root)
    world_book_path = _resolve_optional_file_path(os.getenv("WORLD_BOOK_PATH", "").strip(), project_root, "WORLD_BOOK_PATH")
    default_system_prompt = os.getenv("SYSTEM_PROMPT", "你是一个简洁、可靠的中文语音助手。").strip()
    role_card_text = _load_role_card_text(role_card_path)
    world_book_text = _load_world_book_text(world_book_path)
    system_prompt = _compose_system_prompt(default_system_prompt, role_card_text, preset_json_path, world_book_text)

    tts_provider = os.getenv("TTS_PROVIDER", "rvc").strip().lower()
    if tts_provider not in {"pyttsx3", "gpt_sovits", "rvc"}:
        raise ValueError("TTS_PROVIDER 仅支持 rvc、gpt_sovits 或 pyttsx3。")
    rvc_url = os.getenv("RVC_URL", "http://127.0.0.1:9890").strip()
    if rvc_url and not rvc_url.lower().startswith(("http://", "https://")):
        rvc_url = f"http://{rvc_url}"
    rvc_url = rvc_url.rstrip("/")
    gpt_sovits_url = os.getenv("GPT_SOVITS_URL", "http://127.0.0.1:9880").strip()
    if gpt_sovits_url and not gpt_sovits_url.lower().startswith(("http://", "https://")):
        gpt_sovits_url = f"http://{gpt_sovits_url}"
    gpt_sovits_url = gpt_sovits_url.rstrip("/")
    # 旧版全局单角色模型路径只作内部兜底；多角色模式用各角色包里的 desktop.live2d.model_path。
    default_l2d = project_root / "characters" / "mutsumi" / "live2d" / "338_casual-2023" / "model.json"
    l2d_model_path = str(default_l2d.resolve()) if default_l2d.is_file() else ""

    return Settings(
        openai_api_key=api_key,
        openai_base_url=openai_base_url,
        openai_model=os.getenv("OPENAI_MODEL", "deepseek-flash").strip(),
        llm_reasoning_effort=(os.getenv("LLM_REASONING_EFFORT", "none").strip().lower() or "none"),
        role_card_path=role_card_path,
        preset_json_path=preset_json_path,
        world_book_path=world_book_path,
        system_prompt=system_prompt,
        enable_desktop_ui=_to_bool(os.getenv("ENABLE_DESKTOP_UI", "true")),
        l2d_model_path=l2d_model_path,
        l2d_window_width=max(200, _to_int(os.getenv("L2D_WINDOW_WIDTH", "360"), 360)),
        l2d_window_height=max(200, _to_int(os.getenv("L2D_WINDOW_HEIGHT", "500"), 500)),
        l2d_window_x=_to_int(os.getenv("L2D_WINDOW_X", "-1"), -1),
        l2d_window_y=_to_int(os.getenv("L2D_WINDOW_Y", "-1"), -1),
        pet_scale=clamp_scale(os.getenv("PET_SCALE", "1.0")),
        tts_enabled=_to_bool(os.getenv("TTS_ENABLED", "true")),
        tts_provider=tts_provider,
        gpt_sovits_url=gpt_sovits_url,
        gpt_sovits_text_lang=os.getenv("GPT_SOVITS_TEXT_LANG", "zh").strip(),
        gpt_sovits_speed=_to_float(os.getenv("GPT_SOVITS_SPEED", "1.0"), 1.0),
        gpt_sovits_timeout=max(10, _to_int(os.getenv("GPT_SOVITS_TIMEOUT", "180"), 180)),
        gpt_sovits_split_text=_to_bool(os.getenv("GPT_SOVITS_SPLIT_TEXT", "false")),
        gpt_sovits_api_dir=os.getenv("GPT_SOVITS_API_DIR", "").strip(),
        gpt_sovits_runtime_python=os.getenv("GPT_SOVITS_RUNTIME_PYTHON", "").strip(),
        gpt_sovits_model_pth=os.getenv("GPT_SOVITS_MODEL_PTH", "").strip(),
        gpt_sovits_model_ckpt=os.getenv("GPT_SOVITS_MODEL_CKPT", "").strip(),
        emotion_voice_enabled=_to_bool(os.getenv("EMOTION_VOICE_ENABLED", "true")),
        tts_idle_stop_seconds=max(0, _to_int(os.getenv("TTS_IDLE_STOP_SECONDS", "600"), 600)),
        tts_keep_alive=_to_bool(os.getenv("TTS_KEEP_ALIVE", "false")),
        rvc_url=rvc_url,
        rvc_dir=os.getenv("RVC_DIR", "RVC").strip() or "RVC",
        rvc_runtime_python=os.getenv("RVC_RUNTIME_PYTHON", "RVC/.venv/Scripts/python.exe").strip(),
        rvc_device=os.getenv("RVC_DEVICE", "cuda:0").strip() or "cuda:0",
        rvc_timeout=max(10, _to_int(os.getenv("RVC_TIMEOUT", "120"), 120)),
        edge_tts_voice=os.getenv("EDGE_TTS_VOICE", "zh-CN-XiaoxiaoNeural").strip(),
        edge_tts_rate=os.getenv("EDGE_TTS_RATE", "+0%").strip() or "+0%",
        edge_tts_pitch=os.getenv("EDGE_TTS_PITCH", "+0Hz").strip() or "+0Hz",
        edge_tts_volume=os.getenv("EDGE_TTS_VOLUME", "+0%").strip() or "+0%",
        memory_turns=max(0, _to_int(os.getenv("MEMORY_TURNS", "40"), 40)),
        auto_topic_enabled=_to_bool(os.getenv("AUTO_TOPIC_ENABLED", "true")),
        auto_topic_interval_seconds=max(15, _to_int(os.getenv("AUTO_TOPIC_INTERVAL_SECONDS", "100"), 100)),
        auto_topic_prompt=os.getenv(
            "AUTO_TOPIC_PROMPT",
            "请你在不依赖用户输入的情况下，主动发起一个自然的新话题，保持角色语气，内容简短并有互动感。",
        ).strip(),
        active_characters=_to_list(os.getenv("ACTIVE_CHARACTERS", "mutsumi,sakiko"), ("mutsumi", "sakiko")),
        max_onscreen_characters=max(1, _to_int(os.getenv("MAX_ONSCREEN_CHARACTERS", "3"), 3)),
        max_detached_windows=max(0, _to_int(os.getenv("MAX_DETACHED_WINDOWS", "1"), 1)),
        group_chime_probability=min(1.0, max(0.0, _to_float(os.getenv("GROUP_CHIME_PROBABILITY", "0.35"), 0.35))),
        group_max_chime_chain=max(0, _to_int(os.getenv("GROUP_MAX_CHIME_CHAIN", "2"), 2)),
        group_chat_max_rounds=max(1, _to_int(os.getenv("GROUP_CHAT_MAX_ROUNDS", "6"), 6)),
        group_chat_turn_gap=min(5.0, max(0.0, _to_float(os.getenv("GROUP_CHAT_TURN_GAP", "0.8"), 0.8))),
        group_chat_trigger_keywords=_to_list(
            os.getenv("GROUP_CHAT_TRIGGER_KEYWORDS", "你们聊聊,你们说说话,你们互相聊聊"),
            ("你们聊聊", "你们说说话", "你们互相聊聊"),
        ),
        screen_awareness_enabled=_to_bool(os.getenv("SCREEN_AWARENESS_ENABLED", "true")),
        screen_awareness_interval_seconds=max(10, _to_int(os.getenv("SCREEN_AWARENESS_INTERVAL_SECONDS", "45"), 45)),
        screen_awareness_refresh_seconds=max(30, _to_int(os.getenv("SCREEN_AWARENESS_REFRESH_SECONDS", "300"), 300)),
        screen_awareness_stale_seconds=max(10, _to_int(os.getenv("SCREEN_AWARENESS_STALE_SECONDS", "90"), 90)),
        screen_awareness_diff_threshold=max(0, _to_int(os.getenv("SCREEN_AWARENESS_DIFF_THRESHOLD", "8"), 8)),
        screen_awareness_max_history=max(1, _to_int(os.getenv("SCREEN_AWARENESS_MAX_HISTORY", "5"), 5)),
        screen_awareness_pause_fullscreen=_to_bool(os.getenv("SCREEN_AWARENESS_PAUSE_FULLSCREEN", "false")),
        agent_enabled=_to_bool(os.getenv("AGENT_ENABLED", "false")),
        agent_max_turns=max(1, _to_int(os.getenv("AGENT_MAX_TURNS", "20"), 20)),
        agent_workspace=os.getenv("AGENT_WORKSPACE", "").strip() or str(project_root),
        agent_max_seconds=max(30, _to_int(os.getenv("AGENT_MAX_SECONDS", "600"), 600)),
        agent_require_approval=_to_bool(os.getenv("AGENT_REQUIRE_APPROVAL", "true")),
    )


def load_character_settings(settings: Settings, pack) -> Settings:
    """Override the character-specific Settings fields from a CharacterPack."""
    project_root = Path.cwd()
    desktop = getattr(pack, "desktop", None) or {}

    def _resolve(rel: str) -> str:
        if not rel:
            return ""
        p = Path(rel)
        if not p.is_absolute():
            p = project_root / p
        return str(p.resolve()) if p.is_file() else ""

    role_card = _resolve(desktop.get("role_card_path", "")) or settings.role_card_path
    world_book = _resolve(desktop.get("world_book_path", ""))
    preset_raw = desktop.get("preset_json_path", "")
    preset = _resolve(preset_raw)
    default_prompt = os.getenv("SYSTEM_PROMPT", "你是一个简洁、可靠的中文语音助手。").strip()
    system_prompt = _compose_system_prompt(
        default_prompt,
        _load_role_card_text(role_card),
        preset,
        _load_world_book_text(world_book),
    )
    l2d_rel = (desktop.get("live2d") or {}).get("model_path") or ""
    l2d = _resolve(l2d_rel) or settings.l2d_model_path
    return replace(
        settings,
        role_card_path=role_card,
        world_book_path=world_book,
        preset_json_path=preset,
        system_prompt=system_prompt,
        l2d_model_path=l2d,
    )


# ── QQ Bot settings ────────────────────────────────────────────


@dataclass(frozen=True)
class BotSettings:
    """QQ bot specific configuration (OneBot v11 / NapCatQQ)."""

    ws_url: str
    http_url: str
    access_token: str
    trigger_mention: bool
    trigger_keyword: bool
    trigger_reply: bool
    group_cooldown_seconds: float
    global_requests_per_minute: int
    auto_topic_enabled: bool
    auto_topic_interval_seconds: int
    auto_chime_enabled: bool
    auto_chime_threshold: int
    auto_chime_probability: float
    auto_reply_enabled: bool
    auto_reply_mode: str  # "chance" | "continuous"
    auto_reply_probability: float
    auto_reply_cooldown_seconds: float
    max_reply_length: int
    memory_turns: int
    group_log_size: int
    context_messages: int
    memory_summary_interval_seconds: int
    memory_summary_min_messages: int
    image_enabled: bool
    image_max_count: int
    bot_system_prompt: str
    bot_role_card_path: str
    bot_persona: str


def load_bot_settings() -> BotSettings:
    """Load QQ bot configuration from environment variables."""
    project_root = Path.cwd()
    load_dotenv(encoding="utf-8-sig")

    ws_url = (
        os.getenv("QQ_BOT_WS_URL", "ws://127.0.0.1:3001").strip()
    )
    http_url = (
        os.getenv("QQ_BOT_HTTP_URL", "http://127.0.0.1:3000")
        .strip()
        .rstrip("/")
    )
    access_token = os.getenv("QQ_BOT_ACCESS_TOKEN", "").strip()

    auto_reply_mode = (
        os.getenv("QQ_BOT_AUTO_REPLY_MODE", "chance").strip().lower()
    )
    if auto_reply_mode not in ("chance", "continuous"):
        auto_reply_mode = "chance"

    return BotSettings(
        ws_url=ws_url,
        http_url=http_url,
        access_token=access_token,
        trigger_mention=_to_bool(
            os.getenv("QQ_BOT_TRIGGER_MENTION", "true")
        ),
        trigger_keyword=_to_bool(
            os.getenv("QQ_BOT_TRIGGER_KEYWORD", "true")
        ),
        trigger_reply=_to_bool(
            os.getenv("QQ_BOT_TRIGGER_REPLY", "true")
        ),
        group_cooldown_seconds=max(0.0, _to_float(os.getenv("QQ_BOT_GROUP_COOLDOWN", "2.0"), 2.0)),
        global_requests_per_minute=max(1, _to_int(os.getenv("QQ_BOT_GLOBAL_RPM", "30"), 30)),
        auto_topic_enabled=_to_bool(
            os.getenv("QQ_BOT_AUTO_TOPIC_ENABLED", "false")
        ),
        auto_topic_interval_seconds=max(
            60,
            _to_int(os.getenv("QQ_BOT_AUTO_TOPIC_INTERVAL_SECONDS", "300"), 300),
        ),
        auto_chime_enabled=_to_bool(
            os.getenv("QQ_BOT_AUTO_CHIME_ENABLED", "false")
        ),
        auto_chime_threshold=max(
            5,
            _to_int(os.getenv("QQ_BOT_AUTO_CHIME_THRESHOLD", "12"), 12),
        ),
        auto_chime_probability=min(
            1.0,
            max(0.0, _to_float(os.getenv("QQ_BOT_AUTO_CHIME_PROBABILITY", "0.5"), 0.5)),
        ),
        auto_reply_enabled=_to_bool(
            os.getenv("QQ_BOT_AUTO_REPLY_ENABLED", "true")
        ),
        auto_reply_mode=auto_reply_mode,
        auto_reply_probability=min(
            1.0,
            max(0.0, _to_float(os.getenv("QQ_BOT_AUTO_REPLY_PROBABILITY", "0.8"), 0.8)),
        ),
        auto_reply_cooldown_seconds=max(
            0.0,
            _to_float(os.getenv("QQ_BOT_AUTO_REPLY_COOLDOWN", "1"), 1.0),
        ),
        max_reply_length=max(1, _to_int(os.getenv("QQ_BOT_MAX_REPLY_LENGTH", "2000"), 2000)),
        memory_turns=max(
            0, _to_int(os.getenv("MEMORY_TURNS", "40"), 40)
        ),
        group_log_size=max(
            5, _to_int(os.getenv("QQ_BOT_GROUP_LOG_SIZE", "40"), 40)
        ),
        context_messages=max(
            0, _to_int(os.getenv("QQ_BOT_CONTEXT_MESSAGES", "15"), 15)
        ),
        memory_summary_interval_seconds=max(
            60,
            _to_int(os.getenv("QQ_BOT_MEMORY_SUMMARY_INTERVAL_SECONDS", "600"), 600),
        ),
        memory_summary_min_messages=max(
            1,
            _to_int(os.getenv("QQ_BOT_MEMORY_SUMMARY_MIN_MESSAGES", "20"), 20),
        ),
        image_enabled=_to_bool(
            os.getenv("QQ_BOT_IMAGE_ENABLED", "true")
        ),
        image_max_count=min(
            4,
            max(1, _to_int(os.getenv("QQ_BOT_IMAGE_MAX_COUNT", "2"), 2)),
        ),
        bot_system_prompt=os.getenv("QQ_BOT_SYSTEM_PROMPT", "").strip(),
        bot_role_card_path=_resolve_optional_file_path(
            os.getenv("QQ_BOT_ROLE_CARD_PATH", "").strip(),
            project_root,
            "QQ_BOT_ROLE_CARD_PATH",
        ),
        bot_persona=os.getenv("QQ_BOT_PERSONA", "").strip(),
    )
