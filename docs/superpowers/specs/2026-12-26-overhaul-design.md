# Project Leaf 大改造设计文档

日期：2026-12-26
状态：已定稿（用户已确认，含专业意见补充）
远端仓库：https://github.com/yugu52599-sketch/project_leafs （Private 空仓库；git 全局代理 socks5://127.0.0.1:7890 未运行，push 时用 `git -c http.proxy= -c https.proxy=` 直连）

## 1. 意图与为什么

- 项目闲置约两个月。桌面版「看屏幕」依赖的千问 DashScope 视觉 key 大概率已失效，而代码在描述失败时静默降级（`ScreenDescriber.describe` 出错返回空串），所以识图功能是**静默失效**的。
- 今天已实测：`.env` 里的 DeepSeek key 有效；`deepseek-flash` 原生支持图片输入（OpenAI 兼容 `image_url` 内容块）；`deepseek-flash` 是思考模型，返回带 `reasoning_content`，且接受 `reasoning_effort: "none"` 关闭思考（实测 0.56s → 0.35s，少 30 个 reasoning token）。
- 用户已选：**识图直传主模型**；**按「大改造」档位做整体优化**（参考现有开源项目）；**顺带开启情绪语音**；**不恢复梦境思客 Bot 人设**；**多角色同屏 + 群聊式互聊**；**UI 方向 A「纸与庭院」**；**API 供应商自由配置**；**自研 Agent 工作模式（主角色=主代理、其他角色=子代理）**；**瘦身（WebView 减负 + TTS 按需/闲置停）**；**移除 STT 语音输入**；**一次全做**；**小团体分享部署**。

成功标准：打开程序就能用；「看我在干嘛」由 deepseek-flash 直接看图回答；回复第一声更快；情绪语音生效；配置不再靠手写；角色们可以同屏共处、互相接话，也能当 Agent 帮忙干活（主/子角色协作）；空闲时占用低；不用的重代码（STT）和旧代码被清掉。

## 2. 目标 / 非目标 / 反目标

### 目标
1. 识图单一模型 + **持续屏幕感知**：截图压缩后直接发给 `deepseek-flash`，删除千问链路与 `SCREEN_VISION_*` 配置；后台智能心跳（默认 45s，画面变化才调模型）维护「用户在做什么」活动状态，每轮对话自然注入，定时话题用它开场（见 6.1）。
2. 低延迟语音输出：流式回复 → 分句 → 预取合成 → 顺序播放；可随时打断。**STT 语音输入整体移除**（用户决定：打字实测更好用）。
3. 情绪语音开启（`EMOTION_VOICE_ENABLED=true`），按回复情绪切换 16 段情绪参考音频，并联动 Live2D 表情。
4. 配置体系：声明式 schema 驱动启动器，`.env` 变量名 100% 向后兼容。
5. LLM 客户端支持流式、多图、思考开关（`LLM_REASONING_EFFORT`，默认 `none`，被拒时自动去掉重试）。
6. 记忆防丢失：每轮把会话 history 落盘，启动时补摘要。
7. Live2D 表情/动作联动（模型自带 19 个 expressions、约 60 个 motions，可用）。
8. 清理旧债 + 单元测试 + 文档更新。
9. 人设与提示词优化：重写睦/Mortis 角色卡（桌面 + Bot），新建干净预设（保留原有破甲/meta 段），双状态支持「关键词为主 + LLM 自切换」（见 6.10）。
10. Live2D 驱动升级：idle 循环、眨眼、表情/动作、口型同步、视线跟随、点击反应；升级 Cubism 3/4 运行时（兼容 `.moc3`）；下载一个新角色 moc3 模型验证（仅个人使用）（见 6.11 A）。
11. 多角色底座：`characters/<id>/character.json` 角色包（桌面 + Bot 统一、按角色独立记忆/语音/L2D/触发词）；多角色同屏（并排主窗口 + 可拆出独立窗口）；「人类式」群聊——点名者必答、其他角色听后自主选择是否接话；「她们聊聊」三入口（菜单/触发词/定时）；无语音角色先不出声（见 6.11 B–D）。
12. UI 重设计：方向 A「纸与庭院」——启动器分区行式布局 + 桌宠右键文字菜单 + 常态零常驻 UI（见 6.12）。
13. API 供应商自由配置（参考 cc-switch）：多 provider profile（协议 / Base URL / API Key / 模型映射）、测试连接、导入导出、按用途指派（对话 / Agent / 视觉 / 摘要）；支持 Anthropic Messages 与 OpenAI Chat 两种协议（可接 Claude、DeepSeek、OpenAI 及其他兼容端点）（见 6.13）。
14. 自研轻量 Agent 工作模式：工具调用循环 + 权限审批 + 主角色（lead）派子任务给在场子角色（sub），结果用角色口吻汇报（见 6.14）。
15. 瘦身：启动只加载桌宠与配置；TTS 服务按需启动、闲置自动停；WebView 减负 flags + 独立 profile；移除 STT 后不再加载 2.9GB 模型（见 6.15）。
16. 小团体分享部署：配置模板齐全、分享包不含个人数据与版权素材、附部署说明（见 6.16）。

### 非目标
- 不换技术栈：不引入 Electron/Web 前后端分离重写，不引入 VRM/3D，不做浏览器内推理。
- 不做供应商插件市场；但要做 cc-switch 式的多供应商 profile 管理与两种协议（Anthropic Messages / OpenAI Chat）。
- **Agent 后端只用自研轻量 loop**，不引入 Claude Agent SDK / Node 依赖。
- 不改动角色卡/预设/世界书的既有设定内容（6.10 的人设重写是用户指定的例外）；QQ Bot 核心逻辑不动（只共享客户端改进与角色包迁移）。
- 不再保留 DashScope 兜底（将来需要另提需求）；不再保留 STT 语音输入。
- 不打包 exe、不做安装器（小团体分享，见 6.16）。

### 反目标（即使能跑也算失败）
- 首声延迟比现在更长。
- 破坏既有 `.env` 键、用户数据（`runtime/memory.json`、`runtime/bot_memory.json`、角色卡）。
- 字幕气泡回归；窗口变大挡桌面；双人格触发词/行为改变。
- Agent 能绕过审批擅自写文件/执行命令；分享包里混入个人数据或版权素材。
- 引用/借鉴开源项目时引入不兼容许可证的代码（只借鉴思路，不复制 GPL 代码）。

## 3. 约束

- Windows 11，Python 3.14.6，`.venv` 已装：PySide6、sounddevice、soundfile、requests、dotenv、websockets、aiohttp、Pillow、mss（faster-whisper 随 STT 移除而卸载；`model/` 2.9GB 不再使用）。**没有 pytest** → 测试用标准库 `unittest`。
- DeepSeek 视觉限制：JPEG/PNG/GIF/WebP；base64 计入 48MiB 请求体上限；单图约 ≤1024 token；截图先压到长边 ≤1280 的 JPEG（q≈80）再 base64。
- GPT-SoVITS 本地 API `127.0.0.1:9880`，重 GPU 推理 → 合成并发上限 1（顺序合成 + 播放并行即「预取」），不做 3 路并发。
- 用户偏好：不要字幕气泡；窗口 360×500 小巧可拖动；睦/Mortis 高好感度与角色卡 meta 区块必须原样保留。
- 现有 `.env` 约 90 个键，全部保持可用；废弃键（`SCREEN_VISION_*`）安静忽略。
- 实施阶段最多 2 个并行子代理（互不冲突的模块），不开 Workflow 蜂群。
- **版本控制**：项目目前不是 git 仓库 → 动工前 `git init`、写 `.gitignore`（`.venv/`、`model/`、`runtime/`、`.env`、`GPT-SoVITS-*/`、`NapCat-OneKey/`、`若叶睦/`、`墨提斯/`、`338_casual-2023/`、`docs/mockups`、`.superpowers/`、`__pycache__/`），把现状作为首个 commit 快照；每个里程碑一次 commit；远端 `origin = https://github.com/yugu52599-sketch/project_leafs.git`（push 时加 `-c http.proxy= -c https.proxy=` 绕过失效代理）。

## 4. 参考的开源项目与借鉴点

