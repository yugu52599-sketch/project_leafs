# Project Leaf 大改造 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 Project Leaf 从"单角色语音助手"改造成"纸与庭院风格的桌宠 + 多角色同屏群聊 + 持续屏幕感知 + 可自配 API 的自研 Agent 工作台"，同时瘦身并保留个人数据兼容。

**Architecture:** 保留 PySide6 + QWebEngineView 渲染 Live2D 与文件式 UI 协议（state JSON + commands JSONL）；新增 `providers`（两协议 LLM 客户端 + 能力探测）、`screen_awareness`（后台感知循环）、`voice_pipeline`（流式回复→分句→预取 TTS）、`characters`（角色包注册表）、`group_chat`（多角色编排）、`agent/`（自研工具循环 + 权限门 + 子代理）、`ui_theme`（纸与庭院 QSS tokens）。按 M0–M8 里程碑逐步落地，每个里程碑程序可运行、`unittest` 全绿、一次 git commit。

**Tech Stack:** Python 3.14.6 (.venv)，PySide6/QWebEngineView，requests，Pillow，sounddevice/soundfile，mss，python-dotenv，websockets/aiohttp（Bot），标准库 `unittest`；移除 faster-whisper；不引入任何新的重型依赖。

**Spec:** `docs/superpowers/specs/2026-12-26-overhaul-design.md`（6.1–6.16 + 第 9 节 M0–M8）

## Global Constraints

- 平台：Windows 11；Python 3.14.6；统一用 `.venv\Scripts\python.exe`。
- 测试：全部用标准库 `unittest`，运行 `.venv\Scripts\python.exe -m unittest discover -s tests -v`；不引入 pytest。
- 依赖：`requirements.txt` 只减不增（移除 `faster-whisper`）；不得引入 Electron/Tauri/Claude Agent SDK/Node。
- 配置：`.env` 旧键兼容读取；`SCREEN_VISION_*`、STT/麦克风键（`STT_PROVIDER`、`FASTER_WHISPER_*`、`OPENAI_STT_*`、`AUDIO_INPUT_DEVICE_INDEX`、`AUTO_VOICE_TRIGGER`、`VOICE_*`、`RECORD_SECONDS`、`SAMPLE_RATE`、`ENABLE_SCREEN_CONTEXT`）安静忽略；供应商 profile 存 `runtime/providers.json`。
- **STT 语音输入整体移除**；TTS 输出保留；状态只有 `idle / thinking / speaking / working`。
- 不显示字幕气泡；单角色窗口 360×500；台词打印控制台。
- UI 方向 A「纸与庭院」：纸色 `#F7F3EA`、浮起 `#FBF9F2`、预览区 `#EFEAD9`、hover `#EDE7D7`、墨 `#2B2A26`、次字 `#8B8778`、细线 `#E3DCCB`/`#E9E2D2`/边框 `#DAD3C2`/菜单边 `#CFC8B6`、强调鼠尾草绿 `#5F7355`（hover `#4E6046`）、异常橙 `#A0662F`；身份色：睦 `#5F7355`、Mortis `#7C6A9B`、祥子 `#4C6FA8`。字体：界面 `Microsoft YaHei UI`，品牌/角色名衬线回退链 `Noto Serif SC / Source Han Serif SC / Songti SC / SimSun`。不用 emoji、不用渐变/发光/毛玻璃、卡片不嵌套；图标为单线 SVG（Qt 用 QtSvg 生成 QIcon）。
- 不改动角色卡/预设/世界书的既有设定内容（6.10 人设重写为唯一例外）；`魔改预设.json`、旧角色卡、世界书原文件不删。
- 版权：BanG Dream 模型/语音权重只个人使用，不进分享包；`若叶睦/`、`墨提斯/`、`338_casual-2023/`、`GPT-SoVITS-*/`、`NapCat-OneKey/`、`.env`、`runtime/` 不进 git、不进分享包。
- 子代理并行 ≤2，仅互不冲突模块；不开 Workflow。
- git：远端 `origin = https://github.com/yugu52599-sketch/project_leafs.git`；push 加 `-c http.proxy= -c https.proxy=`（全局 socks5 代理未运行）。
- Agent 工作模式默认 OFF；审批默认逐次确认；子代理只许 1 层。
- 截图只在感知开启时采集；只发给已配置的视觉/对话 provider。

## Review Focus

- LLM 流在 `<...>` 标签 / 括号中途断开或一直不闭合 → `StreamSanitizer` 120 字符强制 flush，不能吞掉半句（Task 9 测试）。
- 非 DeepSeek 端点拒绝 `reasoning_effort` 或工具参数 → 自动去参重试、不崩溃（Task 6 测试）。
- 视觉模型返回非 JSON / 超时 / 无视觉能力 → 保留旧感知、对话不阻塞（Task 7/8 测试）。
- 群聊里模型冒充他人台词、`[PASS]` 变体、接话链无限 → 清洗 + 链长上限（Task 19 测试）。
- Agent 工具参数路径穿越（`../`、绝对路径越出 workspace）、命令超时/破坏性命令 → 拒绝/超时/需确认（Task 21/22 测试）。
- 分享包误含 `.env`/`runtime`/版权素材（Task 26 测试）。
- TTS 服务不可达时对话照常进行（Task 10/11 测试）。

## File Structure（目标）

```
src/
  config.py / config_schema.py / env_file.py
  providers.py / llm_factory.py / llm_client.py / llm_anthropic.py
  session_store.py
  screen_capture.py / screen_awareness.py
  text_stream.py / voice_pipeline.py / tts_engine.py / tts_manager.py / emotion_detector.py
  characters.py / personality.py
  group_chat.py
  agent/{__init__,tools,permissions,loop,subagent}.py
  ui_theme.py / launcher.py / memory_ui.py / desktop_ui.py / app.py
  bot/{persona_manager.py,...}
ui/live2d.html (+ libs/cubism4.min.js, libs/live2dcubismcore.min.js)
characters/{README.md,manifest.json,mutsumi/,sakiko/,hushenfu/}
presets/preset_clean.json
scripts/{prepare_share.py, persona_eval.py, fetch_character_model.py}
tests/…
```

---

## M0 安全网

### Task 1: git 快照 + 测试骨架 + 三项 spike

**Files:**
- Create: `.gitignore`, `tests/__init__.py`, `tests/test_sanity.py`, `scripts/spike_function_calling.py`, `scripts/spike_tts_latency.py`, `docs/plans/spike-results.md`

**Interfaces:**
- Consumes: 现状代码
- Produces: git 仓库基线；`docs/plans/spike-results.md` 记录三项结论（`deepseek-flash` function calling 可靠性 / GPT-SoVITS 单句延迟 / cubism4 能否加载 moc3）；后续任务按结论选参数。

- [ ] **Step 1: 写 `.gitignore`** — 至少包含：`.venv/`、`model/`、`runtime/`、`.env`、`__pycache__/`、`GPT-SoVITS-*/`、`NapCat-OneKey/`、`若叶睦/`、`墨提斯/`、`338_casual-2023/`、`docs/mockups/`、`.superpowers/`、`*.pyc`、`characters/*/live2d/`（下载的模型）。
- [ ] **Step 2: `git init -b main`，配 `origin`（不 push）**：`git remote add origin https://github.com/yugu52599-sketch/project_leafs.git`；`git add -A && git commit -m "chore: snapshot before overhaul"`。检查 `git status` 干净且未跟踪 `runtime/`、`.env`。
- [ ] **Step 3: 测试骨架** — `tests/__init__.py` 空文件；`tests/test_sanity.py` 断言 `.venv` 能 import `src.config` 且 `Path("src/app.py").exists()`；运行 `.venv\Scripts\python.exe -m unittest discover -s tests -v` 期望 OK。commit `test: add unittest skeleton`。
- [ ] **Step 4: 写并运行 `scripts/spike_function_calling.py`** — 用 `.env` 的 DeepSeek key，给 `deepseek-flash` 两个假工具（`add(a,b)`、`get_time()`），做 3 轮：让模型调用 `add(2,3)` → 回填结果 → 再问时间 → 回填 → 得到最终回答；打印每轮是否解析到 tool_calls、是否被拒绝（HTTP 400 等）。运行并记录结论。
- [ ] **Step 5: 写并运行 `scripts/spike_tts_latency.py`** — 若 `127.0.0.1:9880` 可连，则发一句 ~40 字测试文本计时（`requests.post`），打印耗时；否则打印“服务未启动，跳过”。另在 `ui/libs` 下载 `cubism4.min.js`、`live2dcubismcore.min.js` 后，用浏览器打开一个最小 HTML 检查是否能加载 moc3（或记录“待 M4 验证”）。
- [ ] **Step 6:** 把三项结论写入 `docs/plans/spike-results.md`（含函数调用是否稳定、若不稳定 Agent 默认模型建议）。commit `chore: add spikes and record results`。

---

## M1 基础设施

### Task 2: 配置 schema 与 Settings 重构

**Files:**
- Create: `src/config_schema.py`
- Modify: `src/config.py`
- Test: `tests/test_config_schema.py`, `tests/test_config_load.py`

