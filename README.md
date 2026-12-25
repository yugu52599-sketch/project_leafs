# Project Leaf

**若叶睦 × AI 桌面助手** — Live2D 桌宠 + 多角色同屏群聊 + 持续屏幕感知 + 可自配 API 的 Agent 工作台。

运行在 Windows 桌面：她有自己的 Live2D 形象、语音、记忆；能一直知道你在做什么，能和同屏的其他角色像真人一样互相接话，也能用工具帮你干活。

> 界面风格：纸与庭院（暖白纸底、墨色文字、鼠尾草绿强调、衬线标题；桌宠常态零常驻 UI，右键出文字菜单）。

---

## 她能做什么

- **持续屏幕感知**：后台智能心跳（默认每 45 秒，画面变化才调视觉模型）理解「用户正在做什么 / 当下应用 / 关键细节 / 状态倾向」；每轮对话自然带上，聊天时像在旁边看着你；定时话题用你正在做的事开场。右键可随时「暂停/恢复感知」。
- **文字对话 + 流式语音播报**：输入文字 → 流式回复 → 分句 → GPT-SoVITS 边合成边播；随时可打断。**语音输入（STT）已移除**（打字更好用）。
- **Live2D 桌宠**：可拖动、可拆出独立窗口；表情/idle 动作联动情绪，口型按音频包络驱动，视线跟随鼠标；支持 Cubism 2 `.moc` 与 Cubism 3/4 `.moc3`。
- **多角色同屏 + 人类式群聊**：同屏多个角色（并排或拆出独立窗口）；你说话时点名者必答、其他角色「听得到」并自主决定要不要接话（`[PASS]` 机制，带概率与链长上限）；「她们聊聊」支持右键菜单 / 触发词（你们聊聊…）/ 定时自动三入口。
- **双人格（睦 / Mortis）**：关键词切换（小莫/墨提斯… ↔ 小睦/若叶睦/黄瓜…）；强烈情绪下模型可以把 `<!--mortis-->` 放在回复最开头自行切换（保持到下次睦触发词）。
- **情绪语音**：按回复情绪切换 normal / excited / cold / doubt 参考音频（`EMOTION_VOICE_ENABLED`）。
- **角色包**：`characters/<id>/character.json` 统一管理角色卡、世界书、预设、Live2D、语音、触发词、Agent 角色；桌面与 QQ Bot 共用。
- **API 供应商自由配置**：参考 cc-switch 的 profile 管理（名称 / 协议 `openai_chat` 或 `anthropic_messages` / Base URL / API Key / 模型），对话 / Agent / 视觉 / 摘要分别指派；「测试连接」输出 chat / stream / vision / tools 能力徽章。
- **Agent 工作模式（默认关闭）**：自研轻量循环（读/写/编辑文件、列目录、grep、PowerShell 命令、网页抓取）+ 权限审批条（写入/命令需确认，编辑显示 diff）+ 审计日志；主角色是主代理，可把子任务派给在场且设为 `sub` 的子代理角色。
- **记忆防丢失**：每轮会话落盘 `runtime/session_history.json`，崩溃后下次启动自动补摘要；每角色独立记忆。
- **瘦身**：启动只加载桌宠与配置，不加载 STT，不再自动拉起 GPT-SoVITS（首次播报按需启动，闲置 10 分钟自动停止）；QtWebEngine 减负 flags + 独立 profile。
- **QQ 群聊机器人（可选）**：OneBot v11 / NapCatQQ；多机位人设从角色包读取，可热切换；群聊上下文、按群记忆摘要、群图片识别直接交主模型。

## 快速开始

```powershell
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. 配置（复制模板后填写，或用图形化启动器）
copy .env.example .env
python -m src.launcher      # 图形化配置：供应商 / 角色 / 语音 / 大脑 / Agent 等
python -m src.app           # 启动桌面版（或双击 start.bat / launch.bat）
python run_bot.py           # 可选：启动 QQ Bot（需先开 NapCatQQ）
```

最低配置：在 `.env` 或启动器「大脑 → 供应商」里填你的 API（如 DeepSeek：`https://api.deepseek.com`、模型 `deepseek-flash`）。

### 操作方式

