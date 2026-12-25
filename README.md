# Project Leaf

**若叶睦 × AI 桌面助手** — Live2D 桌宠 + 语音对话 + 屏幕感知。

她是一个运行在 Windows 桌面的 AI 角色，有自己的 Live2D 形象、语音、和记忆。你可以和她说话，她会看到你的屏幕，用若叶睦的语气回应你。

另附 QQ 群聊机器人模式，把同一个角色放进群里。

---

## 桌面版（核心）

### 她能做到什么

- **语音对话** — 对着麦克风说话，她用 GPT-SoVITS 语音回答你。支持双语音切换（睦 / Mortis），关键词自动触发。
- **Live2D 桌宠** — 小巧的桌面窗口（360×500），模型可拖动，有状态指示器告诉你她在听、在想、还是在说。
- **看到你的屏幕** — 你说"看我在干嘛"，她截图 → 视觉模型理解 → 用角色的语气回应你屏幕上正在发生的事情。
- **角色扮演** — 她认真扮演若叶睦，有详细角色卡、世界观设定、对话记忆。退出时会把这次聊天的摘要存下来，下次继续。
- **主动找你说话** — 可配置自动话题，隔一段时间她会自己发起对话。

### 快速开始

```powershell
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. 准备配置
copy .env.example .env
```

编辑 `.env`，最低限度填写：

```ini
OPENAI_API_KEY=sk-xxx          # LLM API 密钥
OPENAI_BASE_URL=https://api.deepseek.com
OPENAI_MODEL=deepseek-v4-pro
```

然后启动：

```powershell
python -m src.app
```

或者用图形化配置界面（可视化编辑 `.env`）：

```powershell
python -m src.launcher
```

### 她怎么运作的

```
你说话 → 麦克风录音 → STT 转文字
    ↓
截屏? ← 你的话里有"屏幕""在看什么"等关键词
    ↓
LLM（角色卡 + 世界书 + 记忆 + 你的话 + 屏幕描述）
    ↓
回复清洗（去思考块/动作描写/格式标签）
    ↓
TTS 语音播报 ← Live2D 窗口同步状态
```

### 配置参考

```ini
# ── LLM ──
OPENAI_API_KEY=sk-xxx
OPENAI_BASE_URL=https://api.deepseek.com
OPENAI_MODEL=deepseek-v4-pro

# ── 语音识别 ──
STT_PROVIDER=faster_whisper          # faster_whisper | vosk | openai
FASTER_WHISPER_MODEL_SIZE=medium     # tiny/base/small/medium/large-v3
FASTER_WHISPER_DEVICE=cuda           # cpu | cuda
FASTER_WHISPER_COMPUTE_TYPE=float16  # int8 | float16

# ── 语音合成 ──
TTS_ENABLED=true
TTS_PROVIDER=gpt_sovits              # gpt_sovits | pyttsx3
GPT_SOVITS_URL=http://127.0.0.1:9880
GPT_SOVITS_REF_WAV=若叶睦\参考音频.wav
GPT_SOVITS_PROMPT_TEXT=参考文本
GPT_SOVITS_PROMPT_LANG=ja
GPT_SOVITS_SPEED=1.0

# Mortis 独立语音（不配则复用睦的设置）
MORTIS_REF_WAV=墨提斯\参考音频.wav
MORTIS_PROMPT_TEXT=参考文本
MORTIS_PROMPT_LANG=ja

# ── 音频输入 ──
AUDIO_INPUT_DEVICE_INDEX=-1          # 麦克风设备索引（-1=默认）
AUTO_VOICE_TRIGGER=false             # true=说话自动录音
VOICE_TRIGGER_THRESHOLD=0.008
VOICE_SILENCE_THRESHOLD=0.004
VOICE_SILENCE_SECONDS=1.0

# ── Live2D ──
ENABLE_DESKTOP_UI=true
L2D_MODEL_PATH=338_casual-2023\model.json
L2D_WINDOW_WIDTH=360
L2D_WINDOW_HEIGHT=500

# ── 角色设定（优先级：角色卡 > 预设 > 世界书 > SYSTEM_PROMPT）──
ROLE_CARD_PATH=role_card.json
PRESET_JSON_PATH=梦鲸思客V3-0605.json
WORLD_BOOK_PATH=world_book_ave_mujica_2025.json
SYSTEM_PROMPT=在不违背角色卡与设定的前提下，请用自然口语化中文回复...

# ── 屏幕感知 ──
ENABLE_SCREEN_CONTEXT=true
SCREEN_VISION_API_KEY=sk-xxx         # 千问 DashScope
SCREEN_VISION_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
SCREEN_VISION_MODEL=qwen-vl-plus

# ── 记忆与主动话题 ──
MEMORY_TURNS=40
AUTO_TOPIC_ENABLED=true
AUTO_TOPIC_INTERVAL_SECONDS=50
```

