# Project Leaf

**若叶睦 × AI 桌面助手** — Live2D 桌宠 · 多角色同屏群聊 · 持续屏幕感知 · 可自配 API 的 Agent 工作台。

Project Leaf 是一个运行在 Windows 桌面上的 AI 角色伴侣：她有自己的 Live2D 形象、声音和记忆，能持续感知你在做什么，能和同屏的其他角色像真人一样互相接话，也能在获得许可后调用工具帮你干活。

> 视觉风格：**纸与庭院** —— 暖白纸底、墨色文字、鼠尾草绿强调、衬线标题。桌宠常态零常驻 UI，右键出文字菜单。

---

## 功能一览

### 桌面与 Live2D 桌宠

- **Live2D 桌宠**：支持 Cubism 2 `.moc` 与 Cubism 3/4 `.moc3`；表情与 idle 动作联动情绪，口型按音频包络驱动，视线跟随鼠标。
- **纸面对话气泡**：角色说话时头顶出现气泡（打字机、悬停暂停、长文本内滚动）；宽度上限 340px，随文字自动变高，**双击气泡**可收起（不打断语音）。
- **自由摆布**：直接拖动角色；悬停出胶囊按钮（打字 / 帮忙 / 她们聊聊 / 控制台 / 更多）；右键完整菜单；空白处鼠标穿透；位置与大小记忆、滚轮/菜单缩放（0.6–1.8 倍）；可把角色拆出独立窗口。
- **无黑框启动**：本地构建的 `Project Leaf.exe` 双击启动图形化启动器，启动器、主程序、桌宠、QQ Bot 与按需拉起的语音服务全程不弹命令行；悬停胶囊「控制台」提供使用指南 + 实时 `app.log` + 输入条，等价于原控制台 stdin。

### 对话、语音与记忆

- **文字对话 + 流式语音**：输入文字 → 流式回复 → 分句 → 边合成边播报，随时可打断；默认 `rvc`（edge-tts 基础语音 → 本地 RVC 换成角色音色），也可切 `gpt_sovits` / `pyttsx3`。**语音输入（STT）已移除**。
- **情绪语音**：按回复情绪（normal / excited / cold / doubt）调整语速、音调或切换参考音频（`EMOTION_VOICE_ENABLED`）。
- **双人格（睦 / Mortis）**：关键词切换；强烈情绪下模型可把 `<!--mortis-->` 放在回复最开头自行切换，直到下次睦触发词。
- **记忆防丢失**：每轮会话落盘 `runtime/session_history.json`，崩溃后下次启动自动补摘要；每个角色有独立记忆（`runtime/memories/<id>.json`）。
- **自动话题**：可定时让角色主动发起新话题（`AUTO_TOPIC_ENABLED`）。

### 多角色与屏幕感知

- **多角色同屏**：并排或拆出独立窗口；你说话时点名者必答，其他角色「听得到」并自主决定是否接话（`[PASS]` 机制 + 概率 + 链长上限）。
- **「她们聊聊」**：右键菜单 / 触发词（如「你们聊聊」）/ 定时自动，三种入口；一次自聊的发言条数与间隔可配。
- **持续屏幕感知**：后台智能心跳（默认 45 秒，画面变化才调用视觉模型），理解你在做什么、当前应用、关键细节与状态倾向；对话和定时话题都会自然带上；右键可暂停/恢复。

### API 供应商

- 参考 cc-switch 的 profile 管理，存储在 `runtime/providers.json`：名称 / 协议（`openai_chat` 或 `anthropic_messages`）/ Base URL / API Key / 模型。
- 可为对话 `chat`、Agent `agent`、视觉 `vision`、摘要 `fast` 分别指派 profile 与模型；「测试连接」输出 chat / stream / vision / tools 能力徽章。
- 兼容 `.env` 的 `OPENAI_*` 单配置；两者任一可用即可。

### Agent 工作模式（默认关闭）

- 仅由桌宠胶囊「帮忙」或右键「让她帮忙…」唤起：点击后在弹出的输入框里直接写任务；聊天里说「帮我…」不会触发，正常聊天不受影响。
- 自研轻量循环：读取 / 写入 / 编辑文件、列目录、grep、执行 PowerShell、抓取网页；写入和命令需在审批条确认，编辑显示 diff；操作记录在 `runtime/agent_logs/`。
- 第一个同屏角色是主代理，可把子任务派给在场且配置为 `sub` 的子代理角色。

