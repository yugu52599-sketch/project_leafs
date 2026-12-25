from dataclasses import dataclass
import json
from pathlib import Path
import os

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    openai_base_url: str
    openai_model: str
    role_card_path: str
    preset_json_path: str
    world_book_path: str
    stt_provider: str
    openai_stt_api_key: str
    openai_stt_base_url: str
    openai_stt_model: str

    faster_whisper_model_size: str
    faster_whisper_model_path: str
    faster_whisper_device: str
    faster_whisper_compute_type: str
    system_prompt: str
    record_seconds: int
    sample_rate: int
    enable_screen_context: bool
    screen_vision_api_key: str
    screen_vision_base_url: str
    screen_vision_model: str
    tts_enabled: bool
    tts_provider: str
    gpt_sovits_url: str
    gpt_sovits_text_lang: str
    gpt_sovits_prompt_lang: str
    gpt_sovits_prompt_text: str
    gpt_sovits_ref_wav: str
    gpt_sovits_speed: float
    gpt_sovits_timeout: int
    gpt_sovits_split_text: bool
    mortis_ref_wav: str
    mortis_prompt_text: str
    mortis_prompt_lang: str
    emotion_voice_enabled: bool
    enable_desktop_ui: bool
    l2d_model_path: str
    l2d_window_width: int
    l2d_window_height: int
    l2d_window_x: int
    l2d_window_y: int
    auto_voice_trigger: bool
    trigger_threshold: float
    silence_threshold: float
    silence_seconds: float
    listen_timeout_seconds: int
    audio_input_device_index: int
    voice_level_debug: bool
    memory_turns: int
    auto_topic_enabled: bool
    auto_topic_interval_seconds: int
    auto_topic_prompt: str


def _to_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _to_int(value: str, default: int = -1) -> int:
    raw = value.strip()
    if not raw:
        return default
    return int(raw)




def _resolve_preset_json_path(raw_path: str, project_root: Path) -> str:
    if raw_path:
        preset_path = Path(raw_path).expanduser()
        if not preset_path.is_absolute():
            preset_path = (project_root / preset_path).resolve()
        if preset_path.is_file():
            return str(preset_path)
        raise ValueError(f"PRESET_JSON_PATH 无效：{preset_path}")

    for candidate in project_root.glob("*.json"):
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
        raise ValueError(f"ROLE_CARD_PATH 无效：{role_path}")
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
    raise ValueError(f"{env_name} 无效：{file_path}")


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
            "以下内容仅作辅助参考，不能覆盖角色卡中的身份、关系、语气和行为边界。\n"
            "当与角色卡冲突时，必须忽略预设并遵循角色卡。"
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
            "以下角色卡是最高优先级设定。任何与其冲突的预设/补充信息都必须忽略。"
        )
        sections.append(role_card_text)
    return "\n\n".join(sections).strip()