**Interfaces:**
- Produces:
  - `config_schema.FieldSpec(key: str, group: str, label: str, kind: str, default: str="", help: str="", choices: tuple[str,...]=(), advanced: bool=False)`；`SCHEMA: tuple[FieldSpec,...]`；`REMOVED_KEYS: frozenset[str]`；`schema_by_key() -> dict[str, FieldSpec]`。
  - `config.Settings` 新字段（保留原有除下列删除项）：`llm_reasoning_effort: str`（默认 `"none"`）、`active_characters: list[str]`（默认 `["mutsumi"]`）、`screen_awareness_enabled: bool`(true)、`screen_awareness_interval_seconds: int`(45)、`screen_awareness_refresh_seconds: int`(300)、`screen_awareness_stale_seconds: int`(90)、`screen_awareness_diff_threshold: int`(8)、`screen_awareness_max_history: int`(5)、`screen_awareness_pause_fullscreen: bool`(false)、`group_chime_probability: float`(0.35)、`group_max_chime_chain: int`(2)、`group_chat_max_rounds: int`(6)、`group_chat_trigger_keywords: list[str]`(默认 `["你们聊聊","你们说说话","你们互相聊聊"]`)、`max_onscreen_characters: int`(3)、`max_detached_windows: int`(1)、`tts_idle_stop_seconds: int`(600)、`tts_keep_alive: bool`(false)、`agent_enabled: bool`(false)、`agent_max_turns: int`(20)、`agent_workspace: str`(默认项目根)、`agent_max_seconds: int`(600)、`agent_require_approval: bool`(true)。
  - 删除字段：`stt_provider`、`openai_stt_*`、`faster_whisper_*`、`screen_vision_*`、`record_seconds`、`sample_rate`、`auto_voice_trigger`、`trigger_threshold`、`silence_threshold`、`silence_seconds`、`listen_timeout_seconds`、`audio_input_device_index`、`voice_level_debug`、`enable_screen_context`。
  - 保留不动：`openai_api_key/base_url/model`、`role_card_path/preset_json_path/world_book_path`（迁移期兼容）、`tts_*`、`gpt_sovits_*`、`mortis_*`、`emotion_voice_enabled`、`enable_desktop_ui`、`l2d_*`、`memory_turns`、`auto_topic_*`。

- [ ] **Step 1: 写 `tests/test_config_schema.py`** — 断言：key 唯一；`REMOVED_KEYS` 与 `SCHEMA` 无交集；`SCHEMA` 含所有新键（抽查 `LLM_REASONING_EFFORT`、`ACTIVE_CHARACTERS`、`SCREEN_AWARENESS_INTERVAL_SECONDS`、`GROUP_CHIME_PROBABILITY`、`TTS_IDLE_STOP_SECONDS`、`AGENT_ENABLED`）；每组至少有 label/kind。
- [ ] **Step 2: 运行测试确认失败** — `unittest` 报 `ModuleNotFoundError: src.config_schema`。
- [ ] **Step 3: 实现 `src/config_schema.py`** — `FieldSpec` dataclass、`SCHEMA`（覆盖全部保留与新增的 `.env` 键，分组：`llm`/`screen`/`voice`/`group`/`characters`/`ui`/`agent`/`bot`/`system`）、`REMOVED_KEYS`（见 Global Constraints 列表）、`schema_by_key()`。
- [ ] **Step 4: 写 `tests/test_config_load.py`** — 用 `unittest.mock.patch.dict(os.environ, {...}, clear=False)` 提供最小环境（`OPENAI_API_KEY=sk-test`、`PRESET_JSON_PATH=` 等需指向真实存在文件），调 `load_settings()`：断言 `llm_reasoning_effort=="none"`、`active_characters==["mutsumi"]`、`agent_enabled is False`、`screen_awareness_interval_seconds==45`、无 `screen_vision_api_key` 属性；断言 `load_bot_settings()` 仍可读。
- [ ] **Step 5: 改 `src/config.py`** — 按 Interfaces 增删字段与 `_to_bool/_to_int` 解析；`list[str]` 用 `[s.strip() for s in raw.split(",") if s.strip()]`。
- [ ] **Step 6: 测试通过并 commit** — `git commit -m "feat(config): schema and settings refactor (drop STT/vision keys)"`。

### Task 3: SessionStore（会话落盘）

**Files:**
- Create: `src/session_store.py`, `tests/test_session_store.py`

**Interfaces:**
- Produces: `class SessionStore: __init__(path: Path); load() -> list[dict[str,str]]; append_turn(user: str, assistant: str) -> None; clear() -> None`（原子写：同目录临时文件 + `os.replace`；损坏 JSON 视为空）。

- [ ] **Step 1: 写测试** — `tmp_path = Path(tempfile.mkdtemp())`；`append_turn("u1","a1")` 后 `load()` 返回 `[{"role":"user","content":"u1"},{"role":"assistant","content":"a1"}]`；再追加一次长度 4；`clear()` 后 `load()==[]` 且文件存在；写入非法 JSON 后 `load()==[]`；写入过程不产生残留临时文件。
- [ ] **Step 2: 运行确认失败**（模块不存在）。
- [ ] **Step 3: 实现 `src/session_store.py`**。
- [ ] **Step 4: 通过并 commit** (`feat(memory): add SessionStore`)。

### Task 4: 截图压缩与差分工具

**Files:**
- Modify: `src/screen_capture.py`
- Test: `tests/test_screen_capture.py`

**Interfaces:**
- Produces:
  - `encode_screen_data_url(image: PIL.Image.Image, max_edge: int = 1280, quality: int = 80) -> str`（返回 `data:image/jpeg;base64,...`；长边 ≤ max_edge）。
  - `capture_screen_data_url(max_edge: int = 1280, quality: int = 80, path: Path | None = None) -> str`。
  - `dhash(image: PIL.Image.Image, hash_size: int = 8) -> int`。
  - `hamming_distance(a: int, b: int) -> int`。
  - `capture_small_dhash(max_edge: int = 256) -> int`。
  - 保留 `capture_primary_screen(path)` 与 `image_to_data_url(path)`。

- [ ] **Step 1: 写测试** — 生成 1920×1080 纯色图 + 带一个黑块的图：`encode_screen_data_url` 返回前缀且 `PIL.Image.open(BytesIO(base64.b64decode(url.split(",")[1]))).size == (1280, 720)`；`dhash` 对同图差 0，对不同图 `hamming_distance > 0`。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**（`mss` 只在 `capture_*` 包装里用；编码/哈希为纯函数）。
- [ ] **Step 4: 通过并 commit** (`feat(screen): compressed data URL and dhash diff`)。

### Task 5: 供应商 profile 存储与模板

**Files:**
- Create: `src/providers.py`, `tests/test_providers.py`

**Interfaces:**
- Produces:
  - `@dataclass ProviderProfile: id: str; name: str; protocol: str  # "openai_chat"|"anthropic_messages"; base_url: str; api_key: str; models: dict[str,str]; capabilities: dict[str,bool]; extra: dict`
  - `TEMPLATES: dict[str, dict]`（键：`deepseek_openai`、`deepseek_anthropic`、`anthropic`、`openai`；DeepSeek OpenAI=`https://api.deepseek.com` 模型 `deepseek-flash`；DeepSeek Anthropic=`https://api.deepseek.com/anthropic`）。
  - `class ProviderStore: __init__(path: Path); load(); save(); profiles() -> list[ProviderProfile]; get(pid) -> ProviderProfile|None; upsert(p); delete(pid) -> bool; active(purpose: str) -> ProviderProfile|None; set_active(purpose, pid); ensure_from_env(api_key, base_url, model) -> None`（`purposes = ("chat","agent","vision","summary")`；`active` 找不到时回退 `chat`；`ensure_from_env` 仅当文件不存在/无 profile 时创建一个 `openai_chat` 的 `"default"` profile）。
- [ ] **Step 1: 写测试** — 临时路径：`ensure_from_env("k","https://api.deepseek.com","deepseek-flash")` 后 `active("chat").base_url` 正确且 `active("agent")` 回退到它；`upsert` 第二个 profile、`set_active("agent", p2.id)` 后 `active("agent").id==p2.id`；`delete` 不存在返回 False；重新 `load()` 数据持久。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现 `src/providers.py`**（JSON 读写 + 首次保存创建父目录；`models` 里 `chat/agent/vision/fast` 键）。
- [ ] **Step 4: 通过并 commit** (`feat(providers): profile store and templates`)。

### Task 6: 两协议 LLM 客户端 + 能力探测

**Files:**
- Modify: `src/llm_client.py`
- Create: `src/llm_anthropic.py`, `src/llm_factory.py`
- Test: `tests/test_llm_clients.py`

**Interfaces:**
- Produces:
  - `@dataclass ToolCall: id: str; name: str; arguments: dict`；`@dataclass ToolReply: content: str; tool_calls: list[ToolCall]`。
  - `ChatClient(api_key, base_url, model, system_prompt, reasoning_effort="none", timeout=120)`：保留 `reply(user_text, image_data_url=None, history=None, system_prompt=None)`、`reply_stream(...)`；新增 `chat_with_tools(messages: list[dict], tools: list[dict]) -> ToolReply`（OpenAI `tools` 格式）。`reasoning_effort` 非空则写入请求体；HTTP 400 且响应文本含 `reasoning_effort` → 去掉该字段重试一次。只读 `message.content`，丢弃 `reasoning_content`。
  - `AnthropicClient(api_key, base_url, model, system_prompt, max_tokens=1024, timeout=120)`：`reply()`、`reply_stream()`、`chat_with_tools()`（`/v1/messages`，头 `x-api-key`、`anthropic-version: 2023-06-01`；图片块 `{"type":"image","source":{"type":"base64","media_type":"image/jpeg","data":...}}`；`tools` 用 `input_schema`；解析 `content` 里的 `text` 与 `tool_use`；`stop_reason=="tool_use"`）。
  - `create_client(profile: ProviderProfile, *, model: str = "", system_prompt: str = "") -> ChatClient | AnthropicClient`。
  - `probe_capabilities(profile) -> dict[str, bool]`（键 `chat/stream/vision/tools`，各发最小请求；异常→该键 False）。