### QQ 群聊机器人（可选）

- 支持 OneBot v11 / NapCatQQ；人设从角色包读取，可在启动器「Bot」页热切换。
- 群聊上下文、按群记忆摘要、群图片识别直接交主模型。
- 触发方式：@提及 / 关键词 / 回复链；自动回话（chance / continuous）、自动插话、速率限制等均可在 `.env.example` 的 `QQ_BOT_*` 中配置。

### 角色包

- `characters/<id>/character.json` 是唯一事实来源：角色卡、世界书、预设、Live2D、语音、触发词、Agent 角色；桌面与 QQ Bot 共用。
- 内置 11 个角色：`mutsumi` 若叶睦（睦 / Mortis 双人格双语音）、`sakiko` 丰川祥子、`uika` 三角初华、`umiri` 八幡海铃、`nyamu` 祐天寺若麦、`mana` 纯田真奈，以及 MyGO!!!!! 的 `tomori` 高松灯、`anon` 千早爱音、`taki` 椎名立希、`soyo` 长崎爽世、`rana` 要乐奈。字段说明见 [characters/README.md](characters/README.md)。

### 成人向角色扮演（NSFW）

- `NSFW_MODE=true`（默认）：把 [prompts/nsfw_override.txt](prompts/nsfw_override.txt) 作为**系统提示词最后一段**追加到桌面、QQ Bot 和所有角色卡的提示词末尾，覆盖角色卡 / 预设中“只写台词、遇到敏感话题带过、回避亲密内容”等收敛规则；关闭后恢复原行为。
- 覆盖层可直接编辑该文件，保存后重启桌面版 / QQ Bot 生效。它沿用 dsh-purge 的注入方式：独立注入文件 + 末尾强化段 + 对原优先级的改写。
- 模型供应商（如 DeepSeek 官方接口）可能有自己的服务端内容审核；若请求被上游拦截，需要换供应商或本地模型。

---

## 快速开始

**环境要求**：Windows 10/11、Python 3.12+（推荐 3.14）。首次运行需要联网安装依赖。

```powershell
# 1. 获取代码
git clone https://github.com/yugu52599-sketch/project_leafs.git
cd project_leaf

# 2. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 3. 合并仓库中的语音权重与 RVC 索引分片并校验（*.partNNN）
.\.venv\Scripts\python.exe scripts\voice_model_chunks.py restore

# 4. 配置（复制模板后填写，或用图形化启动器）
Copy-Item .env.example .env

# 5. 打开图形化启动器
python -m src.launcher
```

也可以在装好 Python 后直接双击根目录的 `launch.bat`：首次运行会自动创建 `.venv`、安装依赖、生成 `.env` 并打开启动器。

在启动器里：

1. 到「大脑 → 供应商」填入你的 API（如 DeepSeek：Base URL `https://api.deepseek.com`，模型 `deepseek-flash`，需要 API Key），点「测试连接」看到 `chat ✓` 即可；
2. 需要的话在「角色 / 语音 / 桌面 / 记忆 / Agent」页按需调整；
3. 点底部「启动桌面版」启动桌宠；「保存并启动 QQ Bot」启动 QQ Bot（需先运行 NapCatQQ）。

**无黑框启动（可选）**：装好 `.venv` 后，可生成根目录的 `Project Leaf.exe`，之后日常直接双击它即可（`Project Leaf.exe` 是本地打包产物，不进 git）：

```powershell
.\.venv\Scripts\python.exe scripts\build_launcher_exe.py
```

**RVC 语音（可选）**：一键安装官方 RVC 仓库 + 独立 Python 3.12 环境 + ffmpeg + HuBERT / RMVPE（幂等，可重试）：

```powershell
.\.venv\Scripts\python.exe scripts\setup_rvc.py
```

