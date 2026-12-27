"""Declarative schema for all .env settings (drives the launcher and validation)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FieldSpec:
    key: str
    group: str
    label: str
    kind: str  # bool | int | float | str | secret | choice | path | text
    default: str = ""
    help: str = ""
    choices: tuple[str, ...] = ()
    advanced: bool = False


SCHEMA: tuple[FieldSpec, ...] = (
    # ── LLM ──
    FieldSpec("OPENAI_API_KEY", "llm", "API 密钥", "secret", "", "大模型接口密钥"),
    FieldSpec("OPENAI_BASE_URL", "llm", "API 地址", "str", "https://api.deepseek.com", "OpenAI 兼容接口地址"),
    FieldSpec("OPENAI_MODEL", "llm", "对话模型", "str", "deepseek-flash", "支持图片输入的主模型"),
    FieldSpec(
        "LLM_REASONING_EFFORT",
        "llm",
        "思考模式",
        "choice",
        "none",
        "语音对话建议关闭以降低首字延迟",
        ("none", "low", "medium", "high"),
    ),
    FieldSpec("SYSTEM_PROMPT", "system", "默认系统提示", "text", "你是一个简洁、可靠的中文语音助手。", ""),
    FieldSpec("NSFW_MODE", "system", "NSFW 角色扮演", "bool", "true", "允许并主动迎合露骨的浪漫/性内容；关闭后恢复原来的克制边界（重启生效）"),
    FieldSpec("MEMORY_TURNS", "system", "记忆轮数", "int", "40", "带入上下文的历史轮数"),
    # ── 屏幕感知 ──
    FieldSpec("SCREEN_AWARENESS_ENABLED", "screen", "持续屏幕感知", "bool", "true", "后台知道用户在做什么"),
    FieldSpec("SCREEN_AWARENESS_INTERVAL_SECONDS", "screen", "感知间隔 (秒)", "int", "45", "变化检测心跳间隔"),
    FieldSpec("SCREEN_AWARENESS_REFRESH_SECONDS", "screen", "最长刷新间隔 (秒)", "int", "300", "画面无变化也强制理解一次"),
    FieldSpec("SCREEN_AWARENESS_STALE_SECONDS", "screen", "过期阈值 (秒)", "int", "90", "消息到达时超过此值先刷新"),
    FieldSpec("SCREEN_AWARENESS_DIFF_THRESHOLD", "screen", "变化阈值", "int", "8", "dhash 汉明距离阈值"),
    FieldSpec("SCREEN_AWARENESS_MAX_HISTORY", "screen", "活动轨迹条数", "int", "5", ""),
    FieldSpec("SCREEN_AWARENESS_PAUSE_FULLSCREEN", "screen", "全屏时暂停", "bool", "false", ""),
    # ── 语音（仅 TTS） ──
    FieldSpec("TTS_ENABLED", "voice", "语音播报", "bool", "true", ""),
    FieldSpec("TTS_PROVIDER", "voice", "合成引擎", "choice", "rvc", "", ("rvc", "gpt_sovits", "pyttsx3")),
    FieldSpec("RVC_URL", "voice", "RVC 服务地址", "str", "http://127.0.0.1:9890", "本地 RVC 推理服务"),
    FieldSpec("RVC_DIR", "voice", "RVC 目录", "path", "RVC", "RVC 仓库与独立环境"),
    FieldSpec("RVC_RUNTIME_PYTHON", "voice", "RVC 运行时 python", "path", "RVC/.venv/Scripts/python.exe", "按需启动用"),
    FieldSpec("RVC_DEVICE", "voice", "RVC 推理设备", "str", "cuda:0", ""),
    FieldSpec("RVC_TIMEOUT", "voice", "RVC 超时 (秒)", "int", "120", ""),
    FieldSpec("EDGE_TTS_VOICE", "voice", "基础音色", "str", "zh-CN-XiaoxiaoNeural", "edge-tts 默认音色"),
    FieldSpec("EDGE_TTS_RATE", "voice", "基础语速", "str", "+0%", ""),
    FieldSpec("EDGE_TTS_PITCH", "voice", "基础音调", "str", "+0Hz", ""),
    FieldSpec("EDGE_TTS_VOLUME", "voice", "基础音量", "str", "+0%", ""),
    FieldSpec("GPT_SOVITS_URL", "voice", "GPT-SoVITS 地址", "str", "http://127.0.0.1:9880", ""),
    FieldSpec("GPT_SOVITS_TEXT_LANG", "voice", "文本语言", "str", "zh", ""),
    FieldSpec("GPT_SOVITS_SPEED", "voice", "语速", "float", "1.0", ""),
    FieldSpec("GPT_SOVITS_TIMEOUT", "voice", "超时 (秒)", "int", "180", ""),
    FieldSpec("GPT_SOVITS_SPLIT_TEXT", "voice", "服务端分句", "bool", "false", ""),
    FieldSpec("GPT_SOVITS_API_DIR", "voice", "GPT-SoVITS 目录", "path", "", "用于按需启动"),
    FieldSpec("GPT_SOVITS_RUNTIME_PYTHON", "voice", "运行时 python", "path", "", "按需启动用的解释器"),
    FieldSpec(
        "GPT_SOVITS_MODEL_PTH",
        "voice",
        "GPT-SoVITS 默认 SoVITS 权重 (.pth)",
        "path",
        "",
        "仅 GPT-SoVITS 服务启动时加载；各角色权重在下方「角色语音模型」里配置",
    ),
    FieldSpec(
        "GPT_SOVITS_MODEL_CKPT",
        "voice",
        "GPT-SoVITS 默认 GPT 权重 (.ckpt)",
        "path",
        "",
        "仅 GPT-SoVITS 服务启动时加载；各角色权重在下方「角色语音模型」里配置",
    ),
    FieldSpec("EMOTION_VOICE_ENABLED", "voice", "情绪语音切换", "bool", "true", "按回复情绪调整语音（RVC 调语速音调；GPT-SoVITS 切换参考音频）"),
    FieldSpec("TTS_IDLE_STOP_SECONDS", "voice", "闲置自动停止 (秒)", "int", "600", "0 = 不停"),
    FieldSpec("TTS_KEEP_ALIVE", "voice", "保持 TTS 常驻", "bool", "false", ""),
    # ── 角色 ──
    FieldSpec("ACTIVE_CHARACTERS", "characters", "同屏角色", "str", "mutsumi,sakiko", "逗号分隔，第一个为主角色"),
    FieldSpec(
        "MAX_ONSCREEN_CHARACTERS",
        "characters",
        "同屏上限",
        "int",
        "3",
        "最多同屏显示几个角色；在「角色」页加入的角色超过上限时自动调大",
    ),
    FieldSpec("MAX_DETACHED_WINDOWS", "characters", "最多拆出窗口数", "int", "1", ""),
    FieldSpec("ROLE_CARD_PATH", "characters", "角色卡路径（兼容）", "path", "", "迁移旧配置用"),
    FieldSpec("PRESET_JSON_PATH", "characters", "预设路径", "path", "presets/preset_clean.json", ""),
    FieldSpec("WORLD_BOOK_PATH", "characters", "世界书路径", "path", "", ""),
    # ── 角色互聊 ──
    FieldSpec(
        "GROUP_CHIME_PROBABILITY",
        "group",
        "接话概率",
        "float",
        "0.35",
        "你发言后，其他角色主动接话的概率（0–1）；「她们聊聊」自聊不受它限制",
    ),
    FieldSpec(
        "GROUP_MAX_CHIME_CHAIN",
        "group",
        "最多连续接话",
        "int",
        "2",
        "你发言后，其他角色连续接话的条数上限；0 = 不接话（两人时只要 ≥1 效果一样）",
    ),
    FieldSpec(
        "GROUP_CHAT_MAX_ROUNDS",
        "group",
        "自聊最多发言",
        "int",
        "6",
        "一次「她们聊聊」里所有角色合计最多说几句（含开场那句）",
    ),
    FieldSpec(
        "GROUP_CHAT_TURN_GAP",
        "group",
        "发言间隔 (秒)",
        "float",
        "0.8",
        "相邻两次发言之间的停顿（等上一句语音播完后再算）",
    ),
    FieldSpec(
        "GROUP_CHAT_TRIGGER_KEYWORDS",
        "group",
        "自聊触发词",
        "str",
        "你们聊聊,你们说说话,你们互相聊聊",
        "聊天时说到其中任意一个词就触发「她们聊聊」；逗号分隔",
    ),
    # ── 桌面 UI ──
    FieldSpec("ENABLE_DESKTOP_UI", "ui", "显示桌宠", "bool", "true", ""),
    FieldSpec("L2D_WINDOW_WIDTH", "ui", "窗口宽", "int", "360", "单角色基础宽度；每多同屏一个角色加宽（多角色模型在各角色包里配置）"),
    FieldSpec("L2D_WINDOW_HEIGHT", "ui", "窗口高", "int", "500", ""),
    FieldSpec("L2D_WINDOW_X", "ui", "窗口 X", "int", "-1", "-1 = 居中；仅在还没有保存过窗口位置时生效"),
    FieldSpec("L2D_WINDOW_Y", "ui", "窗口 Y", "int", "-1", "-1 = 居中；仅在还没有保存过窗口位置时生效"),
    FieldSpec("PET_SCALE", "ui", "桌宠大小倍率", "float", "1.0", "0.6–1.8；滚轮/菜单可临时调整并记住"),
    # ── 自动话题 ──
    FieldSpec("AUTO_TOPIC_ENABLED", "system", "自动话题 / 自动互聊", "bool", "true", ""),
    FieldSpec("AUTO_TOPIC_INTERVAL_SECONDS", "system", "自动话题间隔 (秒)", "int", "100", ""),
    FieldSpec("AUTO_TOPIC_PROMPT", "system", "自动话题提示", "text", "请你在不依赖用户输入的情况下，主动发起一个自然的新话题，保持角色语气，内容简短并有互动感。", ""),
    # ── Agent ──
    FieldSpec("AGENT_ENABLED", "agent", "启用 Agent 工作模式", "bool", "false", "默认关闭"),
    FieldSpec("AGENT_MAX_TURNS", "agent", "最多步数", "int", "20", ""),
    FieldSpec("AGENT_WORKSPACE", "agent", "工作目录", "path", "", "留空 = 项目根目录"),
    FieldSpec("AGENT_MAX_SECONDS", "agent", "单任务时长上限 (秒)", "int", "600", ""),
    FieldSpec("AGENT_REQUIRE_APPROVAL", "agent", "写入/命令需审批", "bool", "true", ""),
    # ── QQ Bot ──
    FieldSpec("QQ_BOT_WS_URL", "bot", "WebSocket 地址", "str", "ws://127.0.0.1:3001", ""),
    FieldSpec("QQ_BOT_HTTP_URL", "bot", "HTTP 地址", "str", "http://127.0.0.1:3000", ""),
    FieldSpec("QQ_BOT_ACCESS_TOKEN", "bot", "Access Token", "secret", "", ""),
    FieldSpec("QQ_BOT_TRIGGER_MENTION", "bot", "@提及触发", "bool", "true", ""),
    FieldSpec("QQ_BOT_TRIGGER_KEYWORD", "bot", "关键词触发", "bool", "true", ""),
    FieldSpec("QQ_BOT_TRIGGER_REPLY", "bot", "回复链触发", "bool", "true", ""),
    FieldSpec("QQ_BOT_GROUP_COOLDOWN", "bot", "群冷却 (秒)", "float", "2.0", ""),
    FieldSpec("QQ_BOT_GLOBAL_RPM", "bot", "全局 RPM", "int", "30", ""),
    FieldSpec("QQ_BOT_AUTO_TOPIC_ENABLED", "bot", "Bot 自动话题", "bool", "false", ""),
    FieldSpec("QQ_BOT_AUTO_TOPIC_INTERVAL_SECONDS", "bot", "Bot 自动话题间隔", "int", "300", ""),
    FieldSpec("QQ_BOT_AUTO_CHIME_ENABLED", "bot", "自动插话", "bool", "false", ""),
    FieldSpec("QQ_BOT_AUTO_CHIME_THRESHOLD", "bot", "插话阈值", "int", "12", ""),
    FieldSpec("QQ_BOT_AUTO_CHIME_PROBABILITY", "bot", "插话概率", "float", "0.5", ""),
    FieldSpec("QQ_BOT_AUTO_REPLY_ENABLED", "bot", "自动回话", "bool", "true", ""),
    FieldSpec("QQ_BOT_AUTO_REPLY_MODE", "bot", "自动回话模式", "choice", "chance", "", ("chance", "continuous")),
    FieldSpec("QQ_BOT_AUTO_REPLY_PROBABILITY", "bot", "自动回话概率", "float", "0.8", ""),
    FieldSpec("QQ_BOT_AUTO_REPLY_COOLDOWN", "bot", "自动回话冷却 (秒)", "float", "1", ""),
    FieldSpec("QQ_BOT_MAX_REPLY_LENGTH", "bot", "最大回复长度", "int", "2000", ""),
    FieldSpec("QQ_BOT_GROUP_LOG_SIZE", "bot", "每群日志条数", "int", "40", ""),
    FieldSpec("QQ_BOT_CONTEXT_MESSAGES", "bot", "上下文条数", "int", "15", ""),
    FieldSpec("QQ_BOT_MEMORY_SUMMARY_INTERVAL_SECONDS", "bot", "记忆摘要间隔", "int", "600", ""),
    FieldSpec("QQ_BOT_MEMORY_SUMMARY_MIN_MESSAGES", "bot", "摘要最少消息数", "int", "20", ""),
    FieldSpec("QQ_BOT_IMAGE_ENABLED", "bot", "群图片识别", "bool", "true", ""),
    FieldSpec("QQ_BOT_IMAGE_MAX_COUNT", "bot", "每条最多图片", "int", "2", ""),
    FieldSpec("QQ_BOT_SYSTEM_PROMPT", "bot", "Bot 独立提示词", "text", "", "优先于角色卡"),
    FieldSpec("QQ_BOT_ROLE_CARD_PATH", "bot", "Bot 角色卡", "path", "", ""),
    FieldSpec("QQ_BOT_PERSONA", "bot", "Bot 初始人设", "str", "", ""),
)

REMOVED_KEYS: frozenset[str] = frozenset(
    {
        "SCREEN_VISION_API_KEY",
        "SCREEN_VISION_BASE_URL",
        "SCREEN_VISION_MODEL",
        "ENABLE_SCREEN_CONTEXT",
        "STT_PROVIDER",
        "OPENAI_STT_API_KEY",
        "OPENAI_STT_BASE_URL",
        "OPENAI_STT_MODEL",
        "FASTER_WHISPER_MODEL_SIZE",
        "FASTER_WHISPER_MODEL_PATH",
        "FASTER_WHISPER_DEVICE",
        "FASTER_WHISPER_COMPUTE_TYPE",
        "AUDIO_INPUT_DEVICE_INDEX",
        "AUTO_VOICE_TRIGGER",
        "VOICE_TRIGGER_THRESHOLD",
        "VOICE_SILENCE_THRESHOLD",
        "VOICE_SILENCE_SECONDS",
        "VOICE_LISTEN_TIMEOUT_SECONDS",
        "VOICE_LEVEL_DEBUG",
        "RECORD_SECONDS",
        "SAMPLE_RATE",
        # 旧版单角色 GPT-SoVITS 参考音频/文本（现按角色配置在 character.json 的 voices[].gpt_sovits）
        "GPT_SOVITS_PROMPT_LANG",
        "GPT_SOVITS_PROMPT_TEXT",
        "GPT_SOVITS_REF_WAV",
        "MORTIS_PROMPT_LANG",
        "MORTIS_PROMPT_TEXT",
        "MORTIS_REF_WAV",
        # 旧版全局单角色 Live2D 模型路径（现按角色配置在 characters/<id>/character.json 的 desktop.live2d）
        "L2D_MODEL_PATH",
        # 旧版：聊天文本命中关键词就拦截并提示 /w；现仅桌宠「帮忙」按钮可唤起 Agent。
        "AGENT_TRIGGER_KEYWORDS",
    }
)


def schema_by_key() -> dict[str, FieldSpec]:
    return {f.key: f for f in SCHEMA}