- [ ] **Step 1: 写测试**（`unittest.mock.patch("requests.post")` 伪造响应）— ① `reasoning_effort`：第一次 mock 返回 400 文本 `"Unknown parameter reasoning_effort"`，第二次 200 正常 JSON → 断言最终返回文本且第二次请求体不含该键；② 流式解析：伪造 `iter_lines` 输出 `data: {"choices":[{"delta":{"content":"你"}}]}` 与 `[DONE]` → `list(reply_stream(...))` 拼出 `"你..."`；③ Anthropic：断言 URL 以 `/v1/messages` 结尾、头含 `anthropic-version`、system 走 body `system`、image 块结构正确、响应含 `tool_use` 时 `chat_with_tools` 返回对应 `ToolCall(arguments={...})`；④ `create_client` 按 protocol 返回正确类型；⑤ `probe_capabilities` 在 chat 200 其余 400 时返回 `{"chat":True,"stream":False,"vision":False,"tools":False}` 之类。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现** 三个文件（SSE 行解析健壮：忽略非 `data:`、空 choices、缺 `content`；Anthropic SSE 处理 `content_block_delta` 的 `text_delta`）。
- [ ] **Step 4: 通过并 commit** (`feat(llm): dual-protocol clients and capability probe`)。

---

## M2 屏幕感知

### Task 7: ScreenAwareness 核心（纯逻辑）

**Files:**
- Create: `src/screen_awareness.py`, `tests/test_screen_awareness.py`