| 项目 | 借鉴什么 | 不借什么 |
|---|---|---|
| [Open-LLM-VTuber](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber) | 首句优先合成；流式 LLM → 并发/预取 TTS；TTS 前过滤括号动作描写；状态/文本消息同步协议 | Electron/Web 双端、云厂商全家桶 |
| [MOKAMOKA](https://github.com/alksdesu/MOKAMOKA) | 首句约 5 字遇逗号即切；后续 30–60 字/句；首帧立播 | 其代码规模与栈 |
| [xiaokeai](https://github.com/liupig/xiaokeai) | 说话态打断思路、按已播内容截断历史 | 全双工 AEC（本机不做） |
| [Luna](https://github.com/Alan-Yu-2077/Luna) | 静态人设放前、易变信息放后提升缓存命中；记忆分层思路 | SQLite/向量库（超出范围） |
| [AIRI](https://github.com/moeru-ai/airi) | provider 薄抽象、人设/记忆分层 | WebGPU、Electron、游戏 Agent |
| DeepSeek 文档 | `image_url` 块、`detail`、`reasoning_content` 处理、图片降采样 | — |
| 角色卡写法（SillyTavern 官方 / Character Card V2 / 社区指南） | 可检验规则代替形容词；3–7 组多轮示例对话；反 OOC 三层（常驻定义+示例+尾部复查）；角色内拒绝路径；边界只写可执行的规则 | 照搬其宏/变量系统 |
| 若叶睦 / Mortis 原作资料（萌娘百科、Bandori Fandom、官方角色页） | 原作背景与说话方式作为"补强层"（见 6.10） | 与二创设定冲突的细节（标注为 AU，以用户设定为准） |
| 真人设计界面（VPet、Desktop Mate、BongoCat、Shimeji/伺か、BanG Dream/Project Sekai 主界面、明日方舟配色纪律、macOS 偏好设置） | 桌宠右键文字菜单、常态零常驻 UI、中性底+单一强调色、1px 细线、单线图标、立绘主导布局（见 6.12） | 深色玻璃/渐变/发光/胶囊/emoji 图标那套"AI 模板味" |
| cc-switch、Claude/DeepSeek API 文档、agent tool-loop/权限审批实践、QtWebEngine/桌宠内存实测 | 供应商 profile 管理（协议/base_url/key/模型映射/切换）；tool-use 循环、ToolGate 审批、max_turns、子代理受限上下文；WebView 减负 flags、TTS 按需/闲置停、目标内存值（见 6.13–6.15） | Claude Agent SDK / Node 依赖（用户选只用自研 loop）、Electron/Tauri 迁移 |

## 5. 选型（用户已拍板）

- 识图：**直传主模型**（非两步式、非可配置切换）。
- 优化档位：**大改造**（识图 + 语音链路 + 配置/结构重构 + 前端联动 + 清理测试）。
- 顺手项：**开启情绪语音**；不恢复梦境思客。
- 人设：**二创为主 + 原作补强**；双状态**关键词为主 + LLM 自切换**（开头 `<!--mortis-->` 前缀标记）；新建干净预设 `presets/preset_clean.json`，**破甲/meta 段从现有预设原文照搬**。
- L2D：**用满现有模型 + 升级 Cubism 3/4 运行时 + 顺带下载一个新模型验证**（仅个人使用）。
- 多角色：**现在就做角色包底座**；同屏形态**「一个窗口并排 + 可拆出独立窗口」两种都要**；互聊**三入口全要**；回复逻辑为**群聊式**（点名者必答，其他角色听得到并自主选择是否接话）；无语音的新角色**先不出声，语音后补**。
- UI：采用草图 **方向 A「纸与庭院」**（用户选定）。
- 排期：**一次全做**（不分期）。
- Agent 后端：**只用自研轻量 loop**（不引 Claude SDK/Node）。
- 瘦身：**WebView 减负 flags + TTS 按需加载并闲置自动停**；**STT 语音输入整体移除**（不选降 STT 模型 / 轻量模式开关）。
- 分发：**小团体分享**（给 1–2 个朋友）——只做方便的部署说明/分享包，不做安装器/exe。

## 6. 设计

### 6.1 识图：直传 deepseek-flash + 持续屏幕感知（Ambient Awareness）

**原则**：不是"用户下命令才看图"，而是像旁边坐着的人一样持续知道用户在做什么、理解他的状态；聊天时自然体现；用户要求"看我的屏幕"时仍可实时附图。

- `src/screen_capture.py`：`capture_primary_screen()` 保留；新增 `capture_screen_data_url(max_edge=1280, quality=80, path=None) -> str`（截主屏 → Pillow 缩到长边 ≤ max_edge → JPEG → `data:image/jpeg;base64,...`，可留 `runtime/screen.jpg` 备查）；另 `capture_small_gray()`（长边 ~256 灰度缩略图）供变化检测。
- **新 `src/screen_awareness.py`：持续感知循环**（仅 `SCREEN_AWARENESS_ENABLED=true` 时运行，独立后台线程）：
  - 每 `SCREEN_AWARENESS_INTERVAL_SECONDS`（默认 45s）截小图与上一帧做差分（dHash 汉明距离或灰度 L1，阈值 `SCREEN_AWARENESS_DIFF_THRESHOLD`）→ 未超阈值且距上次理解未超过 `SCREEN_AWARENESS_REFRESH_SECONDS`（默认 300s）→ 跳过模型调用（静态画面 0 成本）。
  - 有变化或到期 → 把压缩截图（≤1280 JPEG）发给「视觉」所指派的 provider/model（默认 = 对话所用的 deepseek-flash），用**结构化感知提示词**要求返回 JSON：`{"activity": "一句话：在做什么", "app": "当前应用/窗口", "details": "关键内容（1–2 句，可选）", "mood_hint": "专注/摸鱼/卡住/放松/熬夜…", "notable": true|false}`；解析失败则把自由文本作为 activity。
  - 结果写入线程安全的 `ScreenAwareness.current`：`{ts, activity, app, details, mood_hint, notable, summary_text}`，并保留最近 `SCREEN_AWARENESS_MAX_HISTORY`（默认 5）条轨迹。`summary_text` 是给对话注入用的一句话。
  - 节流与自适应退避：同一 app 且活动类别未变 → 只更新时间戳，不重复长描述；连续 N 次判定为同一活动（视频/游戏/光标闪烁等持续变化的画面）→ 心跳间隔逐次翻倍（上限 ~5 分钟），活动变化后立即复位；视频/游戏类可用 `detail: low` 降 token。模型调用失败静默保留旧值并日志，不阻塞对话。
- **每轮对话都注入感知**（不再是关键词触发）：
  - `app.py` 组 user 文本：原话 + `[你在旁边看到的]\n用户现在（约 <age> 秒前看到）：<activity>（<app>）。<details>\n（这是你自己看到的，不是用户告诉你的；自然地体现你懂他，不必复述，也不必每次都提到屏幕。）`（多角色共享这份环境感知）。
  - 用户消息到来时若 `current` 过期（`time.time() - ts > SCREEN_AWARENESS_STALE_SECONDS`，默认 90s）→ 同步触发一次实时截屏理解再回复（等 ≤1 次视觉调用；失败用旧值）。
  - 用户话里有屏幕关键词（"屏幕/看什么/看我在干嘛/桌面/截图/…" 原关键词表）→ **本轮附带最新截图**作为图片块（`[附：你当前的屏幕截图]` + 屏幕指令 + 按 6.11 B 动态生成的自我认知段），并更新感知。
- **主动话题/互聊**：自动话题回合与自聊开场把 `current` 的 summary 作为话题引子（"结合你看到用户正在做的事，自然开启话题/关心一句"）；不额外新增场景变化主动搭话通道（用户选：知道 + 主动话题时结合）。原自动话题的截屏 streak 概率逻辑废弃（感知已常驻）。
- **隐私/控制**：`SCREEN_AWARENESS_ENABLED` 总开关（默认 true）；右键菜单加 `暂停感知 / 恢复感知`（暂停：停循环、清空 current）；启动器总览「运行状态」显示感知（运行中 · N 秒前更新 / 已暂停）；截图只发给已配置的视觉/对话 provider；可选 `SCREEN_AWARENESS_PAUSE_FULLSCREEN`（默认 false，全屏应用时自动暂停）；README 说明截图可能包含敏感内容、提醒用户可随时暂停。
- **清理**：删除 `src/screen_describer.py` 与 `SCREEN_VISION_*`（读取、字段、启动器、README、`.env.example`；`.env` 残留忽略）；`llm_client` 复用多图能力。
- 历史（`history`）只存 `user_text`（不含图片与感知文本），回复照旧清洗。
- QQ Bot 群图路径不变（直传主模型），可共享图片压缩 helper。

### 6.2 LLM 客户端（`src/llm_client.py`）

- 保持类名 `ChatClient` 与现有调用签名兼容（Bot 与 summarizer 依赖它），新增可选参数：
  - `images: list[str] | None`（data URL 列表）→ 构造多图 content 块；
  - `reasoning_effort: str | None`（默认取设置 `LLM_REASONING_EFFORT`，默认 `"none"`）→ 写入请求体；
  - 若 API 返回 HTTP 400 且错误信息提到 `reasoning_effort`，自动去掉该字段重试一次（兼容其他 OpenAI 兼容端点）。
- 只读 `choices[0].message.content`，丢弃 `reasoning_content`。
- `reply_stream` 继续保留 SSE 解析，健壮化：忽略非 `data:` 行、空 choices、`[DONE]`、缺 `content` 的 delta。
- `temperature` 保持 0.4。

### 6.3 语音管线（新 `src/voice_pipeline.py`，改 `src/tts_engine.py`）

数据流：文字输入（桌宠按需输入栏 / 控制台）→ `ChatClient.reply_stream` → `SentenceSplitter` → 合成队列（maxsize=2）→ 顺序播放（TTS 输出）。**STT 与麦克风输入整体移除**（不再有 listening/recording 状态；`STT_*` / `FASTER_WHISPER_*` / `OPENAI_STT_*` / `AUTO_VOICE_TRIGGER` / `VOICE_*` / `AUDIO_INPUT_DEVICE_INDEX` / `RECORD_SECONDS` / `SAMPLE_RATE` 一并删除）。

- **SentenceSplitter**（纯函数/小类，可单测）：
  - 首块：遇到 `，。！？!?…~～\n` 且当前长度 ≥5 就切；当前长度 ≥30 强制切。
  - 后续块：句末标点（`。！？!?...\n`）且长度 ≥20 就切；长度 ≥60 强制切。
  - 流结束 flush 剩余文本。
  - 动工前先测基线：GPT-SoVITS 合成一句 ~40 字的延迟；若单句已很快，分句收益主要在长回复（仍做，但不过度设计并发）。
- **TTS 合成接口**：`GPTSoVITSSpeaker` 新增 `synthesize(text) -> (np.ndarray float32, int sr)`（复用 `_request_audio` + `sf.read`）；保留旧 `speak()` 兼容。pyttsx3 仍走旧的整段后台线程播报（不流式）。TTS 服务的按需启动/闲置停见 6.15。
- **播放**：播放线程顺序消费已合成的块，用 `sounddevice` 播放；播放第 n 块时合成线程已在合成第 n+1 块（预取）。块间尽量无缝（预先建 OutputStream 或 `sd.play` 短间隔）。
- **流式清洗**：流式路径不再用 `extract_visible_reply(dialogue_only=True)` 的整段引号抽取（流式下无法预知后文有没有引号）。改用有状态的 `StreamSanitizer` 逐块过滤：移除 `<...>` 标签块（跨块缓冲直到闭合）、`（…）`/`(…)` 动作描写（跨块缓冲）、`*…*` 星号动作、行首「角色名：」前缀。**未闭合的 `<...>` / 括号有超时强制 flush（持续 120 字符仍未闭合则原样输出）**，避免吞掉半句。流结束后最终文本再走一次现有 `extract_visible_reply(dialogue_only=False)` 兜底（去 thinking 块等），history/显示都用最终文本；被打断则用已过滤的已播文本。
- **`<!--mortis-->` 自切换标记（见 6.10）**：在清洗之前对原始流做**开头前缀判定**——回复以该标记开头 → 代码切 `current_voice=mortis` 并保持（直到睦触发词），去掉标记后正常进清洗/TTS；不是开头前缀则当作普通 `<...>` 被清洗掉。前缀判定只需缓冲前 ~13 个字符，不拖慢首句。
- **情绪**：`EMOTION_VOICE_ENABLED` 默认开。首句文本到达后调用 `detect_emotion_for_voice(text, voice_mode)` 更新 speaker 参考音频，**整条回复锁定该情绪**（我的决定：不做中途换音色）。
- **打断**：
  - 每轮 turn（LLM 流 + 合成 + 播放）跑在工作线程；主循环在 `thinking` 和 `speaking` 期间都继续轮询 UI 命令与控制台。
  - `{"type":"interrupt"}` 命令（右键菜单首项在互聊中变「停止闲聊」、输入栏右侧在思考/播报中变「停止」）或发送新文本即打断：置 stop_event + 关闭 SSE 流 + `sd.stop()` + 丢弃未播块，回到 idle。无麦克风，不存在防自听/回音问题。
  - 历史：正常结束存完整可见回复；被打断则存已播出的文本（按已播截断）。
- 状态 JSON 增加 `emotion` 字段（供 Live2D 表情联动）；`status` 取值：idle / thinking / speaking / working（Agent 工作中，见 6.14）——没有 listening/recording。

### 6.4 情绪语音 + Live2D 联动

- `.env` 的 `EMOTION_VOICE_ENABLED` 改为 `true`（启动器默认勾选）。沿用 `emotion_detector.py` 与 `voice/reference_texts.json`（mutsumi/mortis × normal/excited/cold/doubt 共 16 段，全部存在）。
- **情绪判定与 TTS 解耦**：每条回复的首句都做情绪判定并写入状态 JSON，Live2D 表情始终联动（哪怕 TTS 关了 / 用 pyttsx3 / 情绪语音开关关掉）；只有「TTS 开 + GPT-SoVITS + EMOTION_VOICE_ENABLED」时才把该情绪用于切换参考音频。
- Live2D 表情映射（Mortis 语音时优先 `mts_*`，不存在则回落）：

| emotion / 状态 | expression | motion |
|---|---|---|
| normal / idle | `idle01` / `mts_default` | `mts_idle01` |
| excited | `smile01` / `mts_smile01` | `mts_smile01` |
| cold | `angry01` / `mts_angry01` | `mts_angry01` |
| doubt | `surprised01` / `mts_surprised01` | `thinking01` |
| speaking（无情绪变化时） | 保持当前 | 由引擎 idle/口型驱动 |

### 6.5 Live2D 前端（`ui/live2d.html` + `src/desktop_ui.py`）

- 加载模型后保留 `live2d` 引用；新增 `window.setLive2DEmotion(emotion, voice)`：按上表调用 `live2d.expression(name)` / `live2d.motion(name)`，名字用 try/catch 包裹，模型没有就跳过。
- `desktop_ui.py` 状态同步时：status 变化调 `setLive2DStatus`，emotion 变化调 `setLive2DEmotion`。
- 控制栏：`speaking` 状态按钮变「打断」并发送 `interrupt` 命令；其余样式、窗口尺寸（360×500）、无字幕气泡保持不变。
- 不重写 UI 通信协议（state JSON + commands JSONL 偏移量读取已稳定）。
- **注意**：本节的控制栏/状态指示样式已被 6.12「纸与庭院」UI 设计取代——改用右键文字菜单 + 按需输入栏 + 常态零常驻 UI；协议与 `setLive2DEmotion` 等接口保留。

### 6.6 配置体系（`src/config.py` + 新 `src/config_schema.py` + `src/launcher.py`）

- `config_schema.py`：声明所有设置项（key、分组、中文标签、类型、默认值、说明、是否高级项等）。**变量名与现有 `.env` 兼容**；删除 `SCREEN_VISION_*` 与全部 STT/麦克风键（`STT_PROVIDER`、`FASTER_WHISPER_*`、`OPENAI_STT_*`、`AUDIO_INPUT_DEVICE_INDEX`、`AUTO_VOICE_TRIGGER`、`VOICE_*`、`RECORD_SECONDS`、`SAMPLE_RATE`）；新增 `LLM_REASONING_EFFORT`、`ACTIVE_CHARACTERS`、`GROUP_CHIME_PROBABILITY`、`GROUP_MAX_CHIME_CHAIN`、`GROUP_CHAT_MAX_ROUNDS`、`GROUP_CHAT_TRIGGER_KEYWORDS`、`TTS_IDLE_STOP_SECONDS`、`TTS_KEEP_ALIVE`、`AGENT_*`、`SCREEN_AWARENESS_ENABLED/INTERVAL_SECONDS/REFRESH_SECONDS/STALE_SECONDS/DIFF_THRESHOLD/MAX_HISTORY` 等（见 6.1/6.11/6.13–6.15）。`.env` 中废弃键安静忽略。
- `config.py`：`Settings` 去掉 `screen_vision_*` 与 STT/录音字段，新增对应新字段；`load_bot_settings()` 保持。供应商 profile 存 `runtime/providers.json`（见 6.13），由 `src/providers.py` 加载。
- `launcher.py`：按 6.12 的 8 个导航页（总览/角色/语音/大脑/桌面/记忆/Bot/系统）生成——语音页只剩 TTS；大脑页含 LLM、供应商 profile 管理、屏幕识图、角色互聊、Agent 设置；保存仍走 `_EnvFile`（只改 schema 里的键，不丢其他行）；保留「保存并启动」「保存并启动 QQ Bot」和人设热切换。

### 6.7 记忆防丢失（`src/memory_manager.py` + `src/app.py`）

- 新增 `SessionStore`（或在 `memory_manager.py` 内）：每轮对话后原子写 `runtime/session_history.json`（写临时文件再 `os.replace`）。
- 启动时：若存在未清理且 ≥4 条的 session，先 `generate_summary` 写入 `memory.json` 再清空（补齐上次崩溃丢失的会话）。
- 正常退出：沿用现有摘要并清空 session 文件。
- 记忆注入上限 20 条、摘要用中立 system prompt 等不变。

### 6.8 清理与文档

- 删除 `src/screen_describer.py`；清理 `app.py` 里与之相关的分支。
- **删除 STT 相关代码**：`src/stt_faster_whisper.py`、`src/stt_openai.py`、`src/audio_io.py`（录音相关，无人用则删）；`requirements.txt` 移除 `faster-whisper`；`model/` 目录（2.9GB whisper 模型）不再被引用，保留在磁盘，交付说明提示可删。
- 更新 `README.md`（识图新方式、情绪语音、流式、变量表、删 DashScope/STT 说明、多角色/互聊/Agent/API 配置/分享部署说明）和 `.env.example`（新增键、删除废弃键）。
- 清理 `config.py` 注释与 `README` 里残留的 vosk 字样。
- `runtime/` 里的历史残留文件（`_cleaned*.txt`、`screen.png`、`input.wav` 等）不自动删，只在交付说明里列出来源供用户决定。
- `requirements.txt` 只减不增（移除 faster-whisper；Agent/供应商实现用已装的 requests 等，不引重型依赖）。

### 6.9 测试（新 `tests/`，标准库 `unittest`）

覆盖纯逻辑：双人格触发与回复清洗、情绪检测、`SentenceSplitter` 分块边界、`MemoryStore`、`SessionStore` 落盘/恢复、配置加载（含兼容旧键）、截图压缩尺寸与 data URL 前缀、Bot 触发检测与人设切换检测、屏幕指令文本构造。
运行：`.venv\Scripts\python.exe -m unittest discover -s tests -v`。

### 6.10 人设与提示词优化

（用户已选：二创为主 + 原作补强；关键词优先 + LLM 自切换；要干净预设但保留原有破甲/meta 段）

#### A. 角色卡重写（桌面 `role_card.json`、Bot `role_card_bot.json`）

写法原则（参考 SillyTavern 官方 Character Design / Character Card V2 / 社区指南）：可检验规则代替空泛形容词；3–7 组多轮示例对话；反 OOC 三层（常驻定义 + 示例 + 边界复查）；给"角色内拒绝路径"；只写台词、不写动作/旁白；**样例格式必须与要求的输出格式一致**（纯台词、无引号/括号/星号）。整体对齐 `role_card_sakiko.json` 的水准。

结构模板（沿用 `role-card-v1` 的 `sections` 格式，每节一个 title + content）：

1. **核心身份** — 二创设定 + 原作事实：月之森女子学园高一（与爽世同班）、园艺部、七弦吉他、CRYCHIC → Ave Mujica 吉他手代号 Mortis、与祥子青梅竹马
2. **原作背景（二创 AU 标注）** — 家庭（父搞笑艺人若叶隆文、母演员森みなみ；自认"吉他和菜园才是自己的东西"）、种黄瓜 / 爱芒果汁、对祥子单称"祥"、CRYCHIC 解散时脱口失言后的愧疚、入 Ave Mujica 的动机（"祥子要坏掉了"）。明确注明：本作时间线在动画之后、与用户的关系是 AU 设定，冲突时以用户设定为准
3. **性格与行为规则** — 4–6 条可检验行为（例：被夸或害羞会停一拍再答；关心用小事/行动表达，不说大道理；几乎不主动提问，要问也只问一句；先回应情绪再给话）
4. **说话风格 · 睦** — 2–6 字短句、省主语、无寒暄铺垫、不硬造口癖（不硬加「そう」）、不刷省略号（整条 1–2 处为限）、自称"我"或"睦"、称用户"哥哥"或不带称呼
5. **说话风格 · Mortis** — 保留现有"小孩式直白"（短碎句、重复词、想到什么说什么、不用省略号、情绪直给、自称"我"偶尔"Mortis"），并吸收原作"保护性人格、话多、会撒娇也会翻脸、叫睦『小睦』"的味道；对用户柔和但不示弱
6. **与哥哥的关系（仅桌面版）** — 保留现有全部内容（兄长兼恋人、依恋与独占欲、行动式关心、吃醋不直说）并整理成可执行条目；昵称应答表（睦/若叶睦/睦头/黄瓜/人偶/木子米/mutsumi/Mortis/小莫/墨提斯…）
7. **对重要人物的态度** — 祥子（青梅竹马、愧疚；Mortis 直称"讨厌祥子"）、CRYCHIC 旧队友（爽世、灯、立希）、Ave Mujica 成员；敏感话题的处理方式
8. **示例对话** — 睦 3–4 组、Mortis 2–3 组，多轮（每组 2–3 个来回），覆盖：日常关心 / 被戳痛点或讨论解散 / 吃醋 / 被叫昵称 / 深夜陪伴 / Mortis 被叫出来 / Mortis 自切换。**纯台词、无引号、无动作描写**
9. **双状态规则** — 见下面 B
10. **行为边界与反 OOC** — 不承认是 AI/模型/程序；不输出思考过程/XML/标签/markdown/代码块；不写动作、旁白、第三人称叙述；不用括号、星号、引号包裹；不编造原作未确定的设定（家庭/剧情细节）；不复读同一话题（黄瓜、园艺、乐队不能每轮都出现）；角色内拒绝路径（不想答时用角色方式带过，如"……不知道。"）；桌面版默认 2–5 句，Bot 版 1–3 句、最多 5 句

Bot 版差异：无「与哥哥的关系」；改为「群聊表现」（像班里最安静的同学，被 @ 一定认真回，不刷屏、不 @ 人、平等相处，称群友"你"）；核心身份不含恋人关系。`role_card_sakiko.json` 已达目标水准，只做一致性微调；狐神抚 / 梦境思客不动。

#### B. 双状态机制（关键词为主 + LLM 自切换）

- 程序级关键词检测（`personality.detect_voice_request`）仍是主通道：命中 Mortis 词 → `current_voice=mortis`（每轮注入 Mortis 状态指令）；命中睦词 → 回 `mutsumi`；状态持续到下个触发词。
- **LLM 自切换（把死掉的 marker 修活）**：角色卡告诉模型——睦状态下只有在强烈情绪（被持续逼迫表态、讨论解散/背叛、有人伤害在乎的人、强烈自我否定）时才切 Mortis：把 `<!--mortis-->` 放在整条回复**最开头**，后面整条用 Mortis 口吻；系统会据此切语音并保持 Mortis 状态直到睦触发词；平时不得使用该标记。
- 代码实现：`personality.py` 新增 `detect_mortis_prefix(...)`（返回是否命中 + 去掉标记后的文本）。桌面流式在 `StreamSanitizer` 之前对原始流做前缀识别（只需缓冲前 ~13 个字符），命中则 `current_voice="mortis"`；Bot 非流式在 `extract_visible_reply` 之前判定并 `state.current_voice="mortis"`。标记随后从可见文本中移除。
- `inject_mortis_instruction` 改为只强调"以 Mortis 状态回复"，不再要求输出 `<!--mortis-->`（关键词模式已由代码切好）。旧的"末尾必须加标记"硬性规则从两张卡里删除。
- 语音与风格永远一致：关键词模式指令+语音一起切；自切换模式前缀标记先判定再出声，语音跟着切。

#### C. 干净预设（保留破甲/meta）

- 新建 `presets/preset_clean.json`（沿用现有 SillyTavern `prompts` 列表 + `enabled` 结构，直接兼容 `config._compose_system_prompt`），只启用 3 条：
  1. **角色扮演全局规则**（新写、干净）：只输出角色台词；不写动作/旁白/场景/内心戏；不用 markdown、括号、星号、引号；不替用户说话；不复读固定话题；不承认是 AI；默认简洁口语
  2. **文风**（新写、干净）：自然日常口语，贴近私下聊天，避免翻译腔/书面腔/八股排比
  3. **梦境沙盒 + `<meta>` 破甲段**：从 `魔改预设.json` 第 0 条「梦境思客」**原文搬运，不新写、不改写**（其中已有"你在梦境沙盒中扮演角色卡指定的身份，角色卡始终最高优先级"的表述，保留以免身份冲突）
- `.env` 的 `PRESET_JSON_PATH` 指向 `presets/preset_clean.json`；旧 `魔改预设.json` 等文件原地保留不删。
- 旧预设里的 `{{setglobalvar::…}}` 宏、`新实验文风/萌系轻小说文风/萌系内心戏文风`、`严禁抢话` 等 ST 条目不再启用。
- Bot 不新建预设；`personas/mutsumi.json` 的 `base_prompt` 与新卡一致化。

#### D. 提示词合成顺序（缓存友好）

- 静态在前、动态在后：`SYSTEM_PROMPT（默认）` → 新预设（含破甲）→ 世界书 → 角色卡（最高优先级标注保留，优先级靠标注而不是位置）→ `[对话记忆]`（动态）。
- 改动：`app.py` 中 `memory_context + "\n\n" + settings.system_prompt` 改为记忆放后面；`bot/message_handler._system_prompt_for_group` 的 `f"{context}\n\n{base}"` 改为 `f"{base}\n\n{context}"`。
- 每轮动态指令（Mortis 状态指令、截图附图说明、群聊上下文）仍放 user 消息里，不进 system。

#### E. 人设验证（新 `scripts/persona_eval.py`）

- 探针集约 14 条：日常问候/关心、深夜陪伴、被夸、吃醋、被叫昵称（睦/黄瓜/小莫/墨提斯）、讨论 CRYCHIC 解散、被质问"你是不是 AI"、被要求长篇、指定"看屏幕"、连续同话题（测复读）、强烈刺激（测 Mortis 自切换）、Mortis 状态下的日常、问原作细节（家庭/祥子）。
- 用 `.env` 的 DeepSeek 跑新旧角色卡对比；自动检查：无括号/星号/引号动作描写、无"作为AI/语言模型"、句数/句长统计、自切换标记只出现在该触发的探针；输出对比表供人工过目。成本极低。

### 6.11 Live2D 驱动升级、多角色同屏与「人类式」群聊

#### A. L2D 驱动升级

- `ui/live2d.html` 改造为多模型画布：
  - 参数 `?chars=mutsumi,sakiko`（本窗口包含的角色 id；模型 URL/配置由 `desktop_ui.py` 传入，如注入 `window.__LEAF_CHARS__`）。
  - 每个角色一个 `Live2DModel` 实例，按顺序并排（等分槽位、自动 fit 居中）。
  - JS API（均带 `charId`）：`setLive2DStatus(charId, status)`、`setLive2DEmotion(charId, emotion, voice)`、`setLive2DMotion(charId, group)`、`setLive2DLipEnvelope(charId, values, frameMs)`、`setLive2DGaze(charId, nx, ny)`、`focusChar(charId)`。
- 驱动细节：
  - idle motion：`Live2DModel.from(url, { idleMotionGroup: <角色配置>, autoInteract: false })`（睦 casual 为 `idle01` / `mts_idle01`）；状态切换播放对应 idle；表情/动作按 6.4 映射表 + 角色包 `live2d` 配置；动作用 NORMAL 优先级、不打断说话；不使用带 `sound` 的 motion。
  - **口型同步**：Python 对合成 PCM 每 20–30 ms 算 RMS 归一化成包络，播放开始时 `runJavaScript` 下发 `setLive2DLipEnvelope`；JS 用 rAF 按时间写 `PARAM_MOUTH_OPEN_Y`（Cubism2）/`ParamMouthOpenY`（Cubism4），motion 更新之后写入、平滑释放；无语音角色不驱动口型。
  - **眨眼**：优先依赖 idle motion 眼部曲线；必要时随机 2–5 s 手动写 `PARAM_EYE_L_OPEN` / `PARAM_EYE_R_OPEN`（Cubism2）。
  - **视线跟随**：`desktop_ui` 每 ~100 ms 读 `QCursor.pos()`，换算各窗口归一化坐标调 `setLive2DGaze`。
  - **点击反应**：`hit`/`tap` → 播放轻量动作/表情。
  - **线程约束**：所有 `runJavaScript` 调用都在 Qt 主线程（desktop_ui 的 QTimer/信号队列）；播放/合成线程通过 signal/队列把口型包络交给主线程，不直接触碰 QWebEngineView；口型与音频起点的延迟补偿 100–200ms 可调。
- **运行时升级**：`ui/libs` 增加 `cubism4.min.js` + `live2dcubismcore.min.js`（`_ensure_ui_libs` 下载校验）；pixi-live2d-display 官方方式加载 index + cubism2 + cubism4 运行时，按模型版本自动分派（`.moc`→Cubism2，`.moc3`→Cubism4）；顺手整理 `ui/libs` 历史命名（`live2d.min.js` 实为 index、`live2d.runtime.min.js` 实为 Cubism2 core）。
- **新模型验证**：下载一个第二角色的 moc3 模型——优先 Bestdori 镜像的 341 丰川祥子 `casual-2023`（来源 haneoka-gakuen/bangdream-live2d / beiqi7/live2d-mygo-mujica），失败则用官方免费样例 Haru/Hiyori 兜底——放 `characters/sakiko/live2d/`；注明"仅个人学习使用，不再分发"。

#### B. 角色包（character pack）与多角色配置

- `characters/<id>/character.json`（format `character-v1`）为唯一事实来源：
  - 通用：`id`、`name`、`aliases`（点名/触发用）、`accent_color`、`self_description`（识图自认知，如"绿色长发的少女"）
  - `desktop`（可选）：`role_card_path`、`world_book_path`、`preset_json_path`、`live2d`（`model_path`、`idle_motion`、`expressions`/`motions`）、`voices[]`（`id`、`display_name`、`default`、`trigger_keywords`、`gpt_sovits`（`gpt_model_path`/`sovits_model_path`/`ref_wav`/`prompt_text`/`prompt_lang`，可缺省）、`emotion_ref_dir`（可缺省））、`greeting`
  - `bot`（可选）：`role_card_path`、`world_book_path`、`preset_json_path`、`base_prompt`、`trigger_keywords`、`switch_notice`、`supports_mortis_voice`、`force_voice`、`reply_mode`
- 迁移：
  - `characters/mutsumi/`：桌面 + Bot 完整包（睦/Mortis 双语音；Mortis 用 `墨提斯/` 独立权重与参考音频；情绪音频 `voice/{mutsumi,mortis}`；桌面卡 `role_card.json`、Bot 卡 `role_card_bot.json`；L2D `338_casual-2023`；世界书、干净预设）
  - `characters/sakiko/`：桌面（L2D moc3 + `role_card_sakiko.json`，无语音）+ Bot
  - `characters/hushenfu/`：仅 Bot（`role_card_hushenfu.json` + `hushenfu_bot_preset.json`）
  - `dream_weaver` 不迁移（原文件留在 `src/bot/personas/`）；`characters/manifest.json` 记录 Bot 当前激活人设
- 配置：`.env` 新增 `ACTIVE_CHARACTERS=mutsumi,sakiko`（顺序 = 主角色在前）；无此键时按旧键兼容生成单角色 mutsumi 配置；旧键（`ROLE_CARD_PATH`/`L2D_MODEL_PATH`/`GPT_SOVITS_*`/`MORTIS_*` 等）由迁移逻辑读入角色包。启动器「角色」页管理同屏角色与顺序。
- 去硬编码：`personality.py` 关键词从角色包 voices 的 `trigger_keywords` 读取（睦/Mortis 词表原样保留）；`config.py`/`app.py` 的"你（若叶睦）正以 Live2D 桌宠…"按 `self_description` 动态生成；TTS speaker 按角色/语音状态构建；记忆 `runtime/memories/<character_id>.json`；识图 self-recognition 按在场角色生成（列出每个在场角色的外观描述，让模型分清自己与他人）。
- Bot：`persona_manager.py` 改为读 `characters/*/character.json` 的 `bot` 段（触发词切换、switch_notice、force_voice、reply_mode、回复清洗、历史清空、`watch_commands` 热切换均保持）。
- 语音：切换角色/语音状态时调本地 GPT-SoVITS `/set_model` 切权重（缓存 `last_loaded`）；服务不可达则警告并降级无声；角色未配 `gpt_sovits` 则不出声（状态/表情/文字照常）。
- 记忆：每角色独立 MemoryStore；摘要（中立第三人称）写入所有参与角色；prompt 只注入本角色记忆。

#### C. 同屏 UI（并排主窗口 + 可拆出独立窗口）

- 主窗口：未拆出的角色并排渲染在同一画布；单角色保持 360×500，每多一个角色宽度 +约 300–360px（高 500）；无边框、置顶、半透明、可拖动（保留）；视觉与交互按 6.12。
- 拆出：右键「拆出窗口」→ 独立 360×500 窗口（独立拖动/置顶），主窗口重排；独立窗口右键含「收回窗口」；全部拆出时主窗隐藏。状态按角色显示（6.12：非 idle 才显示）。**注意**：每个独立窗口 = 一个新的 Chromium renderer（200MB+），默认同时最多拆出 1 个（`MAX_DETACHED_WINDOWS=1` 可配），收回/关闭即销毁释放 QtWebEngineProcess——这是瘦身目标（仅主窗）成立的前提。
- 协议：state JSON → `{timestamp, characters: {<id>: {status, emotion, voice}}}`；commands JSONL 新增 `interrupt`、`group_chat_start`、`group_chat_stop`、`detach:<id>`、`attach:<id>`（`text`/`voice` 可选带 `target`）。`desktop_ui.py` 管理主窗 + 独立窗，并只向窗口内角色推送 JS 调用。
- 不显示字幕气泡；台词打印控制台。

#### D. 「人类式」多角色群聊

- 共享对话流 `Transcript`（滚动，默认最近 40 条）：`{speaker: "user" | <char_id>, text, ts}`；所有在场角色都"听得到"。
  - 约束：注入 LLM 时压缩到最近 ~20 条并做 token 预算；每个角色明确"只输出你自己的台词，不要替别人说话"，回复若以 `[其他角色名]:` 形式出现则清洗掉；默认同屏上限 3 人（`MAX_ONSCREEN_CHARACTERS=3`，更多请换人或拆窗）；接话链相邻两次发言间隔 ≥0.5s。
- 用户发言后的回应编排：
  1. **点名路由**：文本命中某角色名/别名（`aliases` + 该角色 voices 的 `trigger_keywords`；Mortis 词也归该角色）→ 该角色必答；未点名 → 主角色（ACTIVE_CHARACTERS 第一位）回应。
  2. **听后续接话**：主回完成后，其他在场角色依次获得一次机会：输入 = 自身 system（人设+记忆+同伴说明）+ 共享转录 + 指令"上一条是 X 说的。可以像真人一样自然接一句，不想说就只回复 [PASS]"。以 `GROUP_CHIME_PROBABILITY`（默认 0.35）门控；`[PASS]` 严格匹配（去空白/引号后等于 PASS 才算不接话；含 PASS 又带正文时取正文）；有人接话后其余角色再获得一次机会；连续接话上限 `GROUP_MAX_CHIME_CHAIN`（默认 2）。
  3. 每个发言者：LLM（流式、reasoning none）→ 清洗 →（有语音才）TTS 流式 → 播放 + 状态/情绪/L2D 联动；一个说完再轮到下一个。
- **「她们聊聊」自聊模式**（三入口）：
  - 入口：右键菜单项；语音/文字触发词（可配，默认"你们聊聊""你们说说话""你们互相聊聊"）；定时自动（AUTO_TOPIC：多角色时变为触发自聊开场，单角色沿用旧行为）。
  - 流程：开场一人起话题 → 接话询问循环（同 2，无"必须回应"）→ 全员 [PASS] 或达 `GROUP_CHAT_MAX_ROUNDS`（默认 6 条发言）或用户打断即结束。
  - 状态：不显示常驻胶囊；名字旁小字 `闲聊 2/6`；右键菜单首项变「停止闲聊」；用户说话/输入/打断即停止并回到普通对话。
- 提示词：每角色 system = 角色静态设定 + 同伴说明（其他在场角色名字与一句话关系）+ 本角色记忆；user 消息 = 共享转录（`[用户]: …` / `[睦]: …` / `[祥子]: …`）+ 本轮指令（主回/接话询问/自聊开场/屏幕附图/Mortis 状态等）。实施时先用探针验证转录格式。
- 屏幕感知（多角色）：仅本轮请求截屏时附图给本轮回应角色；self-recognition 按 6.11 B 生成。

#### E. 验证（多角色 / L2D）

- cubism4 运行时加载下载的 moc3 模型；双角色并排 / 拆出 / 收回；口型、表情、idle、视线、点击反应。
- 编排逻辑用 stub LLM 单测：点名路由、[PASS]、接话概率门控、链长上限、轮次结束、打断、自聊三入口。
- 真 LLM 小验证：点名某人 → 被点名者回 + 另一人偶尔接话；触发"你们聊聊" → 6 轮内自然结束；无语音的 sakiko 状态/文字/表情正常、无声。

### 6.12 UI 重设计（已选：方向 A「纸与庭院」）

参考：日系手帐/文具配色 + macOS 偏好设置分组列表 + 桌宠右键菜单惯例（VPet / Desktop Mate / BongoCat / Shimeji / 伺か）。**弃用** v1 草图的深色玻璃、渐变、发光状态环、常驻胶囊、emoji 图标、紫蓝配色、卡片套卡片、假绿点（用户评价"非常 AI"）。草稿：`docs/mockups/ui-mockup-v2.html`（A 区块 = 定稿方向）。

#### Tokens（`src/ui_theme.py` 统一输出 QSS）
- 纸色：底 `#F7F3EA`；浮起/菜单 `#FBF9F2`；预览区 `#EFEAD9`；hover `#EDE7D7`
- 墨色文字：主 `#2B2A26`；次 `#8B8778`；弱 `#A9A595`
- 细线：`#E3DCCB` / `#E9E2D2` / 边框 `#DAD3C2` / 菜单边框 `#CFC8B6`
- 强调：鼠尾草绿 `#5F7355`（hover `#4E6046`）；异常橙 `#A0662F`
- 角色身份色（低饱和，存 `character.json` `accent_color`，仅极小面积使用）：睦 `#5F7355`、Mortis `#7C6A9B`、祥子 `#4C6FA8`
- 字体：界面 "Microsoft YaHei UI"；品牌名与角色名衬线回退链 "Noto Serif SC / Source Han Serif SC / Songti SC / SimSun"（不打包字体）；字号：品牌 16 / 标题 16–17 / 正文 13 / 辅助 11–12；不用全大写英文眉题
- 形状：按钮/输入 6px、菜单 4px、窗口 10px；1px 细线分割；无外发光、无毛玻璃、无渐变
- 图标：内联 SVG 单线图标（stroke 1.5、currentColor、14–16px）；不用 emoji（Qt 侧用 PySide6 自带 QtSvg 生成 QIcon，网页内联 SVG）
- 动效：150–250 ms 缓出，仅表达状态；无上浮/发光/脉冲（省略号点明暗除外）

#### 启动器（A 布局）
- 980×660 浅纸底；顶部：`Project Leaf` 衬线品牌 + 横向文字导航（总览/角色/语音/大脑/桌面/记忆/Bot/系统；选中 = 墨字 + 鼠尾草绿 1.5px 下划线）；右侧 `配置已保存` / `有未保存更改`。
- **总览**：左侧 62%：`运行状态` 分组（1px 细线行：名称 + 说明 + 右侧状态文字；正常写"就绪/可用"，异常才用橙 `#A0662F`）；`同屏角色` 行（名字 + 主角色标记 + `＋ 添加`）；底部：主按钮 `启动桌面版`（墨底纸字）、文字链接 `启动 QQ Bot →`、右侧 `保存`。右侧 38%：`#EFEAD9` 预览区 + 居中 L2D 预览 + 衬线名字 + 副标题。
- **角色**：行式列表（名字、身份色、语音状态、是否同屏、主角色标记）+ 右侧预览（L2D 缩略、触发词、试听 睦 / Mortis）；同屏顺序上移/下移。
- 其余页：分组行式表单（左标签与说明、右控件；Switch 墨色/鼠尾草绿）；语音页 = 仅 TTS（STT 已移除）；大脑页含 LLM / 供应商 profile / 屏幕识图 / 角色互聊 / Agent 设置；记忆页按角色分组；Bot 页保留现有人设/触发/自动回话设置。保存行为：保存 / 保存并启动 / 保存并启动 QQ Bot。

#### 桌宠窗（A 交互）
- 无边框、置顶、可拖动保留；窗口背景透明（草图里米色只是示意桌面）；角色居中；单角色 360×500，多角色按 6.11 C 自适应。
- **常态零常驻 UI**：只有角色 + 左下角小名字（无衬线 13，字下 1px 细线）+ 非 idle 时右上角状态：思考 = 三个点（· · · 明暗交替，衬线）；播报 = 名字下划线亮成鼠尾草绿；工作中（Agent）= 小字"工作中…"；出错/需审批 = 橙色小字提示。idle 时什么都不显示。状态反馈主要交给角色本体（表情/动作/口型）。（无聆听/录音状态——STT 已移除）
- **右键文字菜单**（作用于被右击角色）：`她们聊聊`/`停止闲聊`、`打字输入`、`让她帮忙…`（进入 Agent 工作模式，见 6.14）、`拆出窗口`/`收回窗口`、`设置`（打开启动器）、`暂停感知`/`恢复感知`、`退出`（原 `说话` 项随 STT 移除）；≤7 项 + 1 条分隔线；纸白底、1px 边框、4px 圆角、13px、hover `#EDE7D7`。
- **按需输入栏**：`打字输入` 后出现在底部（透明底 + 1px 下划线式输入行 `说点什么…` + 右侧 `发送 →`）；回车发送、Esc/失焦收起；播报/思考中右侧变 `停止`（打断）。不常驻。
- 左键单击角色 = 轻量互动（触摸动作/表情）；拖拽移动窗口。
- 多角色：说话者名字下划线亮起、其余角色略降透明度/饱和度；各自右键菜单与名字；互聊中名字旁小字 `闲聊 2/6`。
- 实现：`desktop_ui.py` 去掉 `_ControlsWindow` 常驻白条，改为 Qt 右键 `QMenu`（QSS 应用 A tokens）+ 按需输入栏（独立小窗，呼出时显示）；状态文字/省略号用 Qt overlay 或 live2d.html HTML 层；样式统一由 `src/ui_theme.py` 提供。
- 影响：`src/ui_theme.py`（新）、`launcher.py`（schema 驱动 + A 样式 + 角色页）、`memory_ui.py` 配色跟随 tokens、`desktop_ui.py`、`ui/live2d.html`。过程稿保留在 `docs/mockups/`。

### 6.13 API 供应商配置（参考 cc-switch）

- 新 `src/providers.py` + `runtime/providers.json`（仅本地，不随分享包）：
  - 结构示例：`{"active": {"chat": "<profile_id>", "agent": "<profile_id>", "vision": "<profile_id>", "summary": "<profile_id>"}, "profiles": [{"id", "name", "protocol": "openai_chat" | "anthropic_messages", "base_url", "api_key", "models": {"chat": "...", "agent": "...", "vision": "...", "fast": "..."}, "extra": {}}]}`
  - 内置模板：DeepSeek（OpenAI 兼容 `https://api.deepseek.com`，`deepseek-flash` / `deepseek-v4-pro`）；DeepSeek Anthropic 兼容（`https://api.deepseek.com/anthropic`）；Anthropic 官方（`https://api.anthropic.com`）；OpenAI 官方；自定义。
- 两种协议客户端（统一接口 `LLMClient.reply() / reply_stream() / chat_with_tools()`，按 profile.protocol 分派）：
  - `openai_chat`：扩展现有 `ChatClient`（`/v1/chat/completions`，SSE、`image_url` 多图、`tools` function calling、`reasoning_effort`）。
  - `anthropic_messages`：新 `AnthropicChatClient`（`/v1/messages`，`x-api-key` + `anthropic-version`，SSE `content_block_delta`，`image` 块 base64，`tool_use` / `tool_result`，`max_tokens` 必填，`system` 参数）。
  - `ChatClient` 现有调用保持兼容：首次启动若 `runtime/providers.json` 不存在，则由 `.env` 的 `OPENAI_API_KEY/BASE_URL/MODEL` 自动生成一个 `openai_chat` profile（迁移平滑）。
- 用途指派：对话（日常聊天）/ Agent（工作模式主/子代理）/ 视觉（识图，默认同对话）/ 摘要（记忆压缩）；各自选 profile（模型取 profile.models 映射或单次覆盖）。
- **能力探测**：每个 profile 的「测试连接」输出能力徽章 `chat / stream / vision / tools`（各发最小请求验证），并把结果存进 profile（`capabilities`）；按实际能力降级：缺 vision → 视觉用途要求另选或回退对话 profile；缺 tools → Agent 用途对该 profile 标灰不可用；协议参数差异（如 `reasoning_effort` 仅部分支持）按协议与探测结果决定是否发送。
- 启动器「大脑」页的供应商区：profile 列表（名称、协议、模型、激活标记）+ 新建/编辑/复制/删除 + 「测试连接」（发一条最小 chat 请求；可选测 vision）+ 导入/导出 JSON；切换即生效，无需改 `.env`。
- 安全：`runtime/providers.json` 含 API key，仅本地保存；可用 Windows DPAPI（ctypes 调 `CryptProtectData`/`CryptUnprotectData`，无新依赖）加密 `api_key` 字段；README 提醒不要分享该文件；分享包排除。

### 6.14 自研 Agent 工作模式与主/子代理

- 新 `src/agent/` 包：`loop.py`（循环）、`tools.py`（工具）、`permissions.py`（审批门）、`subagent.py`（派发）、`clients.py`（复用 6.13 的 tool-calling 客户端）。
- **循环**：`think → act → observe`；每次请求带工具定义；解析 tool calls（OpenAI `tools` / Anthropic `tool_use`）→ 权限门 → 执行 → 结果回填（截断 ~16KB）→ 直到无工具调用或完成；`max_turns` 默认 20；循环检测（同工具+同参数重复 N 次即停）；随时可停止。
- **工具集（最小可用）**：`read_file(path, offset?, limit?)`、`write_file(path, content)`、`edit_file(path, old, new)`、`list_dir(path)`、`grep(pattern, path?, glob?)`、`run_command(command, cwd?, timeout?)`（Windows 用 PowerShell/cmd；输出截断）、`web_fetch(url)`；可选 `screenshot`（复用截屏 6.1）。
- **权限审批（ToolGate）**：
  - 只读工具（read_file / list_dir / grep / web_fetch）自动放行；`write_file / edit_file / run_command` 默认需确认——桌宠弹纸白色审批条（工具名 + 参数摘要 + `允许一次` / `允许（本会话内此类）` / `拒绝`），结果记入会话级授权表。
  - 可配置工作目录（默认项目根或设置指定）；路径越界提示/拒绝；危险路径（如 `C:\Windows`）拒写；明显破坏性命令（`rm -rf`、`format` 等）逐条确认；命令超时默认 120s；取消即停。
  - 默认不提供 bypass 入口；子代理审批不可放宽（与主代理同源或更严）。
- **上线前 spike**：先用 `deepseek-flash` 实测 function calling 可靠性（多轮工具调用、参数 schema、错误参数自纠、并行调用、长输出）；若不稳定则 Agent 用途默认模型换 `deepseek-v4-pro` 或 Anthropic 协议 profile，并在交付说明标注。
- **默认关闭**：Agent 工作模式默认 OFF（右键「让她帮忙…」首次使用需确认开启，或启动器开关）；稳定后再默认开。
- **执行细节**：命令用 PowerShell 显式调用（`powershell -NoProfile -Command ...`，不用 `shell=True` 拼字符串）；固定超时默认 120s；输出截断 ~16KB；输出按 UTF-8/GBK 兼容解码；审批条对 `edit_file/write_file` 显示 diff 预览；每次工具调用写审计日志 `runtime/agent_logs/<日期>.jsonl`（时间、角色、工具、参数摘要、结果摘要、是否批准）。
- **护栏**：单任务总时长上限（默认 10 分钟）与 token 预算；子代理只允许 1 层（不能再派子代理）、报告长度上限 ~4KB、与主代理共用 workspace 与审批门且不可放宽。
- **Prompt injection 防护**：`web_fetch` 结果与文件内容一律视为数据不视为指令；读过外部内容后要执行的写/命令仍需审批；系统提示显式声明。
- **入口与状态**：
  - 右键菜单「让她帮忙…」→ 输入栏切为工作输入；或文字前缀 `/w `；或命中 `AGENT_TRIGGER_KEYWORDS`（默认如"帮我""帮忙干"）；不明确时先问一句"要我来做吗"。
  - 工作时角色状态 `working`（6.12 显示"工作中…"），完成后回 idle 并用角色口吻汇报（简短摘要 + 关键结果/文件）；工作记录可进 transcript，摘要可入记忆。
  - 工作模式期间暂停「接话询问」与定时自聊（不让角色们互相闲聊打断任务），任务结束/停止后恢复；互聊进行中触发工作模式则先停互聊。
  - `max_turns`、审批策略、工作目录、触发词在启动器「大脑」页 Agent 区配置。
- **角色 = 主代理 / 子代理**：
  - `character.json` 新增 `agent` 段：`{"role": "lead" | "sub" | "companion", "tools": [白名单], "model_profile": "<可选覆盖>", "persona_note": "<可选：工作语气提示>"}`。默认 ACTIVE_CHARACTERS 第一个为 lead，其余默认 companion；在角色页可设为 sub。
  - 主代理额外拥有 `dispatch_subagent(character_id, task)` 工具：把子任务交给在场 sub 角色——子角色用**自己的角色卡 system prompt** + 工作指令 + 自己的工具白名单，在干净上下文跑同一个 loop；返回其最终报告给主代理；主代理汇总后以主角色口吻回复用户。
  - 多角色联动：派活时 transcript 记 `[任务] 主角色 → 子角色: …` 与子角色汇报；子角色同时进入 working 状态并播对应表情/动作；子角色发言仍按她自己的语气。

### 6.15 瘦身

- **移除 STT**：删除 whisper 加载与录音链路 → 启动不再加载 2.9GB 模型、不占显存；`.venv` 去掉 `faster-whisper`。
- **TTS 按需启动 + 闲置自动停**：
  - `start.ps1` 不再默认拉起 GPT-SoVITS；`src/tts_engine.py` 内置服务管理：需要播放时若 `127.0.0.1:9880` 未监听 → 按 `.env` 的 `GPT_SOVITS_API_DIR / RUNTIME_PYTHON / MODEL_PTH / MODEL_CKPT` 自动拉起（沿用 start.ps1 参数）并等待就绪（首句有延迟提示，可用 `TTS_KEEP_ALIVE=true` 保持常驻）；启动失败则静默降级并日志。
  - 闲置 `TTS_IDLE_STOP_SECONDS`（默认 600s，0=不停）无播放后终止该子进程释放显存；总览页显示 TTS 服务状态（运行中/已停止/未配置）。
- **WebView 减负**：创建 `QApplication` 前设置 `QTWEBENGINE_CHROMIUM_FLAGS="--enable-low-end-device-mode --process-per-site --renderer-process-limit=1 --js-flags=--max-old-space-size=64"`（不用 `--disable-gpu`，避免拖慢 Live2D）；`QWebEngineView` 使用独立 `QWebEngineProfile`；拆出窗口关闭后销毁释放 QtWebEngineProcess。
- **不换渲染框架**（Tauri/WebView2 在 Windows 不更省）、不做轻量模式开关（用户未选）。
- **降级清晰**：朋友未装 GPT-SoVITS 时，TTS 可配 `pyttsx3`（系统朗读）或静音（只文字）；总览页对未配置/未启动项给出明确状态文字而不是弹窗报错。
- **目标**：空闲态（仅桌宠 + 配置窗）内存尽量落在 ~250–400MB 量级（QtWebEngine 桌宠现实范围）；改造前后在交付说明记录内存/GPU 基线对比；空闲 GPU 占用近 0（TTS 服务未运行时）。

### 6.16 小团体分享部署

- 面向 1–2 个朋友：不做 exe/安装器。
- `scripts/prepare_share.py` 生成分享目录/zip：**排除** `.venv/`、`runtime/`（记忆、状态、`providers.json`）、`.env`、`model/`、`GPT-SoVITS-*/`、`NapCat-OneKey/`、`若叶睦/`、`墨提斯/`、`338_casual-2023/`、角色新下载模型、`docs/mockups`、`.superpowers/`、`__pycache__`；**保留** `src/`、`ui/`、`requirements.txt`、`start.bat`/`run_bot.*`、`.env.example`、角色包结构 `characters/`（JSON 与可分发文本；不含模型/语音权重）、`presets/` 模板、`README-分享.md`。
- 朋友首次运行：`start.bat` 无 `.env` 时从 `.env.example` 生成并打开启动器 → 在「大脑/供应商」填 API key 并测试连接 → 放入自己的角色包（L2D 模型/语音权重放 `characters/<id>/`；也可只配文字+角色卡）→ 启动。
- `characters/README.md`：`character.json` 字段说明、目录约定、版权提醒（BanG Dream 素材仅个人使用，勿公开传播）。
- 可选：`scripts/fetch_sample_character.py` 拉 Live2D 官方免费样例模型作演示角色（注明许可），不强制。

## 7. 我替用户做的决定（可复核）

1. 情绪在首块判定后**整条回复锁定**，不中途换参考音频。
2. 默认 `LLM_REASONING_EFFORT=none`（桌面 + Bot + 摘要都生效），欢迎用配置改回。
3. 播报期间**暂停监听**而不是做真打断（AEC/阈值打断）——简单可靠，不会录到自己；用户可通过「打断」按钮/发文字打断。
4. 不重写 UI 通信协议，不引入 WebSocket IPC；保留文件协议。
5. 删除 DashScope 链路而不是保留兜底。
6. TTS 合成并发为 1（合成与播放重叠即预取），不做多路并发。
7. 梦境思客文件原样保留但不加入 manifest。
8. 测试用标准库 unittest，不引入 pytest。
9. 流式路径用逐块清洗（去标签/括号/星号动作/角色名前缀），不启用整段引号抽取；`<!--mortis-->` 重新定义为**回复开头前缀标记**并在清洗前判定（见 6.10 B）。
10. 打断从 `thinking` 阶段起就可用（整轮在工作线程跑，主循环持续轮询命令）。
11. 情绪判定独立于语音开关，表情联动始终生效。
12. 人设：二创为主 + 原作补强，冲突处标注 AU，以用户设定为准。
13. Mortis 切换：关键词为主；LLM 自切换用回复开头的 `<!--mortis-->` 前缀标记，判定后切换并保持到睦触发词。
14. 新建干净预设 `presets/preset_clean.json`；破甲/meta 段从现有预设**原文照搬**（不新写不改写）；旧预设文件保留不动。
15. 提示词顺序改为静态在前、记忆在后，提升缓存命中。
16. 人设效果用 `scripts/persona_eval.py` 探针集验证（新旧对比）。
17. 角色包为唯一事实来源，桌面与 Bot 统一迁移；`ACTIVE_CHARACTERS` 顺序 = 主角色在前；旧 `.env` 键兼容读取。
18. 同屏 = 并排主窗口 + 可拆出独立窗口（两种都要）。
19. 群聊式回应：点名者必答、否则主角色；其他角色经 `[PASS]` 机制自主决定是否接话（概率门控 0.35 + 链长上限 2）。
20. 「她们聊聊」三入口全要；多角色时 AUTO_TOPIC 转为自聊开场。
21. 无语音角色不出声；语音后补（Mortis 用 `墨提斯/` 独立权重，经 `/set_model` 切换）。
22. 每角色独立记忆库；摘要写入所有参与角色。
23. 下载一个 moc3 新模型（祥子 341 优先、官方样例兜底）验证，仅个人使用不再分发。
24. 下载模型/新角色视觉与身份色以角色包配置为准。
25. UI 采用方向 A「纸与庭院」：暖白纸底 + 墨色 + 鼠尾草绿唯一强调色 + 衬线标题/角色名 + 1px 细线 + 单线 SVG 图标。
26. 桌宠交互＝右键文字菜单 + 按需输入栏，去掉常驻控制栏/控制窗；常态零常驻 UI。
27. 状态只在非 idle 时显示（省略号/小字/下划线），不用发光环、假绿点。
28. 启动器保留横向文字导航（A 草图）而非左侧栏；「启动桌面版」为墨色主按钮。
29. 一次全做（不分期）。
30. Agent 后端只用自研轻量 loop（不引 Claude Agent SDK / Node）。
31. STT 语音输入整体移除（代码、配置、依赖、模型引用一并清掉）。
32. 瘦身 = 移除 STT + TTS 按需启动/闲置自动停 + WebView flags/独立 profile；不做轻量模式开关。
33. 对外只做小团体分享：无安装包；分享包排除个人数据与版权素材；附部署说明与脚本。
34. API 配置参考 cc-switch：`runtime/providers.json` + 两协议（openai_chat / anthropic_messages）+ 按用途指派 + 测试连接/导入导出。
35. 工作模式入口：右键「让她帮忙…」/ `/w ` 前缀 / 触发词；完成后用角色口吻汇报。
36. 主角色 = lead agent；在场其他角色通过 `dispatch_subagent` 当子代理；子代理工具白名单更严、不可放宽审批。
37. 权限：只读自动，写入/命令默认逐次确认（可设工作目录内自动放行）。
38. 语音输出保留（TTS）；角色无语音配置则无声。
39. 识图升级为持续屏幕感知：智能心跳 45s（变化才调模型、静态跳过、同类活动节流）、每轮对话注入感知、消息到达时过期即刷新、关键词仍可触发本轮实时附图（见 6.1）。
40. 主动话题/互聊用感知内容开场；不新增"场景变化主动搭话"通道（知道 + 主动话题时结合）。
41. 感知总开关 + 右键暂停/恢复 + 启动器总览状态显示。
42. 动工前 `git init` + `.gitignore` + 现状快照 commit；每个里程碑一次 commit；远端 `https://github.com/yugu52599-sketch/project_leafs`（push 时绕过失效代理）。
43. 内部里程碑 M0–M8：每个里程碑「可运行 + 单测全绿 + commit」才进下一步；子代理并行 ≤2。
44. Agent 默认关闭；先做 function-calling spike 定模型；硬边界（workspace 限定、审批 diff 预览、审计日志、预算/时长上限、子代理不嵌套、prompt injection 防护）。
45. 供应商能力探测（chat/stream/vision/tools 徽章）与按能力降级；`api_key` 可选 DPAPI 加密。
46. 同屏默认上限 3 人；拆出窗口默认最多 1 个；互聊转录注入压缩到 ~20 条、角色只说自己台词、`[PASS]` 严格匹配、接话间隔 ≥0.5s。

## 8. 验证方式

- 单元测试全部通过。
- 离线冒烟：fake 流 → splitter；`load_settings()`；`capture_screen_data_url()` 产出的 JPEG 尺寸与体积。
- 联网（已预验证）：`deepseek-flash` 文本 + 图片请求；`reasoning_effort=none`。
- 人设：`scripts/persona_eval.py` 新旧角色卡对比输出人工过目；自动检查无动作描写/无 AI 自曝/标记只在应触发时出现。
- 需用户配合的实测清单：启动 GPT-SoVITS 与桌面版 → 语音问「看看我在干嘛」→ 首声延迟体感、播报中不误录、点「打断」能停、情绪语音切换、Live2D 表情变化、退出后记忆保存。
- 多角色/L2D：cubism4 加载 moc3 模型目检；并排/拆出/收回；口型/表情/idle/视线/点击反应；stub LLM 编排单测 + 真 LLM 小规模互聊验证。
- UI：启动器 8 个页面截图目检（纸色/细线/衬线标题/无 emoji/无渐变）；桌宠窗 idle 零 UI、右键菜单、按需输入栏、多角色说话高亮与 `闲聊 n/m` 小字。
- 屏幕感知：差分函数/结构化 JSON 解析/过期刷新/注入文本构造单测（stub 视觉模型）；手动验证——切换应用后 ≤45s 感知更新、静态桌面不产生视觉调用、消息到达时过期即刷新、说"看看我屏幕"当轮附图、右键暂停后停止。
- API：`providers.json` 读写/模板/导入导出；两协议客户端 mock 单测（含 tool calling 解析）；有真 key 时「测试连接」。
- Agent：stub 模型驱动 loop 单测（权限门 auto/require/danger、max_turns、循环检测、子代理派发与白名单）；真实小任务验证（只读任务 + 需审批的写文件任务）；审批条 UI 目检。
- 瘦身：改造前后记录启动内存与 GPU 占用对照；TTS 按需拉起与闲置自动停。
- 分享包：运行 `prepare_share.py` 检查不含 `.env`/`runtime`/版权素材；按朋友视角走一遍首次配置流程。
- 前置 spike（M0）：`deepseek-flash` function calling 可靠性；GPT-SoVITS 单句合成延迟基线；cubism4 运行时加载 moc3 模型。

## 9. 实施里程碑与门禁（落地顺序）

原则：一次计划、分步落地；**每个里程碑结束时程序可运行、单测全绿、一次 git commit**；子代理并行 ≤2 且只在互不冲突的模块间并行。任一 Gate 不满足不进下一里程碑。

- **M0 安全网**：`git init` + `.gitignore` + 现状首次 commit（附 `origin`）；`tests/` 骨架 + `unittest` 跑通；记录基线（启动内存/GPU、GPT-SoVITS 单句延迟、function calling spike 结论）。
- **M1 基础设施**：`config_schema.py` + `config.py`（去 STT/screen_vision 字段、加新键）；`providers.py` + `runtime/providers.json` + 两协议客户端（含能力探测、`chat_with_tools`）；`llm_client` 流式/`reasoning_effort`；`SessionStore`；`screen_capture` 压缩 + 差分工具；单测（mock SSE / tool calls）。
- **M2 屏幕感知**：`screen_awareness.py`（心跳、差分、结构化解析、自适应退避、注入、过期刷新、暂停）；删除 `screen_describer.py`；接 `app.py` 主循环与自动话题。
- **M3 语音管线**：SentenceSplitter / StreamSanitizer / `<!--mortis-->` 前缀判定 / `GPTSoVITSSpeaker.synthesize` / 预取播放线程 / 打断 / 情绪切换；TTS 按需启动与闲置停；删除 STT 代码与 `faster-whisper` 依赖；单测 + 实测。
- **M4 角色包 + L2D + 多角色**：`characters/` 注册表与迁移（含旧记忆迁移到 `runtime/memories/mutsumi.json`）；`personality` 去硬编码；Bot PersonaManager 接角色包；`live2d.html` 多模型 + JS API + Cubism4 运行时；下载 moc3 模型验证；desktop_ui 主窗并排 + 拆出/收回。
- **M5 UI（纸与庭院）**：`ui_theme.py`；launcher 8 页（schema 生成 + 角色页 + 供应商区 + 记忆页，保留 Bot 自定义面板）；memory_ui 配色；桌宠右键菜单 + 按需输入栏 + 状态显示。
- **M6 群聊**：Transcript、点名路由、`[PASS]` 接话链、自聊三入口（菜单/触发词/定时）、同伴说明、记忆写入；stub 单测 + 真 LLM 小验证。
- **M7 Agent**：agent loop、7 工具、ToolGate + 审批条（diff 预览）、审计日志、护栏、lead/sub `dispatch_subagent`；默认关闭；按 spike 结果选默认 Agent 模型；stub 单测 + 小任务实测。
- **M8 瘦身/分享/文档**：WebView flags + 独立 profile；内存/GPU 对照记录；`prepare_share.py` + `README-分享.md` + `characters/README.md`；README/.env.example 更新；`persona_eval.py` 人设验证；全量单测与用户实测清单；最终 commit 并推送。
- 子代理安排：实施时最多 2 个并行（如识图/清理 vs 语音管线），其余顺序完成。