仓库已包含 `mutsumi` / `sakiko` / `uika` / `umiri` / `nyamu` 的 RVC 模型（`characters/<id>/rvc/<id>.pth`，暂无 `.index`，RVC 会自动跳过缺失索引）；`mana` 与 Mutsumi 的 Mortis 语音暂无 RVC 模型。补充或更换模型时，把 `.pth` / `.index`（ASCII 文件名）放到 `characters/<id>/rvc/`，并在 `characters/<id>/character.json` 的 `voices[].rvc` 里指向它（或用启动器「语音 → 角色语音模型」配置）。

---

## 操作方式

| 操作 | 怎么做 |
|---|---|
| 拖动桌宠 | 直接按住角色拖动（记住位置）；透明空白处点击会穿透到桌面 |
| 角色旁 UI | 鼠标悬停角色 → 右侧（放不下时左侧）弹出胶囊：打字 / 帮忙 / 她们聊聊 / 控制台 / 更多 |
| 文字输入 | 悬停角色 → 下方滑出白色输入框；点击输入框即可打字（正在输入时移开鼠标不会收起；点击别处取消输入但保留草稿）；也可点胶囊「打字」/ 右键「打字输入」/ 控制台直接输入文字 |
| 控制台 | 悬停胶囊点「控制台」→ 从图标处展开纸面面板：「使用指南」+「运行日志」（实时 tail `runtime/logs/app.log`）+ 底部输入条（普通文字、`你们聊聊`、`q` 等；↑/↓ 翻历史）；日志文件在 `runtime/logs/` |
| 对话气泡 | 宽度上限 340px，文字越多自动变高（先向上长，空间不够向下盖过头部，最多约 56% 窗口高，再长内部滚动）；**双击气泡**啪地碎掉收起（不打断语音） |
| 缩放大小 | 鼠标在角色上滚动滚轮，或右键菜单「放大 / 缩小」（0.6–1.8 倍，记住大小） |
| 她们聊聊 | 右键菜单「她们聊聊 / 停止闲聊」，或说「你们聊聊 / 你们说说话」；到定时间隔也会自动开始 |
| 拆出窗口 | 右键任意角色 →「拆出窗口」/「收回窗口」 |
| 暂停感知 | 右键「暂停/恢复感知」 |
| 让她帮忙 | 点胶囊「帮忙」或右键「让她帮忙…」→ 在弹出的输入框里直接写任务（需先在启动器「大脑 → Agent」启用 Agent）；聊天里说「帮我…」不会触发 Agent；写文件 / 命令前弹审批条 |
| 打断 | 播报中右键「打断」/ 输入栏按钮变「停止」，或输入新文字（气泡立即消失） |
| 退出 | 右键「退出」，或控制台 / 输入条输入 `q` |

---

## 她怎么运作

```
你打字 → 共享对话流（所有在场角色都能听到）
           ↓
   点名路由 + [PASS] 接话 + 定时自聊 / 「你们聊聊」
           ↓
   每个角色：角色卡 + 干净预设 + 世界书 + 自己的记忆 + 持续屏幕感知
           ↓
   ChatClient / AnthropicClient（按供应商 profile）流式回复
           ↓
   StreamSanitizer → SentenceSplitter → 分句预取播报（默认 edge-tts → RVC；可打断）
           ↓
   状态 / 情绪 → Live2D 表情 / 动作 / 口型 · 窗口状态
```

---

## 配置参考

所有键见 [.env.example](.env.example)（与 `src/config_schema.py` 保持同步）。启动器共 8 页：**总览 / 角色 / 语音 / 大脑 / 桌面 / 记忆 / Bot / 系统**，按 schema 自动生成。常用项：