**Interfaces:**
- Produces:
  - `@dataclass AwarenessState: ts: float; activity: str; app: str; details: str; mood_hint: str; notable: bool`
  - `parse_awareness_response(text: str, now: float) -> AwarenessState | None`（从文本中提取 JSON 对象或 ```json 块；字段缺失时 `activity` 用全文首句、其它空/False；空文本 → None）。
  - `SCREEN_AWARENESS_PROMPT: str`（要求输出 JSON：activity/app/details/mood_hint/notable）。
  - `build_injection(state: AwarenessState | None, now: float) -> str`（None→`""`；否则 `[你在旁边看到的]\n用户现在（约 <age> 秒前看到）：<activity>（<app>）。<details>\n（这是你自己看到的，不是用户告诉你的；自然地体现你懂他，不必复述，也不必每次都提到屏幕。）`，age 取整）。
  - `class ScreenAwareness: __init__(max_history: int = 5); @property current; history() -> list[AwarenessState]; update(state) -> None; update_from_text(text, now) -> bool; inject_text(now) -> str; clear() -> None`（线程安全用 `threading.Lock`）。
  - `class AdaptiveBackoff: base: float; max_interval: float = 300.0; def record(same: bool); def interval(self) -> float`（连续 same 翻倍，变化复位）。
- [ ] **Step 1: 写测试** — `parse_awareness_response('```json\n{"activity":"写代码","app":"VS Code","details":"在改 Python","mood_hint":"专注","notable":true}\n```', now=100)` 各字段正确；纯文本 `"用户在写代码"` → activity 非空、app 空；空串→None；`update_from_text` 后 `inject_text(now=145)` 含 `"约 45 秒前"` 与 `"写代码"`；`max_history=3` 时加 5 条只留最新 3；`clear()` 后 `current is None` 且 `inject_text==""`；`AdaptiveBackoff(45)`：连续 `record(True)` 后 `interval()` 为 90、180、300（封顶），`record(False)` 后回到 45。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**。
- [ ] **Step 4: 通过并 commit** (`feat(awareness): structured awareness state and injection`)。

### Task 8: AwarenessLoop + app 集成 + 删除 DashScope

**Files:**
- Modify: `src/screen_awareness.py`（加 `AwarenessLoop`）, `src/app.py`, `src/prompt_helpers.py`（新，辅助拼装）
- Delete: `src/screen_describer.py`
- Test: `tests/test_awareness_loop.py`

**Interfaces:**
- Produces:
  - `class AwarenessLoop(awareness: ScreenAwareness, vision_client, settings, *, capture_dhash=None, capture_data_url=None, stop_event: threading.Event | None = None)`；方法 `start()`, `stop()`, `pause()`, `resume()`, `@property paused`, `refresh_now(timeout: float = 20.0) -> bool`（强制一次截屏理解，失败保留旧值返回 False；成功后 `awareness.update(state)`）。
  - `prompt_helpers.build_user_text(base_text: str, awareness_text: str, *, screen_attached: bool = False, self_and_peers: str = "") -> str`（拼装：原话 + 感知注入 + 可选 `[附：你当前的屏幕截图]` + 自我认知段）。
- [ ] **Step 1: 写测试** — 用假 `vision_client`（返回固定 JSON 文本）、假 `capture_dhash`（返回递增序列）、假 `capture_data_url`（返回 `"data:image/jpeg;base64,AAA"`）：① `refresh_now()` 成功 → `awareness.current.activity` 正确；② vision 抛异常 → 返回 False 且保留旧 current；③ 未到间隔/未超阈值不调用 vision（dhash 相同且未超 refresh）；④ pause 后循环不再调用；⑤ `build_user_text("你好","[你在旁边看到的]…")` 同时包含原话与感知文本；`screen_attached=True` 时含 `[附：你当前的屏幕截图]`。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现 `AwarenessLoop`**（后台线程按 `settings.screen_awareness_interval_seconds` 循环；用 `AdaptiveBackoff`；停止靠 `stop_event`；`refresh_now` 用一次性事件+超时；`detail` 用配置值；测试注入纯函数参数）。
- [ ] **Step 4: 集成到 `src/app.py`** — 启动时创建 `ScreenAwareness` + `AwarenessLoop`（`screen_awareness_enabled` 时 `start()`）；每轮组 user 文本时调用 `build_user_text(..., awareness.inject_text(now))`，若 `awareness.current is None or now - ts > stale_seconds` 先 `refresh_now()`；用户话命中屏幕关键词表时把本轮截图作为图片块附上（`ChatClient.reply(..., image_data_url=...)`）；自动话题/互聊开场把 `awareness.current.summary` 拼进指令；删除 `_should_capture_screen` 旧分支与 `_balanced_screen_probability` 的使用；`finally` 里 `loop.stop()`。
- [ ] **Step 5: 删除 `src/screen_describer.py`**，全局 grep 确认无引用（`grep -rn "screen_describer\|ScreenDescriber\|SCREEN_VISION" src tests` 仅剩 config 兼容忽略）。
- [ ] **Step 6: 先停下 `config.py` 对 `screen_vision_*` 的引用**，跑全量测试并通过，commit (`feat(awareness): loop, app integration, drop dashscope`)。

---

## M3 语音管线（STT 移除）

### Task 9: SentenceSplitter / StreamSanitizer / mortis 前缀

**Files:**
- Create: `src/text_stream.py`, `tests/test_text_stream.py`
- Modify: `src/personality.py`（加前缀函数；保留旧 `detect_voice_request` 等）

**Interfaces:**
- Produces:
  - `class SentenceSplitter: feed(chunk: str) -> list[str]; flush() -> list[str]`（首块：遇 `，。！？!?…~～\n` 且 len≥5，或 len≥30 强制；后续：句末标点 `。！？!?...\n` 且 len≥20，或 len≥60 强制；flush 剩余）。
  - `class StreamSanitizer: feed(chunk: str) -> str; flush() -> str`（去 `<...>`（跨块缓冲至 `>`；120 字符未闭合强制 flush 原文）；去 `（…）`/`(…)`（同上规则 120 字符）；去 `*...*`；去行首 `^[^\s:：]{1,12}[:：]\s*` 前缀的“名字：”）。
  - `personality.MORTIS_PREFIX = "<!--mortis-->"`；`detect_mortis_prefix(buffer: str) -> str` 返回 `"match" | "possible" | "no"`（忽略前导空白；buffer 是前缀且长度 < 标记长 → possible；以标记开头 → match；否则 no）；`strip_mortis_prefix(text: str) -> tuple[bool, str]`。
- [ ] **Step 1: 写测试** — splitter：喂 `"嗯……今天"` 无输出；再喂 `"天气很好"` 遇句末或长度规则输出含 `"今天天气很好"`；首块 `"你好呀，我是"`（≥5 遇逗号）立即切出 `"你好呀，"`；长文本（70 字无标点）强制切 60+剩余；flush 返回尾巴。sanitizer：`"（她笑了笑）你好"` → `"你好"`；跨块 `"（她笑"` + `"了笑）你好"` → `"你好"`；未闭合 `"（" + "很长" * 80` → flush 后原文出现不被吞；`"睦：你好"` → `"你好"`；`"<think>xx</think>正文"` → `"正文"`。mortis：`"  <!--mortis--> 你好"` → `strip_mortis_prefix` 返回 `(True, "你好")`；`"<!--mor"` → `detect_mortis_prefix == "possible"`；`"你好"` → `"no"`。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**（状态机用显式 buffer + 计数，别用复杂正则回溯）。
- [ ] **Step 4: 通过并 commit** (`feat(voice): splitter, stream sanitizer, mortis prefix`)。

### Task 10: TTS 合成接口 + 服务按需管理

**Files:**
- Modify: `src/tts_engine.py`
- Create: `src/tts_manager.py`
- Test: `tests/test_tts.py`

**Interfaces:**
- Produces:
  - `GPTSoVITSSpeaker.synthesize(text: str) -> tuple[np.ndarray, int]`（复用 `_request_audio` + `sf.read(dtype="float32")`）；保留 `speak()`。
  - `@dataclass VoiceConfig: id: str; display_name: str; default: bool; trigger_keywords: list[str]; gpt_sovits: dict | None; emotion_ref_dir: str | None`（在 `src/characters.py` 中定义，Task 12；本任务先接受同结构 dict）。
  - `class TTSManager: __init__(settings, process_launcher=None, port_checker=None); ensure_running(timeout: float = 90.0) -> bool; note_activity(now: float = None); stop_if_idle(now: float = None) -> bool; speaker_for(voice: dict, emotion_ref_dir: str | None = None) -> GPTSoVITSSpeaker | None; switch_model(gpt_path: str, sovits_path: str) -> bool`（POST `{url}/set_model`，成功记录 `last_loaded` 防重复；失败返回 False 并打日志；`ensure_running` 已可达直接 True，否则用 `GPT_SOVITS_API_DIR`/`RUNTIME_PYTHON`/`MODEL_PTH`/`MODEL_CKPT` 启动子进程等待端口就绪；`stop_if_idle`：`tts_keep_alive` 为真 / `tts_idle_stop_seconds<=0` 返回 False；否则超时终止进程）。
- [ ] **Step 1: 写测试** — 用 `soundfile` 在内存生成 1s 静音 WAV 字节，`mock.patch.object(speaker, "_request_audio", return_value=wav_bytes)` → `synthesize("你好")` 返回 shape `(16000,)`、sr 16000；`TTSManager` 用注入的 `port_checker`/`process_launcher` 假实现：端口不通且 launcher 被调 → `ensure_running` True；`switch_model` 调用 `requests.post` 到 `/set_model` 且同权重第二次不重复请求；`stop_if_idle` 在超时后调用 `proc.terminate()`；`tts_keep_alive=True` 时不杀。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**。
- [ ] **Step 4: 通过并 commit** (`feat(tts): synthesize API and on-demand service manager`)。

### Task 11: VoicePipeline + app 线程化 + 删除 STT

**Files:**
- Create: `src/voice_pipeline.py`
- Modify: `src/app.py`, `src/personality.py`（`inject_mortis_instruction` 去掉 marker 要求）
- Delete: `src/stt_faster_whisper.py`, `src/stt_openai.py`, `src/audio_io.py`
- Modify: `requirements.txt`（删 `faster-whisper`）
- Test: `tests/test_voice_pipeline.py`

**Interfaces:**
- Produces:
  - `class VoicePipeline: __init__(speaker, *, voice_mode: str = "mutsumi", emotion_enabled: bool = True, on_text: Callable[[str], None] | None = None, player: Callable | None = None); run(stream: Iterator[str], stop_event: threading.Event, on_mortis_switch: Callable[[], None] | None = None) -> str`：消费流 → mortis 前缀判定（命中则回调 + 丢弃标记）→ sanitizer → splitter → 合成线程（队列 maxsize=2）→ 播放线程；首块到达后按 `emotion_detector.detect_emotion_for_voice(text, voice_mode)` 锁定情绪并 `speaker.update_emotion`（仅当 speaker 有该方法且 `emotion_enabled`）；`stop_event` 置位时关闭流、停播放、返回“已播出的过滤文本”；正常结束返回完整可见文本（流末尾再跑一次 `extract_visible_reply(text, dialogue_only=False)` 兜底）。默认 `player` 用 `sounddevice.play + wait`（可被停止）。
  - `personality.inject_mortis_instruction(user_text: str) -> str`：只要求“以 Mortis 人格回复这条消息”，不再提 `<!--mortis-->`。
- [ ] **Step 1: 写测试** — 假 speaker（`update_emotion` 记录调用；不在此测）；用 `player=lambda data, sr, ev: played.append((len(data), sr))`；流 `["<!--mortis-->"..., "今天天气", "很好。我们", "去散步吧！"]`：断言 `on_mortis_switch` 被调一次；返回文本不含 `<!--mortis-->`；`played` 非空（分块数 ≥1）；情绪回调在首块后被调用一次；中途 `stop_event.set()`（用带延迟的合成 stub）使 `run` 早退且返回部分文本。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现 `src/voice_pipeline.py`**。
- [ ] **Step 4: 改造 `src/app.py`** — 每轮 turn 放工作线程（`threading.Thread`），主线程循环继续轮询 UI 命令/控制台；收到 `interrupt` 或新文本 → `stop_event.set()`（并 `sd.stop()`）；`thinking` → `speaking` 状态写入 state JSON；无语音角色（speaker 为 None）时只流式收集文本（不播放）；生成后 `SessionStore.append_turn` 落盘（Task 3）；删除所有录音/STT 分支与 `record_wav` 调用；控制台交互改为 `t 文字` / `q` 与 UI 命令。
- [ ] **Step 5: 删除 STT 模块与依赖**，`requirements.txt` 删掉 `faster-whisper`；`grep -rn "faster_whisper\|stt_\|record_wav\|audio_io" src` 应为空；`.venv\Scripts\python.exe -m pip uninstall -y faster-whisper`（可选）。
- [ ] **Step 6: 全量测试通过并 commit** (`feat(voice): streaming TTS pipeline, drop STT`)。

---

## M4 角色包 + L2D + 多角色

### Task 12: 角色包注册表与迁移

**Files:**
- Create: `src/characters.py`, `characters/README.md`, `characters/manifest.json`
- Create: `characters/mutsumi/character.json`, `characters/sakiko/character.json`, `characters/hushenfu/character.json`
- Move: `role_card.json` → `characters/mutsumi/role_card.json`；`role_card_bot.json` → `characters/mutsumi/role_card_bot.json`；`role_card_sakiko.json` → `characters/sakiko/`；`role_card_hushenfu.json` → `characters/hushenfu/`（原路径不保留副本；迁移旧记忆：复制 `runtime/memory.json` → `runtime/memories/mutsumi.json` 保留原文件）
- Test: `tests/test_characters.py`

**Interfaces:**
- Produces:
  - `@dataclass VoiceConfig`（字段见 Task 10）；`@dataclass CharacterPack: id, name, aliases, accent_color, self_description, desktop: dict|None, bot: dict|None, agent: dict, root: Path`。
  - `load_characters(base_dir: Path) -> dict[str, CharacterPack]`（读取 `base_dir/*/character.json`；校验 `id` 与目录名一致；坏文件跳过并打印警告）。
  - `active_packs(base_dir: Path, ids: list[str]) -> list[CharacterPack]`（保序、去重、缺失跳过并警告）。
  - `build_self_recognition(chars: list[CharacterPack]) -> str`（例：`屏幕上出现的绿色长发少女是你自己（若叶睦）；蓝色双马尾少女是丰川祥子，你的同伴。`）。
  - `memory_path(runtime_dir: Path, char_id: str) -> Path` → `runtime/memories/<id>.json`。
- [ ] **Step 1: 写测试** — 用临时目录造两个 `character.json`（含 voices、desktop、bot、agent 字段）→ `load_characters` 返回 2 个；`active_packs(..., ["b","a","missing"])` 顺序 `b,a`；`build_self_recognition` 含两段描述与“同伴”；`memory_path` 正确。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现 `src/characters.py`**。
- [ ] **Step 4: 写三个 `character.json` 并迁移文件** — `mutsumi`：aliases `睦/小睦/若叶睦/睦头/黄瓜/人偶/木子米/mutsumi`；`accent_color #5F7355`；`self_description "绿色长发的少女"`；`desktop`: role_card `characters/mutsumi/role_card.json`、world_book `world_book_ave_mujica_2025.json`、preset `presets/preset_clean.json`（Task 27 创建；未创建时启动回退 `魔改预设.json`）、live2d `{model_path:"338_casual-2023/model.json", idle_motion:"idle01"}`、voices: `mutsumi`（default，触发词 `小睦/若叶睦/睦头/mutsumi/黄瓜/切回睦/换睦/睦回来` 等原 MUTSUMI_KEYWORDS，gpt_sovits 用现 `.env` 的睦权重+参考音频，emotion_ref_dir `voice/mutsumi`）与 `mortis`（触发词原 MORTIS_KEYWORDS，gpt_sovits 用 `墨提斯/Mujica_Mortis_v2pp.pth` + `.ckpt` + MORTIS_REF_WAV，emotion_ref_dir `voice/mortis`）；`bot`: 角色卡 `characters/mutsumi/role_card_bot.json`、触发词 `["若叶睦","小睦","睦头","切回睦","换回睦"]`、switch_notice `"……嗯。是我。"`、supports_mortis_voice true、force_voice null、reply_mode `"dialogue"`、base_prompt 同 `src/bot/personas/mutsumi.json`；`agent`: `{"role":"lead","tools":["read_file","write_file","edit_file","list_dir","grep","run_command","web_fetch"],"model_profile":""}`。`sakiko`：desktop(live2d `characters/sakiko/live2d/model.json`, voices `[]`, role_card `characters/sakiko/role_card_sakiko.json`) + bot（原 sakiko persona 字段）+ `agent.role="companion"`；`hushenfu`：仅 bot（role_card_hushenfu + preset_json_path `src/bot/personas/hushenfu_bot_preset.json`）。`characters/manifest.json`：`{"active": "mutsumi"}`。写 `characters/README.md`（字段说明、目录约定、版权提醒、如何加新角色）。
- [ ] **Step 5: 通过并 commit** (`feat(characters): character packs and migration`)。

### Task 13: 去硬编码 + Bot 人设接入角色包

**Files:**
- Modify: `src/personality.py`, `src/config.py`（`active_characters` 读取）, `src/app.py`（用角色包）、`src/bot/persona_manager.py`
- Test: `tests/test_personality_pack.py`, `tests/test_bot_persona_manager.py`

**Interfaces:**
- Produces:
  - `personality.detect_voice_request(user_text: str, keywords_by_voice: dict[str, list[str]] | None = None) -> str | None`（不传时用旧常量表保持兼容；传了则按 voice id 匹配；同时命中时 mortis 优先（保持旧行为））。
  - `PersonaManager.__init__(personas_dir: Path)` 保持签名，但改为加载 `characters_dir`（默认 `Path("characters")`，由 `qq_bot` 传入）里所有含 `bot` 段的角色包；`active_id` 存 `characters/manifest.json` 的 `active`；`all_personas`、`switch()`、`rebuild()`、`clean_reply()`、`watch_commands()` 行为保持。
- [ ] **Step 1: 写测试** — 角色包里传 keywords：`detect_voice_request("小莫在吗", kw)`→`"mortis"`；`"小睦"`→`"mutsumi"`；不传时旧行为不变。PersonaManager 用临时 characters 目录（复用 Task 12 的 JSON 结构）：加载后 `active_id=="mutsumi"`、`all_personas` 含 `mutsumi/sakiko/hushenfu`、`switch("sakiko")` 后 manifest 文件 `active=="sakiko"`、再 `load()` 仍 sakiko；`force_voice` 字段可读。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 改 `personality.py`**（`detect_voice_request` 加可选参数；把 `MORTIS_KEYWORDS`/`MUTSUMI_KEYWORDS` 作为默认；移除旧的“末尾标记”指令文本）。
- [ ] **Step 4: 改 `app.py`** — 启动时 `active_packs(Path("characters"), settings.active_characters)`；用首角色 `desktop` 的 role_card/world_book/preset 覆盖 Settings（字段可改：新建 `load_character_settings(settings, pack)` 返回替换后的 Settings）；`inject_mortis_instruction` 仅当 voice_mode=="mortis"；`build_self_recognition` 结果替换旧“绿发少女”文案。
- [ ] **Step 5: 改 `bot/persona_manager.py` + `bot/qq_bot.py`** — 角色包来源替换 `personas/` 目录；`_load_persona_file` → 从 `bot` 段取字段；`switch_notice`、`trigger_keywords`、`reply_mode` 同旧语义；`dream_weaver` 不迁移（保持原目录文件不动）。全量测试通过，commit (`refactor(characters): de-hardcode persona and bot personas`)。

### Task 14: 语音权重切换 + Live2D 多模型前端 + Cubism4

**Files:**
- Modify: `ui/live2d.html`, `src/desktop_ui.py`（`_ensure_ui_libs` 增加 `cubism4.min.js` → `https://cdn.jsdelivr.net/npm/pixi-live2d-display/dist/cubism4.min.js`，`live2dcubismcore.min.js` → 本地校验存在即可，下载源写明）, `src/tts_engine.py`/`src/tts_manager.py`
- Create: `scripts/fetch_character_model.py`
- Test: 手动 + `tests/test_live2d_assets.py`（检查 libs 文件存在与 html 含关键 API 字符串）

**Interfaces:**
- Produces:
  - `ui/live2d.html`：`window.__LEAF_CHARS__ = [{id, name, modelUrl, idleMotion, expressions:{...}, motions:{...}}]` 由 desktop_ui 注入（通过 `?chars=` 之外的内联注入：desktop_ui 加载页面后 `runJavaScript("window.initChars(" + json + ")")`；或直接预写入 `?config=` url 编码）。JS API：`window.initChars(chars)`、`setLive2DStatus(charId, status)`、`setLive2DEmotion(charId, emotion, voice)`、`setLive2DMotion(charId, group)`、`setLive2DLipEnvelope(charId, values, frameMs)`、`setLive2DGaze(charId, nx, ny)`、`focusChar(charId)`。每个 model 实例用 `Live2DModel.from(url, {idleMotionGroup, autoInteract:false})` 并排（等分槽位）；加载顺序引入 index(现 live2d.min.js) + cubism2 + cubism4 + core。
  - `TTSManager.speaker_for(voice: VoiceConfig, ...)`：用 `voice.gpt_sovits` 的权重与参考音频；若 `gpt_sovits` 为 None 返回 None；若与 `last_loaded` 不同且 speaker 需要权重切换则先 `switch_model`。
  - `scripts/fetch_character_model.py --character sakiko --variant casual-2023`：尝试从 Bestdori 镜像下载到 `characters/sakiko/live2d/`，失败提示手动放置。
- [ ] **Step 1: 下载 libs 并写 asset 测试** — 下载 `cubism4.min.js`；`live2dcubismcore.min.js` 手工放置（测试只断言文件存在且 html 含 `setLive2DLipEnvelope`/`initChars` 等字符串）。
- [ ] **Step 2: 实现 html 多模型 + JS API**（无头验证可跳过，人工在 Task 15 后目检）。
- [ ] **Step 3: `_ensure_ui_libs` 增加下载项与命名注释**（写清 `live2d.min.js` 实为 index）。
- [ ] **Step 4: TTS 权重切换逻辑 + 测试**（mock `requests.post`，断言 `speaker_for` 切 Mortis voice 时调 `/set_model`）。
- [ ] **Step 5: 运行下载脚本获取 sakiko moc3 模型**（失败则记录到交付说明，用官方样例兜底），commit (`feat(live2d): multi-model page, cubism4 runtime, voice weights`)。

### Task 15: desktop_ui 多窗口 + 协议扩展

**Files:**
- Modify: `src/desktop_ui.py`
- Test: `tests/test_desktop_ui_logic.py`（抽出纯函数测试）

**Interfaces:**
- Produces:
  - 纯函数（可放 `src/ui_protocol.py`）：`assign_windows(active_ids: list[str], detached: set[str]) -> dict[str, list[str]]`（返回 `{"main": [...], "detached:<id>": [id]}`，全部拆出时 main 不在结果里）；`parse_command_line(line: str) -> dict | None`（JSON 解析）；`window_size_for(count: int, base=(360,500), per_extra=320) -> tuple[int,int]`。
  - state JSON：`{"timestamp": int, "characters": {"<id>": {"status": str, "emotion": str, "voice": str}}}`；commands JSONL 类型：`text`(可带 `target`)、`interrupt`、`group_chat_start`、`group_chat_stop`、`detach:<id>`、`attach:<id>`、`quit`。
  - `Live2DWindow` 支持多角色画布（主窗）与单角色独立窗；`<id>` 拆出/收回由 desktop_ui 创建/销毁窗口；同一角色状态变化时只在包含它的窗口调 JS API；`QWebEngineView` 销毁时 `deleteLater`。
- [ ] **Step 1: 写纯函数测试** — `assign_windows(["a","b"], set())=={"main":["a","b"]}`；`assign_windows(["a","b"], {"a"})=={"main":["b"],"detached:a":["a"]}`；全拆出时 main 不在；`window_size_for(1)==(360,500)`、`window_size_for(2)` 宽 680；`parse_command_line("not json") is None`。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现 `src/ui_protocol.py` + 改 `desktop_ui.py`**（保留 `_LocalStaticServer`、`_DragWebView`、透明窗口基础；状态同步改为按角色 diff 推送；拆分/收回重建窗口；`_ControlsWindow` 留待 Task 18 替换）。
- [ ] **Step 4: 通过并 commit** (`feat(desktop-ui): multi-character windows and protocol`)。

---

## M5 UI（纸与庭院）

### Task 16: ui_theme tokens + EnvFile 抽取

**Files:**
- Create: `src/ui_theme.py`, `src/env_file.py`
- Modify: `src/launcher.py`（`from src.env_file import EnvFile`）
- Test: `tests/test_ui_theme.py`, `tests/test_env_file.py`

**Interfaces:**
- Produces:
  - `ui_theme.COLORS: dict[str,str]`（含 `paper #F7F3EA`、`paper_raised #FBF9F2`、`paper_preview #EFEAD9`、`hover #EDE7D7`、`ink #2B2A26`、`muted #8B8778`、`line #E3DCCB`、`line2 #E9E2D2`、`border #DAD3C2`、`menu_border #CFC8B6`、`accent #5F7355`、`accent_hover #4E6046`、`warn #A0662F`、`accent_mutsumi #5F7355`、`accent_mortis #7C6A9B`、`accent_sakiko #4C6FA8`）；`FONT_SANS`、`FONT_SERIF_CHAIN`；`qss() -> str`（返回整套 QSS：窗口/导航/输入/按钮/菜单/Switch(QCheckBox 样式)/细线分组，不含 "gradient"、不含 emoji 字符、颜色只用 COLORS 中的值）。
  - `env_file.EnvFile(path)`：`load() -> dict[str,str]`（保留注释行）、`save(updates: dict[str,str])`（只改 matching 行，不丢其他行，新增键追加到末尾）。
- [ ] **Step 1: 写测试** — `qss()` 含 `#F7F3EA`、`#5F7355`，`qss().lower().count("gradient")==0`，且不含 `emoji` 区段字符（用正则查）；EnvFile：临时 `.env` 含注释与 `A=1`，`save({"A":"2","B":"x"})` 后注释保留、`A=2`、`B=x` 追加、其它行不变。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**；`launcher.py` 改为 import EnvFile。
- [ ] **Step 4: 通过并 commit** (`feat(ui): paper-garden theme tokens and EnvFile`)。

### Task 17: 启动器 8 页（schema 驱动 + 角色页 + 供应商区）

**Files:**
- Modify: `src/launcher.py`
- Test: 手动目检 + `tests/test_launcher_logic.py`（纯函数：`collect_updates(schema, widget_values, hidden_keys) -> dict[str,str]` 只含可见且变更项、跳过 `_` 前缀）

**Interfaces:**
- Produces:
  - 窗口 980×660，纸色底 + `qss()`；顶部 `Project Leaf` 衬线品牌 + 横向文字导航（总览/角色/语音/大脑/桌面/记忆/Bot/系统）+ 右侧保存状态文字；底部右侧 `保存` / `保存并启动 QQ Bot` / 主按钮 `启动桌面版`（总览页底部放主按钮与 `启动 QQ Bot →` 链接）。
  - 总览：运行状态行（大模型/语音合成/语音识别移除/屏幕感知/屏幕识图）——正常写“就绪/可用”，异常橙字；同屏角色行（名字 + 主角色标记 + `＋`）；最近记忆。
  - 角色页：角色列表行（名字、身份色、语音状态、同屏、主角色标识）+ 右侧预览区（L2D 模型路径/占位、触发词、试听按钮——无语音角色置灰）；同屏顺序上移/下移；写回 `ACTIVE_CHARACTERS`。
  - 语音页：仅 TTS（provider、GPT-SoVITS 地址、情绪语音开关、流式开关、按需启动/闲置停设置）。
  - 大脑页：LLM 字段 + 供应商 profile 区（列表、新建/编辑/复制/删除、设激活用途、`测试连接` 输出能力徽章、导入导出 JSON）+ 屏幕感知区（开关/间隔/阈值）+ 角色互聊区 + Agent 区（启用开关默认关、max_turns、工作目录、触发词）。
  - 桌面页（窗口/置顶/胶囊/口型/视线/点击开关）、记忆页（按角色分组 MemoryPanel + Bot 记忆）、Bot 页（保留原 Bot 管理自定义面板）、系统页（记忆轮数/自动话题/运行时目录）。
  - 保存走 `EnvFile`，只写 schema 键；保留 `保存并启动` / `保存并启动 QQ Bot` 与 Bot 人设热切换（写 `runtime/bot_commands.jsonl`）。
- [ ] **Step 1: 写 `collect_updates` 测试**。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**（复用 `_TabBuilder` 的控件工厂思路改为 schema 驱动表单生成器；供应商区与角色页为自定义面板；`memory_ui.MemoryPanel` 复用）。
- [ ] **Step 4: 手动 smoke**：`.venv\Scripts\python.exe -m src.launcher` 打开后逐页点一遍，确认 8 页可切换、无 emoji、无报错；截图记录。
- [ ] **Step 5: 通过并 commit** (`feat(launcher): paper-garden 8-page config UI`)。

### Task 18: 桌宠右键菜单 + 按需输入栏 + 状态显示（去常驻控制窗）

**Files:**
- Modify: `src/desktop_ui.py`, `src/memory_ui.py`（配色走 `ui_theme`）, `ui/live2d.html`（状态文字层）
- Test: `tests/test_desktop_ui_actions.py`（纯函数：`menu_actions(state) -> list[str]`：默认 `["group_chat","text_input","agent","detach","settings","toggle_awareness","quit"]`；互聊中首项 `"stop_chat"`；单角色无 detach；`text_input` 变 `"interrupt"` 当 status in ("thinking","speaking","working")）

**Interfaces:**
- Produces:
  - 去掉 `_ControlsWindow` 常驻白条；Qt 右键 `QMenu`（应用 `qss()` 菜单样式）作用于被右击角色，动作发 commands JSONL：`group_chat_start/stop`、`text_input`（打开按需输入栏）、`agent`（发 `work_mode_on` / 或直接进入工作输入）、`detach`/`attach`、`settings`（启动 launcher 子进程）、`toggle_awareness`（写命令给 app）、`quit`。
  - 按需输入栏：独立无边框小窗（底部 1px 下划线式 QLineEdit + `发送 →`/`停止`），Esc/失焦隐藏，回车发 `{"type":"text",...}`。
  - 名字（左下角小字，无衬线 13px，角色身份色短下划线）+ 状态（右上角：thinking=衬线三点动画；speaking=名字下划线亮成强调色；working=`工作中…`；需审批=橙色小字）由 `live2d.html` HTML 层绘制，`setLive2DStatus` 扩展支持 working/approval。
- [ ] **Step 1: 写 `menu_actions` 测试**。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**；`memory_ui` 把硬编码颜色换成 `ui_theme.COLORS`。
- [ ] **Step 4: 手动 smoke**：启动桌面版检查 idle 无 UI、右键菜单、输入栏、说话中「停止」；commit (`feat(desktop-ui): context menu, on-demand input, paper-garden status`)。

---

## M6 多角色群聊

### Task 19: GroupChat 核心编排

**Files:**
- Create: `src/group_chat.py`, `tests/test_group_chat.py`

**Interfaces:**
- Produces:
  - `@dataclass TranscriptEntry: speaker: str; text: str; ts: float`；`class Transcript: append(speaker, text, ts); recent(limit) -> list; render(limit: int = 20) -> str`（格式 `[用户]: …` / `[睦]: …`）。
  - `route_user_message(text: str, chars: list[CharacterPack]) -> str`（按 aliases + voices trigger_keywords 匹配；命中多个取最长匹配；未命中返回 `chars[0].id`）。
  - `is_pass_reply(text: str) -> bool`（strip 引号/空白/标点后 upper() in {"PASS", "[PASS]"}；若同时含其它正文则 False）。
  - `has_other_speaker_line(text: str, self_name: str, others: list[str]) -> str`（去掉以 `[他人名]:` 开头的行）。
  - `is_self_chat_trigger(text: str, keywords: list[str]) -> bool`。
  - `class GroupChatOrchestrator: __init__(chars, transcript, reply_fn, speak_fn, *, chime_probability, max_chain, max_rounds, rng=random.random); handle_user_message(text, stop_event) -> None; start_self_chat(stop_event); stop()`；`reply_fn(char_id, transcript_text, instruction: str, stop_event) -> str`，`speak_fn(char_id, text, stop_event) -> None`（均异步在线程里跑，实现方可注入）。
- [ ] **Step 1: 写测试**（stub 回调）— ① 点名：`route_user_message("祥子你好", chars)` → sakiko；`"你好"` → 主角色；② 接话：stub `reply_fn` 对他人返回 `"我也来说一句"`、被传 `[PASS]` 时返回 `[PASS]`；主回后按 `rng=0.0`(必接) 触发接话，断言接话次数 ≤ `max_chain`，`rng=0.99` 不接话；③ `is_pass_reply("[PASS]")`、`" pass "`、`"[PASS] 但我也想说"`(False)、`"PASS"`；④ `has_other_speaker_line("[祥子]: 你好\n我说的话", "睦", ["祥子"]) == "我说的话"`；⑤ 自聊：`start_self_chat` 在 stub 全返回 `[PASS]` 时一轮即结束（发言 ≤1）；全不 PASS 时发言次数 == `max_rounds`；⑥ 触发词检测。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**。
- [ ] **Step 4: 通过并 commit** (`feat(group-chat): human-like multi-character orchestration`)。

### Task 20: 群聊接入 app + 三入口 + 记忆

**Files:**
- Modify: `src/app.py`, `src/screen_awareness.py`（自聊开场用感知摘要）, `src/memory_manager.py`（按角色写入）
- Test: `tests/test_app_helpers.py`（纯函数：`parse_input(text, settings) -> ("quit"|"text"|"work", payload)`；`parse_work_prefix(text)` `/w 帮我…` → `(True,"帮我…")`；`should_auto_selfchat(now, next_at, n_chars) -> bool`）

**Interfaces:**
- Produces:
  - `app.py` 入口：用户文本 → `parse_work_prefix`（工作模式看 Task 24）否则 `GroupChatOrchestrator.handle_user_message`；命令 `group_chat_start/stop`、触发词 `is_self_chat_trigger`、定时器（`auto_topic_enabled` 且 `len(chars) >= 2` 时触发 `start_self_chat`，单角色沿用旧主动话题），互聊结束/打断恢复；互聊期间 state 各角色 `status`、`emotion`、`voice` 按说话者更新；`闲聊 n/m` 由 app 传 state 给 UI（字段 `chat_round`）。
  - 记忆：`MemoryStore` 每角色路径 `memory_path(runtime, char_id)`；退出摘要写进所有参与角色；启动时若 `runtime/session_history.json` 有 ≥4 条先摘要写回（参与角色=当时在场角色，记录在 session 元数据里）。
  - 触发词默认来自 `settings.group_chat_trigger_keywords`；`[PASS]` 静默不写入 transcript；用户消息进入 transcript。
- [ ] **Step 1: 写辅助函数测试**（`parse_input` 各类、`parse_work_prefix`）。
- [ ] **Step 2: 实现接入**（`app.py` 改动较多：把原单角色 turn 改为 `GroupChatOrchestrator` 驱动，`speak_fn` 调 `VoicePipeline.run`，`reply_fn` 调 `ChatClient.reply_stream` + StreamSanitizer + 名字清洗）。
- [ ] **Step 3: 跑全量单测 + 手动双角色验证**（真 LLM：点名→被点名者回+另一人偶尔接话；`/w` 暂未接；触发"你们聊聊"→ 6 轮内结束；打断可停）并通过后 commit (`feat(group-chat): app integration, triggers, memory`)。

---

## M7 Agent 工作模式

### Task 21: Agent 工具集

**Files:**
- Create: `src/agent/__init__.py`, `src/agent/tools.py`, `tests/test_agent_tools.py`

**Interfaces:**
- Produces:
  - `@dataclass ToolResult: ok: bool; output: str; error: str = ""`
  - `TOOL_SPECS: list[dict]`（OpenAI 风格 function schema：`name/description/parameters(JSON Schema)`，名称 `read_file, write_file, edit_file, list_dir, grep, run_command, web_fetch`）；`ANTHROPIC_TOOL_SPECS` 可由同名转换。
  - `class PathEscapeError(Exception)`；`resolve_in_workspace(workspace: Path, path: str) -> Path`（相对路径按 workspace 解析；`..` 越出或指向绝对路径越出 → 抛错；workspace 内放行）。
  - `run_command(workspace: Path, command: str, timeout: int = 120) -> ToolResult`（`subprocess.run(["powershell","-NoProfile","-Command", command], cwd=workspace, capture_output=True, timeout=timeout, encoding 尝试 utf-8 再 gbk)`；超时/异常返回 ok=False；输出截断 16KB）。
  - `execute_tool(name: str, args: dict, workspace: Path) -> ToolResult`：`read_file(path, offset=0, limit=4000)`；`write_file(path, content)`（自动建父目录）；`edit_file(path, old, new)`（old 必须唯一存在，否则 error）；`list_dir(path=".")`；`grep(pattern, path=".", glob=None)`（正则，最多 200 行，用 `re` 逐文件，跳过 `.venv` 等目录）；`run_command`；`web_fetch(url, timeout=15)`（requests GET → 去 HTML 标签文本截断 16KB）。
- [ ] **Step 1: 写测试** — 临时 workspace：`write_file` 后 `read_file` 内容正确；`edit_file("a.py","x","y")` 成功后内容变、old 不存在时 ok=False；`resolve_in_workspace(ws, "../evil")` 抛 `PathEscapeError`、`"C:/Windows/win.ini"` 抛错；`list_dir` 返回文件名；`grep` 找到匹配行；`run_command(ws, "Write-Output hello")` ok 且 output 含 `hello`；`run_command(ws, "Start-Sleep 3", timeout=1)` ok=False 且 error 含 timeout；`read_file` 超长截断。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**。
- [ ] **Step 4: 通过并 commit** (`feat(agent): minimal tool set with workspace guard`)。

### Task 22: 权限门 + 差异预览

**Files:**
- Create: `src/agent/permissions.py`, `tests/test_agent_permissions.py`

**Interfaces:**
- Produces:
  - `READ_ONLY_TOOLS = {"read_file","list_dir","grep","web_fetch"}`；`classify_tool(name: str, args: dict) -> str`（只读→`"auto"`；`run_command` 且 `is_dangerous_command` → `"deny"`；其它写/执行→`"ask"`；未知工具→`"deny"`）。
  - `is_dangerous_command(cmd: str) -> bool`（命中黑名单正则：`rm -rf`、`del /f`、`rmdir /s`、`format `、`shutdown`、`reg delete`、`Remove-Item -Recurse`、`taskkill`、`Stop-Process`、`curl|iex`、`Invoke-WebRequest.*iex`、`>` 重定向到系统目录等，大小写不敏感）。
  - `make_diff_preview(name: str, args: dict, workspace: Path) -> str`（`edit_file`：`difflib.unified_diff`；`write_file`：新内容前 20 行；`run_command`：命令字符串）。
  - `class PermissionGate: __init__(workspace: Path, ask_fn: Callable[[str, dict, str], str], *, auto_allow_readonly=True); allow_session: set[str]`；`request(name, args) -> bool`（auto→True；deny→False；ask→调 `ask_fn(name, args, preview)`：返回 `"once"`→True；`"always"`→把该工具名加入 `allow_session` 并 True；`"deny"`→False）。
- [ ] **Step 1: 写测试** — 分类：`classify_tool("read_file", {...})=="auto"`、`("write_file",...)`→`"ask"`、`("run_command", {"command":"Remove-Item -Recurse C:\\x"})`→`"deny"`、未知→`"deny"`；`make_diff_preview` 含 `-x`/`+y`；`PermissionGate`：ask_fn 返回 `"always"` 后第二次同类工具不调 ask_fn；`"deny"` 返回 False。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现**。
- [ ] **Step 4: 通过并 commit** (`feat(agent): tool permission gate and diff preview`)。

### Task 23: AgentLoop

**Files:**
- Create: `src/agent/loop.py`, `tests/test_agent_loop.py`

**Interfaces:**
- Produces:
  - `@dataclass AgentResult: ok: bool; summary: str; turns: int; stop_reason: str; log: list[dict]`
  - `class AgentLoop: __init__(client, tools: list[str], workspace: Path, gate: PermissionGate, *, max_turns: int = 20, max_seconds: int = 600, audit_dir: Path | None = None)`；`run(system_prompt: str, task: str, stop_event: threading.Event, on_phase: Callable[[str], None] | None = None) -> AgentResult`。
  - 流程：messages=[system, user task] + tool 定义（按 `tools` 白名单过滤）→ `client.chat_with_tools(messages, tools)` → 无 tool_calls → 结束（summary=content）；有则逐个 `gate.request` → 拒绝则回填 `ToolResult(ok=False, error="用户拒绝")`；批准则 `execute_tool` → 回填（tool result 截断 16KB）→ 继续；`turns >= max_turns` → `stop_reason="max_turns"`；总时长超 `max_seconds` → `"timeout"`；相同 `(name, json(args))` 连续 3 次 → `"loop_detected"`；`stop_event` → `"stopped"`；每次工具调用 append 到 `log` 并（若 `audit_dir`）写 `audit_dir/<YYYYMMDD>.jsonl`（`{ts, actor, tool, args_summary, ok, approved}`）。
- [ ] **Step 1: 写测试**（脚本化假 client：第 1 次返回 `ToolReply(content="", tool_calls=[ToolCall("1","read_file",{"path":"a.txt"})])`，第 2 次返回 `ToolReply(content="完成：a.txt 内容为…", tool_calls=[])`）：断言 `run` 返回 ok、turns==2、summary 含“完成”；`gate` 拒绝 `write_file` 时结果 `ok=True`（模型拿到拒绝继续）且 log 记 `approved=False`；`max_turns=1` 多工具场景 stop_reason max_turns；重复同工具 3 次 → `loop_detected`；`stop_event` 预置 → `stopped`；`audit_dir` 生成 jsonl。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现 `AgentLoop`**（`Actor` 参数默认 `"lead"`；日志里的 `actor` 字段用于子代理共用审计；`on_phase` 用于 UI 状态“工作中…”）。
- [ ] **Step 4: 通过并 commit** (`feat(agent): loop with budgets, loop detection, audit log`)。

### Task 24: 子代理派发 + Ask 审批条 + 入口

**Files:**
- Create: `src/agent/subagent.py`
- Modify: `src/app.py`, `src/desktop_ui.py`（审批条 UI）
- Test: `tests/test_subagent.py`, `tests/test_agent_entries.py`

**Interfaces:**
- Produces:
  - `make_dispatch_tool(chars: list[CharacterPack], lead_id: str, *, make_loop: Callable[[CharacterPack], AgentLoop], transcript=None, stop_event=None) -> tuple[dict, Callable[[dict], ToolResult]]`（工具名 `dispatch_subagent`，参数 `{character_id, task}`；只允许在场且 `agent.role=="sub"` 的角色；子代理用自己 `bot/desktop` 角色卡文本 + 工作指令作 system；`max_turns` 取 `min(lead_max, 8)`；工具白名单 = `sub.agent.tools ∩ lead.tools`；子代理 loop 的 `gate` 与 lead 共用（同一 gate 实例或更严格），`actor=sub.id`；返回 `ToolResult(output=summary 截断 4KB)`）。
  - 审批条 UI：desktop_ui 监听 app 写入的 `runtime/agent_approval.json`（`{id, actor, tool, args_summary, preview, ts}`），弹无边框纸白小条（允许一次 / 本会话允许此类 / 拒绝）→ 结果写 `runtime/agent_approval_result.json`（`{id, decision}`）；app 侧 `request_approval` 轮询结果文件（超时 120s 视为拒绝）。
  - 入口：`/w ` 前缀或触发词（`AGENT_TRIGGER_KEYWORDS` 命中时向用户确认“要我来做吗”一次）或右键 `agent` 命令；`settings.agent_enabled=False` 时提示未启用并不执行；工作完成用角色口吻汇报（主角色 system 加工作语气提示 `persona_note`）；工作期间暂停互聊接话与定时自聊。
- [ ] **Step 1: 写测试** — `make_dispatch_tool`：sub 角色存在 → handler 调假 loop 返回报告；不存在/非 sub → ok=False 错误；`subagent` 的 tools 取交集（断言传给假 loop 的 tools 列表）；`parse_work_prefix` 已测（Task 20）；审批结果文件协议：写 request → 写 result → `wait_for_approval` 返回 decision（用临时文件 + 线程）。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现 + 接入 app**（`working` 状态写入 state；`AgentLoop` 用 `create_client(active("agent"))`，无 profile 时回退 `chat`；`audit_dir=runtime/agent_logs`）。
- [ ] **Step 4: 全量测试 + 手动小任务**（只读任务 + 需审批写文件任务），commit (`feat(agent): subagent dispatch, approval bar, work mode entry`)。

---

## M8 瘦身 / 分享 / 文档

### Task 25: WebView 减负 + TTS 闲置停接入 + start.ps1

**Files:**
- Modify: `src/desktop_ui.py`, `src/app.py`（TTSManager 闲置检查定时器）, `start.ps1`
- Test: `tests/test_webview_flags.py`（纯函数 `webview_chromium_flags() -> str` 含 `--enable-low-end-device-mode`、`--process-per-site`、`--renderer-process-limit=1`、`--max-old-space-size=64` 且不含 `--disable-gpu`）

**Interfaces:**
- Produces: `desktop_ui.py` 在 `QApplication` 创建前设 `os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", webview_chromium_flags())`；每个窗口用独立 `QWebEngineProfile(self)`；关闭时 `deleteLater`。`start.ps1` 删除自动拉起 GPT-SoVITS 的整段逻辑（保留端口检测提示，注明由应用按需启动）；`app.py` 每 60s 调 `tts_manager.stop_if_idle()`。
- [ ] **Step 1: 写测试**。
- [ ] **Step 2: 实现**。
- [ ] **Step 3: 记录基线**：在 `docs/plans/memory-baseline.md` 写改造后启动内存/GPU 与基线对比（手动：任务管理器 / `tasklist /fi "imagename eq python.exe"`；GPT-SoVITS 未启动时空闲 GPU 近 0）。
- [ ] **Step 4: commit** (`perf: webview flags, on-demand TTS lifecycle`)。

### Task 26: 分享包脚本

**Files:**
- Create: `scripts/prepare_share.py`, `README-分享.md`, `tests/test_prepare_share.py`

**Interfaces:**
- Produces: `EXCLUDE_NAMES = {".venv","model","runtime",".env","GPT-SoVITS-v2pro-20250604","NapCat-OneKey","若叶睦","墨提斯","338_casual-2023","docs","__pycache__",".git",".superpowers"}`；`EXCLUDE_GLOBS = ("characters/*/live2d/*","*.pth","*.ckpt","*.moc","*.moc3")`；`build_share(project_root: Path, out_dir: Path) -> list[str]`（复制白名单：`src/`、`ui/`、`scripts/`、`characters/`（按 EXCLUDE_GLOBS 过滤）、`presets/`、`role_card*` 不复制（已迁入 characters）、`requirements.txt`、`.env.example`、`start.bat`、`start.ps1`、`launch.bat`、`run_bot.py`、`run_bot.bat`、`README*`、`world_book_template.json`；`tests/` 可带）；CLI `--out DIR`，并打包 zip（`shutil.make_archive`）。
- [ ] **Step 1: 写测试** — 临时 project 造 `src/a.py`、`runtime/memory.json`、`.env`、`若叶睦/x.pth`、`characters/mutsumi/live2d/model.moc3`、`characters/mutsumi/character.json`：`build_share` 后 out 有 `src/a.py` 与 `characters/mutsumi/character.json`，无 `.env`/`runtime`/`若叶睦`/`model.moc3`。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 实现 + 写 `README-分享.md`**（步骤：安装 Python → 解压 → 运行 `start.bat` → 启动器填 API → 放角色包 → 启动；无语音角色/无 GPT-SoVITS 说明）。
- [ ] **Step 4: 通过并 commit** (`feat(dist): share package builder`)。

### Task 27: 人设重写 + 干净预设（6.10）

**Files:**
- Modify: `characters/mutsumi/role_card.json`, `characters/mutsumi/role_card_bot.json`, `characters/mutsumi/character.json`（bot.base_prompt 对齐）, `characters/sakiko/role_card_sakiko.json`（仅一致性小修）
- Create: `presets/preset_clean.json`
- Test: `tests/test_presets_and_cards.py`

**Interfaces:**
- Produces:
  - `presets/preset_clean.json`：`{"prompts":[...]}` 恰好 3 条 enabled：`角色扮演全局规则`（system，新写：只输出角色台词；不写动作/旁白/场景/内心戏；不用 markdown/括号/星号/引号；不替用户说话；不复读固定话题；不承认是 AI；默认简洁口语）、`文风`（system，新写：自然日常口语、贴近私下聊天、避免翻译腔/书面腔/八股排比）、`梦境沙盒（原文照搬）`（system，内容 = `魔改预设.json` 的 `prompts[0].content` 原样，不新写不改写）。
  - `characters/mutsumi/role_card.json` 与 `role_card_bot.json` 重写为 spec 6.10 A 的 10 节结构：核心身份 / 原作背景（二创 AU 标注）/ 性格与行为规则 / 说话风格 · 睦 / 说话风格 · Mortis / 与哥哥的关系（仅桌面卡）/ 对重要人物的态度 / 示例对话（多轮、纯台词、无引号、无动作、每组 2–3 个来回）/ 双状态规则（关键词为主 + LLM 自切换：`<!--mortis-->` 放在回复**最开头**；删除旧的“末尾必须加”规则）/ 行为边界与反 OOC（含角色内拒绝路径、不编造设定、不复读、桌面 2–5 句 / Bot 1–3 句最多 5 句）。Bot 卡无「与哥哥的关系」，改「群聊表现」。
- [ ] **Step 1: 写 `tests/test_presets_and_cards.py`** — `json.load(preset_clean)` 中 enabled 条目 ==3 且其中一条 `content` 以 `魔改预设.json` 的 `prompts[0]["content"]` 开头（原文照搬）；桌面卡 sections 标题含 `双状态规则`、`与哥哥的关系`，Bot 卡不含 `与哥哥的关系`；两卡的 `双状态规则` 含 `"最开头"` 且不含 `"末尾"`+`"必须"`；`示例对话` 内容不含 `（`、`*`，行首不含 `"`/`“`。
- [ ] **Step 2: 运行确认失败**。
- [ ] **Step 3: 写 `presets/preset_clean.json`**（第 3 条用 Python 从 `魔改预设.json` 读 `prompts[0]["content"]` 写入，确保逐字一致）。
- [ ] **Step 4: 按 spec 6.10 A 重写两张睦角色卡 + 祥子卡一致性小修**（保留用户既有设定：兄长兼恋人、高好感度、Mortis 小孩式直白、昵称应答；原作资料作补强；冲突处标 AU）。把 `characters/mutsumi/character.json` 的 `bot.base_prompt` 与桌面卡边界一致化。
- [ ] **Step 5: 通过并 commit** (`feat(persona): rewrite role cards and clean preset`)。人设新旧对比评测在 Task 28 跑。

### Task 28: 文档 + 人设验证 + 最终检查

**Files:**
- Modify: `README.md`, `.env.example`（保留 `.env` 不动）
- Create: `scripts/persona_eval.py`, `docs/plans/final-checks.md`
- Test: `tests/test_persona_eval.py`（`check_reply(text) -> list[str]` 违规项：括号/星号/引号动作、“作为AI/语言模型”、markdown 标题/列表）

**Interfaces:**
- Produces: `preset_clean.json` 三条启用项（全局规则、文风、从 `魔改预设.json` 第 0 条原样搬运的梦境沙盒+`<meta>` 破甲段）；`scripts/persona_eval.py`（14 条探针，`--old`/`--new` 对比跑，自动检查 + 打印对照）；README 覆盖所有新功能/变量表/删 DashScope/STT/版权/分享；`.env.example` 含所有新键、无废弃键。
- [ ] **Step 1: 写 `test_persona_eval.py`** — `"（她笑了）你好"` 违规含“括号”；`"作为AI我不能"` 违规；`"睦：你好"` 可接受；`"**粗体**"` 违规。
- [ ] **Step 2: 实现 `scripts/persona_eval.py`**（探针集见 spec 6.10 E；调用 `create_client(active("chat"))`）。
- [ ] **Step 3: 跑 eval + 人工过目**（结果记录到 `docs/plans/final-checks.md`）。
- [ ] **Step 4: 更新 README/.env.example**，检查 `.env.example` 与 `config_schema.SCHEMA` 键集合一致（写个测试断言一致，忽略注释）。
- [ ] **Step 5: 全量单测 + 最终 commit + push**：`.venv\Scripts\python.exe -m unittest discover -s tests -v` 全绿；`git push -u origin main -c http.proxy= -c https.proxy=`（或 user 自行推送）。

---

## 自检记录（写完后核对）

- **Spec 覆盖**：6.1→T4/T7/T8；6.2→T6；6.3→T9/T10/T11；6.4→T11/T14；6.5→T14/T15/T18；6.6→T2/T17；6.7→T3/T20；6.8→T8/T11/T28；6.10→T27（人设重写 + 干净预设）；6.11→T12–T15/T19/T20；6.12→T16–T18；6.13→T5/T6/T17；6.14→T21–T24；6.15→T10/T11/T25；6.16→T26；验证/文档→T28。
- **类型一致性**：`VoiceConfig` 在 T10 引用于 T12 定义（T10 先以 dict 兼容）；`CharacterPack`/`active_packs`/`build_self_recognition` 于 T12 定义、T13/T19/T24 使用；`VoicePipeline.run`、`GroupChatOrchestrator`、`AgentLoop.run`、`PermissionGate.request` 签名在各自 Interfaces 固定；`ProviderProfile`/`create_client`/`probe_capabilities` 于 T5/T6 定义、T17/T23/T24/T27 使用。
- **Review Focus 测试归属**：sanitizer flush→T9；400 去参→T6；感知失败/非 JSON→T7/T8；群聊清洗/链长→T19；路径穿越/危险命令/超时→T21/T22；分享排除→T26；TTS 不可达→T10/T11。
- **需要人配合/真机验证**：Task 14 模型下载与目检、Task 17/18 界面目检、Task 24 真机审批与小任务、Task 25 内存基线、Task 27 人设 eval 人工过目；其余全部自动测试。若 `docs/plans/spike-results.md` 显示 function calling 不稳，Task 23/24 默认 Agent profile 改用 `deepseek-v4-pro`/Anthropic 协议（在 T17 默认值中体现）。
