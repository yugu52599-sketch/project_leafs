# Project Leaf

**若叶睦 × AI 桌面助手** — Live2D 桌宠 + 多角色同屏群聊 + 持续屏幕感知 + 可自配 API 的 Agent 工作台。

运行在 Windows 桌面：她有自己的 Live2D 形象、语音、记忆；能一直知道你在做什么，能和同屏的其他角色像真人一样互相接话，也能用工具帮你干活。

> 界面风格：纸与庭院（暖白纸底、墨色文字、鼠尾草绿强调、衬线标题；桌宠常态零常驻 UI，右键出文字菜单）。

---

## 她能做什么

- **持续屏幕感知**：后台智能心跳（默认每 45 秒，画面变化才调视觉模型）理解「用户正在做什么 / 当下应用 / 关键细节 / 状态倾向」；每轮对话自然带上，聊天时像在旁边看着你；定时话题用你正在做的事开场。右键可随时「暂停/恢复感知」。
- **文字对话 + 流式语音播报**：输入文字 → 流式回复 → 分句 → 边合成边播（默认 `rvc`：edge-tts 基础语音 → 本地 RVC 换成角色音色；也可切回 `gpt_sovits` / `pyttsx3`）；随时可打断。**语音输入（STT）已移除**（打字更好用）。
- **Live2D 桌宠**：角色说话时头顶出现纸面对话气泡（打字机、悬停暂停、长文本内滚动）；角色本体直接拖动、悬停出胶囊按钮、右键完整菜单、空白处鼠标穿透、位置与大小记忆、滚轮/菜单缩放；可拆出独立窗口；表情/idle 动作联动情绪，口型按音频包络驱动，视线跟随鼠标；支持 Cubism 2 `.moc` 与 Cubism 3/4 `.moc3`。
- **多角色同屏 + 人类式群聊**：同屏多个角色（并排或拆出独立窗口）；你说话时点名者必答、其他角色「听得到」并自主决定要不要接话（`[PASS]` 机制，带概率与链长上限）；「她们聊聊」支持右键菜单 / 触发词（你们聊聊…）/ 定时自动三入口。
- **双人格（睦 / Mortis）**：关键词切换（小莫/墨提斯… ↔ 小睦/若叶睦/黄瓜…）；强烈情绪下模型可以把 `<!--mortis-->` 放在回复最开头自行切换（保持到下次睦触发词）。
- **情绪语音**：按回复情绪（normal / excited / cold / doubt）调整语音：RVC 改 edge-tts 语速/音调，GPT-SoVITS 切换参考音频（`EMOTION_VOICE_ENABLED`）。
- **角色包（睦 / 祥子 / 初华 / 海铃 / 若麦 / 真奈）**：`characters/<id>/character.json` 统一管理角色卡、世界书、预设、Live2D、语音、触发词、Agent 角色；桌面与 QQ Bot 共用。
- **API 供应商自由配置**：参考 cc-switch 的 profile 管理（名称 / 协议 `openai_chat` 或 `anthropic_messages` / Base URL / API Key / 模型），对话 / Agent / 视觉 / 摘要分别指派；「测试连接」输出 chat / stream / vision / tools 能力徽章。
- **Agent 工作模式（默认关闭）**：只由桌宠「帮忙」按钮 / 右键「让她帮忙…」唤起（点击后在弹出的输入框里直接写任务；聊天里说「帮我…」不会触发，正常聊天不受影响）；自研轻量循环（读/写/编辑文件、列目录、grep、PowerShell 命令、网页抓取）+ 权限审批条（写入/命令需确认，编辑显示 diff）+ 审计日志；主角色是主代理，可把子任务派给在场且设为 `sub` 的子代理角色。
- **记忆防丢失**：每轮会话落盘 `runtime/session_history.json`，崩溃后下次启动自动补摘要；每角色独立记忆。
- **瘦身**：启动只加载桌宠与配置，不加载 STT，不再自动拉起 GPT-SoVITS（首次播报按需启动，闲置 10 分钟自动停止）；QtWebEngine 减负 flags + 独立 profile。
- **QQ 群聊机器人（可选）**：OneBot v11 / NapCatQQ；多机位人设从角色包读取，可热切换；群聊上下文、按群记忆摘要、群图片识别直接交主模型。
- **无黑框 + 内置控制台**：根目录 `Project Leaf.exe` 双击启动，启动器/主程序/桌宠/QQ Bot/语音服务全程不弹命令行；悬停胶囊「控制台」展开纸面面板（使用指南 + 实时 `app.log` + 输入条，等价于原控制台 stdin）；日志写入 `runtime/logs/`。气泡会随文字自动变大，双击气泡可「啪」地收起。