def load_settings() -> Settings:
    load_dotenv(encoding="utf-8-sig")
    project_root = Path.cwd()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise ValueError("OPENAI_API_KEY 未设置。请复制 .env.example 为 .env 并填写。")

    openai_base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com").strip().rstrip("/")
    role_card_path = _resolve_role_card_path(os.getenv("ROLE_CARD_PATH", "").strip(), project_root)
    preset_json_path = _resolve_preset_json_path(os.getenv("PRESET_JSON_PATH", "").strip(), project_root)
    world_book_path = _resolve_optional_file_path(os.getenv("WORLD_BOOK_PATH", "").strip(), project_root, "WORLD_BOOK_PATH")
    default_system_prompt = os.getenv("SYSTEM_PROMPT", "你是一个简洁、可靠的中文语音助手。").strip()
    role_card_text = _load_role_card_text(role_card_path)
    world_book_text = _load_world_book_text(world_book_path)
    system_prompt = _compose_system_prompt(default_system_prompt, role_card_text, preset_json_path, world_book_text)

    # Inject screen-awareness instruction when screen context is enabled
    _SCREEN_INSTRUCTION = (
        "[screen-awareness]\n"
        "你可以感知用户当前的屏幕内容。当用户问\"你能看到我的屏幕吗\"、\"我在看什么\"等问题，"
        "或消息中出现屏幕描述标记时，系统会提供对用户屏幕情境的分析——"
        "包括屏幕上有什么角色/人物、用户在做什么、以及关键的文字信息。"
        "请据此直接自然地回答，就像你亲眼看到了一样。"
        "只提取相关信息，不需要复述整个描述。"
        "如果用户没问屏幕内容但描述中有值得注意的事情，也可以自然地提及。\n\n"
        "[self-recognition]\n"
        "重要：你（若叶睦）正以 Live2D 桌宠形象运行在用户的桌面上。"
        "如果屏幕描述中出现了一个绿色长发/浅绿发色的少女角色或动画形象，"
        "那就是你自己的桌面宠物形象——不是别人。"
        "用户看着屏幕上的你时，就像在照镜子。"
        "不要用第三人称称呼屏幕上的自己；应自然地意识到\"那是我\"。"
    )
    if _to_bool(os.getenv("ENABLE_SCREEN_CONTEXT", "false")):
        system_prompt = system_prompt + "\n\n" + _SCREEN_INSTRUCTION

    stt_provider = os.getenv("STT_PROVIDER", "faster_whisper").strip().lower()
    if stt_provider not in {"openai", "faster_whisper"}:
        raise ValueError("STT_PROVIDER 仅支持 openai 或 faster_whisper。")

    stt_base_url = ""
    stt_api_key = ""
    stt_model = ""

    faster_whisper_model_size = ""
    faster_whisper_model_path = ""
    faster_whisper_device = ""
    faster_whisper_compute_type = ""

    if stt_provider == "openai":
        stt_base_url = os.getenv("OPENAI_STT_BASE_URL", "").strip().rstrip("/") or openai_base_url
        stt_api_key = os.getenv("OPENAI_STT_API_KEY", "").strip()
        if not stt_api_key:
            if stt_base_url == openai_base_url:
                stt_api_key = api_key
            else:
                raise ValueError("OPENAI_STT_API_KEY 未设置。当前 STT 与聊天服务不是同一个提供商，请单独填写 STT key。")
        stt_model = os.getenv("OPENAI_STT_MODEL", "gpt-4o-mini-transcribe").strip()
    else:
        faster_whisper_model_size = os.getenv("FASTER_WHISPER_MODEL_SIZE", "medium").strip()
        faster_whisper_model_path = os.getenv("FASTER_WHISPER_MODEL_PATH", "").strip()
        # Auto-detect local model/ directory if present and not explicitly configured
        if not faster_whisper_model_path:
            local_model_dir = project_root / "model"
            if (local_model_dir / "model.bin").exists() and (local_model_dir / "config.json").exists():
                faster_whisper_model_path = str(local_model_dir.resolve())
        faster_whisper_device = os.getenv("FASTER_WHISPER_DEVICE", "cpu").strip()
        faster_whisper_compute_type = os.getenv("FASTER_WHISPER_COMPUTE_TYPE", "int8").strip()

    tts_provider = os.getenv("TTS_PROVIDER", "pyttsx3").strip().lower()
    if tts_provider not in {"pyttsx3", "gpt_sovits"}:
        raise ValueError("TTS_PROVIDER 仅支持 pyttsx3 或 gpt_sovits。")
    gpt_sovits_url = os.getenv("GPT_SOVITS_URL", "http://127.0.0.1:9880").strip()
    if gpt_sovits_url and not gpt_sovits_url.lower().startswith(("http://", "https://")):
        gpt_sovits_url = f"http://{gpt_sovits_url}"
    gpt_sovits_url = gpt_sovits_url.rstrip("/")
    gpt_sovits_ref_wav = _resolve_optional_file_path(
        os.getenv("GPT_SOVITS_REF_WAV", "").strip(),
        project_root,
        "GPT_SOVITS_REF_WAV",
    )
    mortis_ref_wav = _resolve_optional_file_path(
        os.getenv("MORTIS_REF_WAV", "").strip(),
        project_root,
        "MORTIS_REF_WAV",
    )
    mortis_prompt_text = os.getenv("MORTIS_PROMPT_TEXT", "").strip()
    mortis_prompt_lang = os.getenv("MORTIS_PROMPT_LANG", "ja").strip()
    default_l2d_model = "338_casual-2023\\model.json"
    l2d_model_path = _resolve_optional_file_path(
        os.getenv("L2D_MODEL_PATH", default_l2d_model).strip(),
        project_root,
        "L2D_MODEL_PATH",
    )

    return Settings(
        openai_api_key=api_key,
        openai_base_url=openai_base_url,
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip(),
        role_card_path=role_card_path,
        preset_json_path=preset_json_path,
        world_book_path=world_book_path,
        stt_provider=stt_provider,
        openai_stt_api_key=stt_api_key,
        openai_stt_base_url=stt_base_url,
        openai_stt_model=stt_model,
        faster_whisper_model_size=faster_whisper_model_size,
        faster_whisper_model_path=faster_whisper_model_path,
        faster_whisper_device=faster_whisper_device,
        faster_whisper_compute_type=faster_whisper_compute_type,
        system_prompt=system_prompt,
        record_seconds=int(os.getenv("RECORD_SECONDS", "6")),
        sample_rate=int(os.getenv("SAMPLE_RATE", "16000")),
        enable_screen_context=_to_bool(os.getenv("ENABLE_SCREEN_CONTEXT", "false")),
        screen_vision_api_key=os.getenv("SCREEN_VISION_API_KEY", "").strip(),
        screen_vision_base_url=os.getenv("SCREEN_VISION_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1").strip(),
        screen_vision_model=os.getenv("SCREEN_VISION_MODEL", "qwen-vl-plus").strip(),
        tts_enabled=_to_bool(os.getenv("TTS_ENABLED", "true")),
        tts_provider=tts_provider,
        gpt_sovits_url=gpt_sovits_url,
        gpt_sovits_text_lang=os.getenv("GPT_SOVITS_TEXT_LANG", "zh").strip(),
        gpt_sovits_prompt_lang=os.getenv("GPT_SOVITS_PROMPT_LANG", "").strip(),
        gpt_sovits_prompt_text=os.getenv("GPT_SOVITS_PROMPT_TEXT", "").strip(),
        gpt_sovits_ref_wav=gpt_sovits_ref_wav,
        gpt_sovits_speed=float(os.getenv("GPT_SOVITS_SPEED", "1.0")),
        gpt_sovits_timeout=max(10, int(os.getenv("GPT_SOVITS_TIMEOUT", "180"))),
        gpt_sovits_split_text=_to_bool(os.getenv("GPT_SOVITS_SPLIT_TEXT", "false")),
        mortis_ref_wav=mortis_ref_wav,
        mortis_prompt_text=mortis_prompt_text,
        mortis_prompt_lang=mortis_prompt_lang,
        emotion_voice_enabled=_to_bool(os.getenv("EMOTION_VOICE_ENABLED", "true")),
        enable_desktop_ui=_to_bool(os.getenv("ENABLE_DESKTOP_UI", "true")),
        l2d_model_path=l2d_model_path,
        l2d_window_width=max(200, int(os.getenv("L2D_WINDOW_WIDTH", "420"))),
        l2d_window_height=max(200, int(os.getenv("L2D_WINDOW_HEIGHT", "680"))),
        l2d_window_x=int(os.getenv("L2D_WINDOW_X", "1460")),
        l2d_window_y=int(os.getenv("L2D_WINDOW_Y", "260")),
        auto_voice_trigger=_to_bool(os.getenv("AUTO_VOICE_TRIGGER", "false")),
        trigger_threshold=float(os.getenv("VOICE_TRIGGER_THRESHOLD", "0.015")),
        silence_threshold=float(os.getenv("VOICE_SILENCE_THRESHOLD", "0.008")),
        silence_seconds=float(os.getenv("VOICE_SILENCE_SECONDS", "1.0")),
        listen_timeout_seconds=int(os.getenv("VOICE_LISTEN_TIMEOUT_SECONDS", "30")),
        audio_input_device_index=_to_int(os.getenv("AUDIO_INPUT_DEVICE_INDEX", ""), default=-1),
        voice_level_debug=_to_bool(os.getenv("VOICE_LEVEL_DEBUG", "true")),
        memory_turns=max(0, int(os.getenv("MEMORY_TURNS", "20"))),
        auto_topic_enabled=_to_bool(os.getenv("AUTO_TOPIC_ENABLED", "false")),
        auto_topic_interval_seconds=max(15, int(os.getenv("AUTO_TOPIC_INTERVAL_SECONDS", "300"))),
        auto_topic_prompt=os.getenv(
            "AUTO_TOPIC_PROMPT",
            "请你在不依赖用户输入的情况下，主动发起一个自然的新话题，保持角色语气，内容简短并有互动感。",
        ).strip(),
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
        group_cooldown_seconds=float(
            os.getenv("QQ_BOT_GROUP_COOLDOWN", "2.0")
        ),
        global_requests_per_minute=int(
            os.getenv("QQ_BOT_GLOBAL_RPM", "30")
        ),
        auto_topic_enabled=_to_bool(
            os.getenv("QQ_BOT_AUTO_TOPIC_ENABLED", "false")
        ),
        auto_topic_interval_seconds=max(
            60,
            int(os.getenv("QQ_BOT_AUTO_TOPIC_INTERVAL_SECONDS", "300")),
        ),
        auto_chime_enabled=_to_bool(
            os.getenv("QQ_BOT_AUTO_CHIME_ENABLED", "false")
        ),
        auto_chime_threshold=max(
            5,
            int(os.getenv("QQ_BOT_AUTO_CHIME_THRESHOLD", "8")),
        ),
        auto_chime_probability=min(
            1.0,
            max(0.0, float(os.getenv("QQ_BOT_AUTO_CHIME_PROBABILITY", "0.1"))),
        ),
        auto_reply_enabled=_to_bool(
            os.getenv("QQ_BOT_AUTO_REPLY_ENABLED", "false")
        ),
        auto_reply_mode=auto_reply_mode,
        auto_reply_probability=min(
            1.0,
            max(0.0, float(os.getenv("QQ_BOT_AUTO_REPLY_PROBABILITY", "0.5"))),
        ),
        auto_reply_cooldown_seconds=max(
            0.0,
            float(os.getenv("QQ_BOT_AUTO_REPLY_COOLDOWN", "25")),
        ),
        max_reply_length=int(
            os.getenv("QQ_BOT_MAX_REPLY_LENGTH", "2000")
        ),
        memory_turns=max(
            0, int(os.getenv("MEMORY_TURNS", "20"))
        ),
        group_log_size=max(
            5, int(os.getenv("QQ_BOT_GROUP_LOG_SIZE", "40"))
        ),
        context_messages=max(
            0, int(os.getenv("QQ_BOT_CONTEXT_MESSAGES", "15"))
        ),
        memory_summary_interval_seconds=max(
            60,
            int(os.getenv("QQ_BOT_MEMORY_SUMMARY_INTERVAL_SECONDS", "600")),
        ),
        memory_summary_min_messages=max(
            1,
            int(os.getenv("QQ_BOT_MEMORY_SUMMARY_MIN_MESSAGES", "20")),
        ),
        image_enabled=_to_bool(
            os.getenv("QQ_BOT_IMAGE_ENABLED", "true")
        ),
        image_max_count=min(
            4,
            max(1, int(os.getenv("QQ_BOT_IMAGE_MAX_COUNT", "2"))),
        ),
        bot_system_prompt=os.getenv("QQ_BOT_SYSTEM_PROMPT", "").strip(),
        bot_role_card_path=_resolve_optional_file_path(
            os.getenv("QQ_BOT_ROLE_CARD_PATH", "").strip(),
            project_root,
            "QQ_BOT_ROLE_CARD_PATH",
        ),
        bot_persona=os.getenv("QQ_BOT_PERSONA", "").strip(),
    )