### 双人格

对话中说出特定关键词，她会自动切换语气：

| 人格 | 触发词 | 风格 |
|---|---|---|
| 睦（默认） | 小睦、若叶睦、mutsumi、黄瓜 | 轻声、温柔、常用省略号…… |
| Mortis | 小莫、墨提斯、mortis、换莫 | 心直口快、小孩式直白、碎句重复 |

### 操作方式

| 操作 | 怎么做 |
|---|---|
| 文字输入 | 控制台输入 `t 你的话`，或桌面窗口底部输入栏 |
| 语音输入 | 手动模式下输入任意非 `t`/`q` 的文本触发录音 |
| 自动语音 | 设 `AUTO_VOICE_TRIGGER=true`，说话自动录 |
| 退出 | 手动模式输入 `q`，自动模式 `Ctrl+C` |

### 文件结构

```
src/
  app.py               # 主循环
  config.py            # 配置加载 + system prompt 合成
  personality.py       # 双人格逻辑
  llm_client.py        # LLM API 封装
  memory_manager.py    # 对话记忆管理
  tts_engine.py        # TTS 引擎
  audio_io.py          # 麦克风录音
  stt_faster_whisper.py / stt_vosk.py / stt_openai.py
  screen_capture.py    # 截屏
  screen_describer.py  # 视觉模型
  desktop_ui.py        # Live2D 桌面窗口
  launcher.py          # 图形化配置界面
  memory_ui.py         # 记忆管理面板

  bot/                 # QQ 机器人（可选扩展）
    qq_bot.py
    ws_handler.py
    onebot_parser.py
    trigger_detector.py
    message_handler.py
    reply_formatter.py
    rate_limiter.py
```

### 角色卡

桌面版使用 `role_card.json`（若叶睦，含 Mortis 双状态、与用户的亲密关系线）。角色卡为最高优先级设定，预设和世界书作为辅助参考。

世界书支持两种格式：纯文本 `{"content": "..."}` 和分段 `{"sections": [...]}`。

---

## QQ 群聊机器人（可选扩展）

将若叶睦放进 QQ 群，让她和群友聊天。

### 与桌面版的区别

- 使用独立角色卡 `role_card_bot.json`（群聊人设，无亲密关系线）
- 使用独立记忆文件 `runtime/bot_memory.json`（按群分组保存）
- 会持续旁听群聊：没触发 Bot 的消息也会进入每群的消息日志，回复/插话时带上最近上下文
- 支持群图片识别：图片会下载并直接传给支持视觉的主模型（如 deepseek-flash）
- 不依赖音频设备，纯文字交互
- 桌面版和 Bot 可以同时运行

### 前置准备