| 操作 | 怎么做 |
|---|---|
| 文字输入 | 桌宠右键「打字输入」弹出输入栏；或控制台直接输入文字 |
| 她们聊聊 | 右键菜单「她们聊聊」，或说「你们聊聊 / 你们说说话」；到定时间隔也会自动开始 |
| 拆出窗口 | 右键任意角色 →「拆出窗口」/「收回窗口」 |
| 暂停感知 | 右键「暂停/恢复感知」 |
| 让她帮忙 | 输入 `/w 任务`（需先在启动器「大脑 → Agent」启用 Agent）；写文件/命令前弹审批条 |
| 打断 | 播报中右键/输入栏按钮变「停止」，或输入新文字 |
| 退出 | 右键「退出」，或控制台 `q` |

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
   StreamSanitizer → SentenceSplitter → GPT-SoVITS 分句预取播报（可打断）
           ↓
   状态/情绪 → Live2D 表情/动作/口型 · 窗口状态
```

## 配置参考

所有键见 `.env.example`（与 `src/config_schema.py` 保持同步），启动器 8 页（总览 / 角色 / 语音 / 大脑 / 桌面 / 记忆 / Bot / 系统）按 schema 生成。要点：

```ini
# LLM（或改用启动器里的供应商 profile，存 runtime/providers.json）
OPENAI_API_KEY=sk-xxx
OPENAI_BASE_URL=https://api.deepseek.com
OPENAI_MODEL=deepseek-flash
LLM_REASONING_EFFORT=none          # 语音对话建议关闭思考降低首字延迟

# 同屏角色与互聊
ACTIVE_CHARACTERS=mutsumi          # 逗号分隔，第一个是主角色；可加 sakiko 等
SCREEN_AWARENESS_ENABLED=true
SCREEN_AWARENESS_INTERVAL_SECONDS=45
GROUP_CHIME_PROBABILITY=0.35
GROUP_MAX_CHIME_CHAIN=2

# 语音（仅输出）
TTS_PROVIDER=gpt_sovits            # 或 pyttsx3
GPT_SOVITS_URL=http://127.0.0.1:9880
EMOTION_VOICE_ENABLED=true
TTS_IDLE_STOP_SECONDS=600          # 闲置自动停 TTS 服务；0=不停

# Agent（默认关闭）
AGENT_ENABLED=false
AGENT_REQUIRE_APPROVAL=true
```

已移除的旧键（`STT_PROVIDER`、`FASTER_WHISPER_*`、`SCREEN_VISION_*`、`AUTO_VOICE_TRIGGER`、`VOICE_*` 等）会被安静忽略。

## 角色包与版权

- `characters/<id>/character.json` 是唯一事实来源，说明见 `characters/README.md`。
- **《BanG Dream!》角色 Live2D 模型、语音参考音频、GPT-SoVITS 权重等素材仅限个人学习使用，请勿公开传播或商用**；这些目录不进 git、不进分享包。
- 模型下载：`python scripts/fetch_character_model.py --character sakiko`（拉取社区镜像的 341 祥子模型到 `characters/sakiko/live2d/`，仅个人使用）。

## 分享给朋友

```powershell
python scripts/prepare_share.py --out ../project_leaf_share
```

生成的分享包**不含** `.env`、`runtime/`（记忆/密钥）、模型与语音权重；对方按 `README-分享.md` 首次配置即可。

## 自检命令

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v   # 全部单测
.\.venv\Scripts\python.exe scripts/persona_eval.py            # 人设探针评测（调用真实 API）
```

## QQ 群聊机器人（可选）

- 前置：NapCatQQ（`NapCat-OneKey/`）配置 **WebSocket 客户端** 连接到 `ws://127.0.0.1:3001`，登录小号。
- 启动 `run_bot.py`，看到 `NapCatQQ 已连接` 即成功。
- 人设来自 `characters/*/character.json` 的 `bot` 段，可在启动器「Bot」页切换（热生效）。
- 触发：@提及 / 关键词 / 回复链；自动回话（continuous / chance）、自动插话、群图片识别、速率限制、按群记忆摘要均在 `.env.example` 的 `QQ_BOT_*` 配置。