## 快速开始

```powershell
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. 配置（复制模板后填写，或用图形化启动器）
copy .env.example .env
python -m src.launcher      # 图形化配置与启动（或直接双击根目录唯一的 launch.bat）
# 在启动器里点「启动桌面版」启动主程序；「保存并启动 QQ Bot」启动 QQ Bot（需先开 NapCatQQ）
# 装好 .venv 后，日常可直接双击根目录的 Project Leaf.exe（无控制台窗口）；
#   exe 只是启动壳：.venv\Scripts\python.exe scripts\build_launcher_exe.py 可重新生成
#   （首次需 launch.bat 创建 .venv，之后不弹黑框）

# 3.（可选）RVC 语音：一键安装官方 RVC 仓库 + 独立 py3.12 环境 + ffmpeg + HuBERT/RMVPE（幂等，可重试）
.venv\Scripts\python.exe scripts\setup_rvc.py
# 模型 .pth/.index 放到 characters/<id>/rvc/（ASCII 文件名），character.json 的 voices[].rvc 指向它
```

最低配置：在 `.env` 或启动器「大脑 → 供应商」里填你的 API（如 DeepSeek：`https://api.deepseek.com`、模型 `deepseek-flash`）。

### 操作方式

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
| 让她帮忙 | 点胶囊「帮忙」或右键「让她帮忙…」→ 在弹出的输入框里直接写任务（需先在启动器「大脑 → Agent」启用 Agent）；聊天里说「帮我…」不会触发 Agent；写文件/命令前弹审批条 |
| 打断 | 播报中右键「打断」/输入栏按钮变「停止」，或输入新文字（气泡立即消失） |
| 退出 | 右键「退出」，或控制台/输入条 `q` |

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
GROUP_CHAT_TURN_GAP=0.8            # 相邻发言间隔（秒），等上一句语音播完后再算

# 语音（仅输出）
TTS_PROVIDER=rvc                   # rvc（默认）| gpt_sovits | pyttsx3
RVC_URL=http://127.0.0.1:9890      # 本地 RVC 服务（按需自动拉起，闲置自动停）
RVC_DEVICE=cuda:0
EDGE_TTS_VOICE=zh-CN-XiaoxiaoNeural
EMOTION_VOICE_ENABLED=true
TTS_IDLE_STOP_SECONDS=600          # 闲置自动停 TTS 服务；0=不停
# 切回 GPT-SoVITS 时：TTS_PROVIDER=gpt_sovits + GPT_SOVITS_URL / API_DIR / RUNTIME_PYTHON / MODEL_PTH / MODEL_CKPT
# 桌宠大小：PET_SCALE=1.0（0.6–1.8；滚轮/菜单调整后记在 runtime/pet_window.json）

# 群聊提示词（「她们聊聊」的开场/接话/点名回答/瞟一眼屏幕、接话等指令）都在
# prompts/group_chat.json，可直接用文本编辑器修改，保存后重启桌面版生效；
# 启动器「大脑」页的「角色互聊」下方也有「打开提示词文件」按钮。

# Agent（默认关闭）
AGENT_ENABLED=false
AGENT_REQUIRE_APPROVAL=true
```

### 成人向角色扮演（NSFW）

- `NSFW_MODE=true`（默认）：把 `prompts/nsfw_override.txt` 作为**系统提示词最后一段**追加到桌面、QQ Bot 和所有角色卡的提示词末尾，覆盖角色卡/预设中“只写台词、遇到敏感话题带过、回避亲密内容”等收敛规则；关闭时恢复原行为。
- 覆盖层可在 [prompts/nsfw_override.txt](prompts/nsfw_override.txt) 直接编辑，保存后重启桌面版/QQ Bot 生效。它沿用 dsh-purge 的注入方式：独立注入文件 + 末尾强化段 + 对原优先级的改写。
- 仍需注意：模型供应商（如 DeepSeek 官方接口）可能有自己的服务端内容审核；若请求被供应商直接拦截，换供应商或本地模型才能解决。


已移除的旧键（`STT_PROVIDER`、`FASTER_WHISPER_*`、`SCREEN_VISION_*`、`AUTO_VOICE_TRIGGER`、`VOICE_*` 等）会被安静忽略。

## 角色包与版权

- `characters/<id>/character.json` 是唯一事实来源，说明见 `characters/README.md`。
- **《BanG Dream!》角色 Live2D 模型、语音参考音频、GPT-SoVITS 权重、RVC 训练模型（`characters/<id>/rvc/`、`RVC/`）等素材仅限个人学习使用，请勿公开传播或商用**；这些目录不进 git、不进分享包。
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