1. 下载 [NapCatQQ 一键包](https://github.com/NapNeko/NapCatQQ/releases/latest)（`NapCat.Shell.Windows.OneKey.zip`）
2. 解压，运行 `NapCatInstaller.exe`，等待自动安装完成
3. 进入生成的 `NapCat.XXXX.Shell` 目录，双击 `napcat.bat`
4. 浏览器打开 `http://127.0.0.1:6099/webui?token=napcat`（实际 token 见 `config/webui.json`）
5. 扫码登录 QQ（建议用小号）
6. 网络配置 → 新建 **WebSocket 客户端** → 地址 `ws://127.0.0.1:3001` → 启用

### 启动

```powershell
python run_bot.py
```

看到 `✓ NapCatQQ 已连接` 即成功。

### Bot 配置

```ini
# 连接
QQ_BOT_WS_URL=ws://127.0.0.1:3001

# 触发方式（可独立开关）
QQ_BOT_TRIGGER_MENTION=true        # @提及
QQ_BOT_TRIGGER_KEYWORD=true        # 消息中含角色名
QQ_BOT_TRIGGER_REPLY=true          # 有人回复 bot 的消息

# 自动回话（无需 @）
QQ_BOT_AUTO_REPLY_ENABLED=true
QQ_BOT_AUTO_REPLY_MODE=continuous  # chance=概率接话 / continuous=连续聊天
QQ_BOT_AUTO_REPLY_PROBABILITY=0.5  # 仅 chance 模式使用
QQ_BOT_AUTO_REPLY_COOLDOWN=5       # 同群两次自动接话最小间隔（秒）

# 自动插话
QQ_BOT_AUTO_CHIME_ENABLED=true
QQ_BOT_AUTO_CHIME_THRESHOLD=12     # 攒 N 条消息后考虑插话
QQ_BOT_AUTO_CHIME_PROBABILITY=0.2  # 命中概率

# 群聊上下文与记忆
QQ_BOT_GROUP_LOG_SIZE=40           # 每群保留的最近消息条数
QQ_BOT_CONTEXT_MESSAGES=15         # 回复时额外带给 LLM 的最近消息条数
QQ_BOT_MEMORY_SUMMARY_INTERVAL_SECONDS=600  # 每隔多久压缩一次群聊摘要
QQ_BOT_MEMORY_SUMMARY_MIN_MESSAGES=20       # 至少积累多少条新消息才摘要

# 群图片识别
QQ_BOT_IMAGE_ENABLED=true          # 识别群里发送的图片
QQ_BOT_IMAGE_MAX_COUNT=2           # 每条消息最多传给模型的图片数（1-4）

# 速率限制
QQ_BOT_GROUP_COOLDOWN=2.0          # 同群最小间隔（秒）
QQ_BOT_GLOBAL_RPM=30               # 全局每分钟最大 LLM 请求

# 人设（二选一）
QQ_BOT_ROLE_CARD_PATH=role_card_bot.json   # 角色卡
# QQ_BOT_SYSTEM_PROMPT=...                  # 或直接写，优先于角色卡

# 回复控制
QQ_BOT_MAX_REPLY_LENGTH=2000
MEMORY_TURNS=40
```

### 触发示意

| 场景 | 触发方式 |
|---|---|
| "@睦 今天过得怎么样" | @提及 |
| "若叶睦刚才说的有意思" | 关键词 |
| 回复 bot 的消息追问 | 回复链 |
| 没 @ 也没叫名字，话题适合接话 | 自动回话（continuous 模式每条都判断，不适合回 `[PASS]`） |
| 群聊攒够 12 条，概率命中 | 自动插话 |

---

## 常见问题

**角色总是提到同一种植物/话题**
已修复。角色卡中减少了单一话题的描述并添加了多样化指令。如仍出现，重启后生效。

**Mortis 说话太凶/太硬**
已调整 Mortis 说话风格为"小孩式直白"：碎句、重复、心直口快但不带恶意。

**桌面端屏幕感知不工作**
DeepSeek 不支持图像输入，需单独配置视觉模型。`.env` 中 `SCREEN_VISION_*` 使用了千问 DashScope。

**Bot 连接后立刻断开**
确认 NapCatQQ WebUI 中配置的是「WebSocket 客户端」而非服务器，地址 `ws://127.0.0.1:3001`。

**Bot 自动插话不触发**
查看控制台 `[插话]` 日志确认缓冲进度。可临时降低 `QQ_BOT_AUTO_CHIME_THRESHOLD` 测试。

**GPT-SoVITS 连接失败**
本地 API 未启动或端口被占。确认 GPT-SoVITS 已启动且 `GPT_SOVITS_URL` 正确。