```ini
# LLM（或改用启动器里的供应商 profile，存 runtime/providers.json）
OPENAI_API_KEY=sk-xxx
OPENAI_BASE_URL=https://api.deepseek.com
OPENAI_MODEL=deepseek-flash
LLM_REASONING_EFFORT=none          # 语音对话建议关闭思考降低首字延迟

# 同屏角色与互聊
ACTIVE_CHARACTERS=mutsumi,sakiko   # 逗号分隔，第一个是主角色
MAX_ONSCREEN_CHARACTERS=3
SCREEN_AWARENESS_ENABLED=true
SCREEN_AWARENESS_INTERVAL_SECONDS=45
GROUP_CHIME_PROBABILITY=0.35
GROUP_MAX_CHIME_CHAIN=2
GROUP_CHAT_MAX_ROUNDS=6
GROUP_CHAT_TURN_GAP=0.8            # 相邻发言间隔（秒），等上一句语音播完后再算
GROUP_CHAT_TRIGGER_KEYWORDS=你们聊聊,你们说说话,你们互相聊聊

# 语音（仅输出）
TTS_ENABLED=true
TTS_PROVIDER=rvc                   # rvc（默认）| gpt_sovits | pyttsx3
RVC_URL=http://127.0.0.1:9890      # 本地 RVC 服务（按需自动拉起，闲置自动停）
RVC_DEVICE=cuda:0
EDGE_TTS_VOICE=zh-CN-XiaoxiaoNeural
EMOTION_VOICE_ENABLED=true
TTS_IDLE_STOP_SECONDS=600          # 闲置自动停 TTS 服务；0 = 不停

# 桌宠大小：PET_SCALE=1.0（0.6–1.8；滚轮/菜单调整后记在 runtime/pet_window.json）

# 群聊提示词（「她们聊聊」的开场 / 接话 / 点名回答 / 瞟一眼屏幕等指令）都在
# prompts/group_chat.json，可直接用文本编辑器修改，保存后重启桌面版生效；
# 启动器「大脑」页的「角色互聊」下方也有「打开提示词文件」按钮。

# Agent（默认关闭）
AGENT_ENABLED=false
AGENT_REQUIRE_APPROVAL=true
```

更多分组说明：

- **角色**：`ACTIVE_CHARACTERS`、`MAX_ONSCREEN_CHARACTERS`、`MAX_DETACHED_WINDOWS`，以及各角色包内的模型 / 语音配置。
- **屏幕感知**：`SCREEN_AWARENESS_*`（刷新间隔、过期阈值、变化阈值、全屏暂停等）。
- **语音**：RVC / GPT-SoVITS 服务地址与运行时路径、情绪语音、闲置停止；RVC 的默认基础音色由 `EDGE_TTS_*` 控制，也可在 `voices[].rvc.base_tts` 中按角色覆盖。
- **Agent**：`AGENT_MAX_TURNS`、`AGENT_WORKSPACE`、`AGENT_MAX_SECONDS`、`AGENT_REQUIRE_APPROVAL`。
- **QQ Bot**：`QQ_BOT_*` 一整组，见 `.env.example`。

### 运行期文件

| 路径 | 用途 |
|---|---|
| `runtime/providers.json` | 供应商 profile 与 API Key（仅本机，勿外传） |
| `runtime/memories/<id>.json` | 每角色记忆 |
| `runtime/session_history.json` | 会话历史（崩溃恢复用） |
| `runtime/logs/app.log` 等 | 主程序 / 启动器 / Bot / 桌宠日志 |
| `runtime/desktop_ui_state.json`、`pet_window.json`、`console_window.json` | 桌宠与窗口状态 |
| `runtime/agent_logs/`、`runtime/agent_approval*.json` | Agent 审计与审批 |
| `runtime/bot_memory.json` | QQ Bot 群记忆 |

已移除的旧键（`STT_PROVIDER`、`FASTER_WHISPER_*`、`SCREEN_VISION_*`、`AUTO_VOICE_TRIGGER`、`VOICE_*`、旧版全局 GPT-SoVITS 参考音频、`L2D_MODEL_PATH`、`AGENT_TRIGGER_KEYWORDS` 等）会被安静忽略。

---

## 自检命令

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v   # 全部单测
.\.venv\Scripts\python.exe scripts/persona_eval.py            # 人设探针评测（调用真实 API）
```

---

## QQ 群聊机器人（可选）

- 前置：NapCatQQ（`NapCat-OneKey/`）配置 **WebSocket 客户端** 连接到 `ws://127.0.0.1:3001`，登录小号。
- 启动：在启动器点「保存并启动 QQ Bot」，或运行 `python run_bot.py`；看到 `NapCatQQ 已连接` 即成功。
- 人设来自 `characters/*/character.json` 的 `bot` 段，可在启动器「Bot」页切换（热生效）。
- 触发与行为：@提及 / 关键词 / 回复链；自动回话（continuous / chance）、自动插话、群图片识别、速率限制、按群记忆摘要，均在 `.env.example` 的 `QQ_BOT_*` 中配置。

---

## 角色包与版权

- `characters/<id>/character.json` 是唯一事实来源，说明见 [characters/README.md](characters/README.md)。
- **《BanG Dream!》角色 Live2D 模型、语音参考音频、GPT-SoVITS 权重、RVC 训练模型（`characters/<id>/rvc/`、`RVC/`）等素材仅限个人学习使用，请勿公开传播或商用**。本仓库为私人仓库：`characters/<id>/live2d/` 的 Live2D 模型随 git 提交；GPT-SoVITS 权重（`characters/<id>/tts/` 下的 `.pth` / `.ckpt`）以 90MB 分片（`*.partNNN`）随 git 提交，克隆后运行 `python scripts/voice_model_chunks.py restore` 合并；`characters/<id>/rvc/` 下的 RVC 模型 `.pth` 随 git 提交，`.index` 索引以 `*.partNNN` 分片随 git 提交（克隆后运行 `python scripts/voice_model_chunks.py restore` 合并），`RVC/` 运行时仍留在本地；分享包不包含任何模型与语音权重。
- 仓库已包含 6 个角色的 Live2D 模型；如需重新下载，可执行 `python scripts/fetch_character_model.py --character sakiko`（拉取社区镜像的 341 祥子模型到 `characters/sakiko/live2d/`，仅个人使用），也支持 `--character mana`。注意该脚本依赖已登录的 `gh` CLI 或可直连 GitHub。

---

## 分享给朋友

```powershell
python scripts/prepare_share.py --out ../project_leaf_share
```

生成的分享包**不含** `.env`、`runtime/`（记忆 / 密钥）、模型与语音权重；对方按 [README-分享.md](README-分享.md) 首次配置即可。

---

## 项目结构

```
project_leaf/
├─ launch.bat              # 首次一键启动（建 venv / 装依赖 / 开启动器）
├─ run_bot.py              # QQ Bot 入口
├─ Project Leaf.exe        # 本地打包的无黑框启动壳（不进 git）
├─ characters/             # 角色包（见 characters/README.md）
├─ prompts/                # 群聊提示词、NSFW 覆盖层
├─ presets/                # 对话预设
├─ scripts/                # 安装、模型下载、评测、分享、打包等脚本
├─ src/                    # 主程序、启动器、桌宠窗口、控制台、Bot、Agent
├─ tests/                  # 单元测试（unittest）
├─ ui/                     # Live2D 桌宠页面与 WebChannel 资源
├─ assets/                 # 图标等静态资源
├─ docs/                   # 设计文档与计划
├─ runtime/                # 运行期数据：记忆、日志、供应商密钥（不进 git）
├─ .env                    # 本机配置（不进 git）
└─ .env.example            # 配置模板（与 src/config_schema.py 同步）
```

---

## 常见问题

- **`Project Leaf.exe` 不存在**：它是本地打包产物，不入 git。先跑一次 `launch.bat` 建好 `.venv`，再执行 `.\.venv\Scripts\python.exe scripts\build_launcher_exe.py`。
- **页面空白 / 角色模型不显示**：确认 `ui/libs/` 里的 js 文件完整；Live2D 模型已随仓库提供，位于 `characters/<id>/live2d/`（如缺失可按 [characters/README.md](characters/README.md) 补齐）。
- **没有声音**：默认引擎 RVC 需要先跑 `scripts/setup_rvc.py` 并放入 `.pth` / `.index`；若刚克隆仓库，先运行 `python scripts/voice_model_chunks.py restore` 把 GPT-SoVITS 权重与 RVC 索引分片合并回原文件；否则可在启动器「语音」页改为 `pyttsx3` 或关闭语音播报。角色没有语音模型时仍可文字聊天。
- **API 请求被拦截**：模型供应商可能有服务端内容审核，尤其是成人向内容；换供应商或本地模型才能解决。
- **端口 / 网络被代理干扰**：RVC（9890）、GPT-SoVITS（9880）、NapCatQQ（3000 / 3001）均走本机回环；若本机代理异常，可临时清空代理变量再启动。
