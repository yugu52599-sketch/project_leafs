# 2026-12-26 桌宠气泡 / 现代交互 / RVC 语音接入 设计

## 1. 意图与为什么

桌宠目前"能用但不像一个成熟桌面伴侣"：

1. 角色说话时屏幕上没有任何台词展示，需要盯着黑窗口看 `[AI]` 输出。
2. 桌面窗口只能拖顶部一条 42px 的隐形拖动条；角色本身拖不动，角色旁边也没有任何可点的 UI。原因是 `QWebEngineView` 把鼠标事件交给了 Chromium 页面，Qt 层覆盖的 `mousePressEvent/mouseMoveEvent` 收不到事件。对比市面开源桌宠（Sakura、VCPChat DeskPet、dsh-pet-live2d、ymhyyds/DesktopPet 等），通行交互是：**角色本体直接拖、悬停时角色旁展开紧凑按钮、右键完整菜单、头顶对话气泡、空白区域鼠标穿透、位置记忆**。
3. 语音目前依赖 GPT-SoVITS。用户准备改用自己下载的 RVC 模型（`D:\度盘下载\两团RVC语言模型.zip`，下载中）。**RVC 是音色转换（voice conversion），不是 TTS**，需要一层基础语音先把文字读出来；用户已选定 **edge-tts 在线语音** 作为基础层，RVC 负责换成角色音色。

## 2. 目标 / 非目标

**目标**

- 角色说话时，在角色头顶显示「纸与庭院」风格的对话气泡（台词文本、打字机效果、说完自动淡出、悬停暂停、多角色各自独立、无语音角色同样显示）。
- 重构 L2D 桌宠交互：删掉隐形拖动条；角色本体拖动（带点击/拖动阈值）；悬停角色旁出现紧凑胶囊按钮；右键保留完整菜单；左键打开输入条并锚定到被点的角色；窗口透明空白处鼠标穿透；记住上次窗口位置。
- 新增 `rvc` 语音引擎：edge-tts 生成基础语音 → 本地 RVC 服务转换成角色音色；常驻本地推理服务（按需启动、闲置停止）；模型放在 `characters/<id>/rvc/`；启动器可配置、可试听；保留 GPT-SoVITS 作为可切换选项。

**非目标**

- 不做口型/视线驱动（仍为遗留项）、不做贴边吸附/托盘图标/窗口缩放手柄。
- 不做流式气泡（回复生成完整后由 `speak_fn` 一次性拿到文本，打字机动画负责"活"的感觉）。
- 用户自己的消息不进气泡；系统日志、屏幕感知内容不进气泡；Agent 的最终汇报走 `speak_fn`，因此会正常进气泡。
- 不删除 GPT-SoVITS 代码与目录，不改 QQ Bot 的语音链路。
- 不做模型下载/解压 GUI；模型导入由我一次性处理（压缩包下载完成后解压、重命名、填 `character.json`）。

## 3. 约束与既定决策

- 视觉延续「纸与庭院」：`ui_theme.COLORS` 的 paper/ink/accent/border 色，衬线体用于气泡正文，无常驻控件。
- UI 交互事件走页面 JS + `QWebChannel` → Qt（不再依赖 Qt 层 WebView 鼠标事件）。
- 空白穿透用 Windows `WS_EX_TRANSPARENT` 切换 + 全局光标轮询 + 页面上报命中矩形；提供环境变量 `PET_CLICK_THROUGH=false` 可一键退回"整窗接收鼠标"。
- RVC 用官方仓库 `RVC-Project/Retrieval-based-Voice-Conversion-WebUI`（当前 main 面向 Python 3.12 x64，RTX 4050 6GB → torch 2.7.1+cu118），独立环境放在 `RVC/`（gitignore，不进分享包），由 `scripts/setup_rvc.py` 幂等安装。
- 基础语音用户已选 edge-tts（在线、免费）。
- 个人模型/权重只放本地 `characters/<id>/rvc/`（gitignore、分享排除）；API key 等安全约束沿用现状。
- 测试沿用 stdlib `unittest`，保持 234 个现有测试全绿；子代理最多 2 个并行，不开蜂群。

## 4. 方案与取舍

### 4.1 对话气泡

| 方案 | 取舍 |
|---|---|
| **页面 DOM 气泡（选）** | 在 `live2d.html` 里用 HTML/CSS 渲染，天然跟随模型布局、同风格、可悬停/滚动/动画，不增加原生窗口。 |
| 独立 Qt 气泡窗口 | 多窗口需要自己做跟随与层级，样式与 Web 风格割裂，焦点/遮挡问题多。 |
| Qt 画在窗口内的 overlay | `QWebEngineView` 是原生 GPU 表面，上面画 Qt 控件不可靠。 |

### 4.2 交互事件通道

| 方案 | 取舍 |
|---|---|
| **JS 指针事件 + QWebChannel（选）** | 事件到达的地方就是渲染现场；命中检测能用模型 bounds 与 DOM 矩形；Qt 只负责移动窗口和弹菜单。 |
| Qt 层事件覆盖 / eventFilter | 现状，被 Chromium 吞掉；即使挂 `focusProxy` 也与页面滚动/选字打架，脆弱。 |

### 4.3 空白区域穿透

| 方案 | 取舍 |
|---|---|
| **`WS_EX_TRANSPARENT` 切换 + 光标轮询 + 命中矩形（选）** | 开源桌宠通行做法（矩形轮询上报命中区）；任意形状、无残影；50ms 轮询开销极小；仅 Windows 生效，其他平台自动退化为整窗命中。 |
| 整窗接收鼠标（现状） | 简单但透明矩形挡住桌面点击，不"现代"。 |
| `SetWindowRgn` 异形窗 | 矩形拼出来是锯齿，且与 WebEngine 透明合成冲突。 |

### 4.4 RVC 运行方式

| 方案 | 取舍 |
|---|---|
| **官方 RVC 仓库 + 自写常驻推理服务（选）** | 维护活跃、依赖面向 py3.12；直接 `import` 其 `VC`/`Config` 复用已加载模型与提取器，避免 Gradio 开销；每次转换 ~1s 量级。 |
| `rvc-python` 包 + 自带 API server | 装起来最省事，但最后发版 2024-11，绑旧 torch、fairseq 在 py3.12 有坑。 |
| 每次调用 `infer/cli.py` 子进程 | 每次冷启动 ~15s，聊天不可用。 |

基础语音层：**edge-tts（已选）** > GPT-SoVITS 打底（已是角色音色，再叠 RVC 重复且更慢）> 本地开源 TTS 打底（又多一套模型与环境）。

## 5. 详细设计

### 5.1 状态协议与对话气泡

状态 JSON（`runtime/desktop_ui_state.json`）每个角色新增两个字段：

```json
"mutsumi": {"status": "speaking", "emotion": "normal", "voice": "mutsumi",
            "text": "晚上好。", "text_id": 7}
```

- `app.py`：`char_states[cid]` 增加 `text`、`text_id`（每次发言自增的整数）。`speak_fn` **一进来就先**写入 `text`/`text_id`、把状态置为 `speaking` 并 `push_state()`，**之后才**调用 `pick_speaker`（其中 `ensure_running` 在 RVC 冷启动时可能阻塞数十秒）。这样气泡和"说话中"指示立刻出现，不会卡在 `thinking`；语音晚几秒开始也没关系。结束置 `idle` 再 `push_state()`。无语音角色（sakiko）同样写入，因此也有气泡。
- 气泡显隐规则：**`status === "speaking"` 期间气泡常驻不自动收起**（长回复/冷启动等待都不会消失）；状态离开 `speaking` 后开始停留计时，`clamp(len(text)*150ms, 8s, 30s)` 后淡出；鼠标在气泡上时不计时，离开后重新计时；新的 `text_id` 立即替换旧台词；`clearLive2DBubble` 立即淡出。
- `desktop_ui._apply_state_payload`：按 `cid` 记录上次 `text_id`，变化时调用 `window.setLive2DBubble(cid, text)`；把 `chatting` 变化通过 `window.setLive2DChatting(bool)` 同步给页面（胶囊第三颗按钮随状态变化）。
- `interrupt` 命令在 `DesktopController._apply_window_commands` 中处理（该处才看得到命令）：收到后对所有角色调用 `window.clearLive2DBubble(cid)`，立刻清空气泡。
- 页面重新加载（拆出/收回窗口触发 `load_chars`）完成后，`_CharWindow.loadFinished` 触发控制器**重放当前状态**：重新下发 `status`/`emotion`/`chatting`，若该角色当前 `text` 非空则再次 `setLive2DBubble`（按 `text_id` 重放，忽略"已下发"缓存）。
- `live2d.html` 新增 `setLive2DBubble(id, text)` / `clearLive2DBubble(id)` / `setLive2DChatting(flag)`：
  - 结构：`.bubble`（纸卡片 `paper_raised`、1px `border`、圆角 10px、轻阴影）内含 `.bubble-name`（角色名，小号、角色 accent 色）与 `.bubble-text`（衬线体、ink 色、14px、行高 1.55），底部 CSS 小三角指向角色头顶；`.bubble` 允许 `pointer-events: auto`（悬停暂停、长文本内部滚动），其余命中外层。
  - 位置：以该角色槽位中心为轴、角色模型可见顶边（`model.getBounds().top`）为底，允许向上与头顶重叠约 12px；`max-width: min(240px, slotWidth - 16px)`；`max-height = clamp(72px, 可见顶边 + 12px, 160px)`，超出内部滚动（默认 360×500 窗口下约 3–4 行可见，长回复在气泡内滚动）。
  - 行为：新 `text_id` 到达 → 立即显示，打字机逐字揭示（约 30ms/字，超过 160 字直接全部显示）；其余规则见上。
  - 新气泡出现不改变窗口焦点（窗口本身不抢焦点）。

### 5.2 窗口布局与角色命中区

- `live2d.html` 布局调整：角色按高度占比 **80%** 缩放（取槽宽/画面适配的最小值），脚底对齐窗口底部（底部居中锚定），头顶上方自然留出约 20% 的"气泡区"（默认 360×500 单角色时模型可见顶边约在 y=100，正好容纳 3–4 行气泡）。名字标签保留左下，状态（thinking/working/approval）保留右上，仍用现有 `.slot-name` / `.slot-status` 样式。气泡的 `max-height` 由模型实际可见顶边算出（见 5.1），不做硬编码。
- 每个角色的命中矩形 = 模型 `model.getBounds()` 外扩 6px（模型未加载时退化为槽位 70% 宽、底部对齐的近似盒），与页面上的气泡、胶囊按钮 DOM 矩形合并，通过桥接 `setHitRects(json)` 上报给 Qt（布局/缩放/气泡显隐/胶囊显隐后 debounce 40ms 上报）。矩形坐标均为窗口内 CSS px。

### 5.3 交互通道：QWebChannel 桥

- `ui/libs/qwebchannel.js`：从已安装的 PySide6 自带资源复制一份（`_ensure_ui_libs` 负责补齐），页面 `<script>` 引入后 `new QWebChannel(qt.webChannelTransport, cb)`。
- `desktop_ui.py` 新增 `_LeafBridge(QObject)`（`@Slot` 方法），通过 `QWebChannel` 发布为 `leaf`：
  - `dragStart(str id)` / `dragBy(float dx, float dy)` / `dragEnd()`：拖窗用增量位移；Qt 侧累积浮点余数后 `win.move()`（规避 DPI 缩放下 `screenX` 绝对值误差）。
  - `charClick(str id)`：左键点击角色 → 打开输入条（现有 `_InputBar`），锚定到该角色槽位下方（`win.x() + slotCenter - w/2, win.y() + win.height() - 54`），占位符改为 `对 {角色名} 说…`，样式保持纸面。
  - `action(str id, str action)`：胶囊按钮 → 复用现有 `_handle_action`（`text_input` / `agent` / `group_chat` / `stop_chat`）。
  - `menu(str id)`：右键 → Qt 用 `QCursor.pos()` 作为弹出点显示现有 `QMenu`（`menu_actions` 不变）。页面全局监听 `contextmenu` 并 `preventDefault()`，Chromium 自带菜单永不出现（删除 Qt 层 `contextMenuEvent` 覆写后也不会有默认菜单）。
  - `setHitRects(str json)`：上报命中矩形（窗口内坐标）。
- `live2d.html` 指针处理：
  - `pointerdown` 落在角色命中区（非 DOM UI）→ `setPointerCapture`，记录起始点；累计位移 > 5 CSS px 进入拖动：发一次 `dragStart(id)`，之后每个 pointermove 用 `movementX/movementY`（失败回退 `screenX` 差值）发 `dragBy`；`pointerup` 若未进入拖动 → `charClick(id)`，否则 `dragEnd()`。拖动中不触发右键/点击。
  - 悬停：`pointermove` 落在角色命中区或胶囊内 → 目标角色进入激活态，约 140ms 后显示该角色的胶囊；离开（角色 ∪ 胶囊）约 350ms 后收起；拖动中不显示。
  - `contextmenu` → `menu(id)`（同上）。
- 删除 `_DragHandle` 与 `_DragWebView` 的 Qt 鼠标覆写；`_CharWindow` 不再创建拖动条。

### 5.4 悬停胶囊（角色旁 UI）

- 每个角色槽位一个 `.pill`：竖向排列 4 个圆形图标按钮，位置贴角色命中框右侧（若右侧超出槽位则放到左侧；两侧都放不下时——模型宽度接近槽宽——浮在槽位右上角、角色头部旁的空白处），垂直中心约在角色胸口高度。点击胶囊任一按钮后胶囊收起，且在指针离开角色命中区前不再自动弹出。
- 按钮（从上到下，内联 SVG 线性图标 + 悬停时出现的纸色小标签）：
  1. **打字**（气泡图标）→ `action(id, "text_input")`
  2. **帮忙**（星/工具图标）→ `action(id, "agent")`
  3. **她们聊聊 / 停止闲聊**（双气泡图标，随 `chatting` 状态换图标与动作）→ `action(id, "group_chat" | "stop_chat")`
  4. **更多**（⋯）→ `menu(id)`（打开完整右键菜单，含打断、拆出/收回、设置、暂停/恢复感知、退出）
- 视觉：`paper_raised` 92% 不透明、`border` 描边、胶囊圆角、轻阴影；出现动画 opacity + 平移 6px、160ms ease-out；按钮 hover 用 `hover` 色 + accent 图标色。无任何常驻显示，不挡角色。

### 5.5 空白点击穿透（Windows）

- `desktop_ui.py` 新增 `_ClickThroughWatcher`：
  - QTimer 50ms：`QCursor.pos()` → 转成窗口内坐标判断是否落在命中矩形并集内（角色、气泡、胶囊、输入条打开期间保持可交互）。
  - 状态变化时用 ctypes `GetWindowLongPtrW/SetWindowLongPtrW` 切换 `GWL_EXSTYLE(-20)` 的 `WS_EX_TRANSPARENT(0x20)`（保持 `WS_EX_LAYERED(0x80000)`）：不在命中区 → 透明穿透；进入命中区 → 取消穿透，让 Chromium 收到后续鼠标事件。
  - 拖动期间（`dragStart`→`dragEnd`）强制保持可交互；页面尚未上报命中矩形或未加载完成时整窗可交互（避免锁死）。
  - 非 Windows 平台或环境变量 `PET_CLICK_THROUGH=false` 时直接不启用（整窗可交互）。
  - 所有窗口（主窗、拆出窗）各自一个 watcher。

### 5.6 窗口位置记忆

- 拖动结束 400ms debounce 写 `runtime/pet_window.json`：`{"main": [x, y]}`。
- 启动时若 `L2D_WINDOW_X/Y` 为 -1 且存档存在，且坐标与任一屏幕可用区域有交集（否则钳制回屏内），则用存档坐标；显式配置坐标优先。
- 拆出窗口不跨重启记忆（拆出状态本身不持久化）。

### 5.7 RVC 语音引擎

#### 5.7.1 安装布局（`scripts/setup_rvc.py`，幂等）

- `RVC/`：`git clone --depth 1` 官方 RVC WebUI（加入 `.gitignore`）。
- `RVC/.venv`：`uv venv --python 3.12 RVC/.venv`；先装 `torch==2.7.1+cu118 torchaudio==2.7.1+cu118`（`--index-url https://download.pytorch.org/whl/cu118`），再 `-r RVC/requirments_cu118_py312.txt`。
- `RVC/ffmpeg.exe`、`RVC/ffprobe.exe`：从公开可信源下载静态构建放入（当前系统无 ffmpeg）。
- `RVC/assets/hubert_base/{config.json,preprocessor_config.json,pytorch_model.bin}`、`RVC/assets/rmvpe/rmvpe.pt`：从 HF `lj1995/VoiceConversionWebUI` 下载（失败可换 hf-mirror 镜像）。
- 脚本最后跑自检：`RVC/.venv/Scripts/python.exe -c "import torch; torch.cuda.is_available()"` 与 RVC 模块导入。
- `RVC/` 整个目录不进 git、不进分享包。

#### 5.7.2 常驻推理服务 `src/rvc_server.py`

- 由 RVC venv 的 python 启动：`RVC/.venv/Scripts/python.exe src/rvc_server.py --port 9890 --rvc-dir RVC --device cuda:0`，仅监听 `127.0.0.1`，stdout/stderr 重定向到 `runtime/rvc_server.log`。
- 启动时切到 `RVC/` 工作目录并设置 RVC 期望的环境变量，复用其 `configs.config` 与 `infer.vc.modules.VC`：初始化一次 `Config`，按模型路径缓存已加载的 `VC`（最多 2 个，LRU），HuBERT/RMVPE 由 RVC 内部全局缓存。
- 接口（stdlib `ThreadingHTTPServer`，全局锁串行推理）：
  - `GET /health` → `{"ok": true, "device": "cuda:0", "models": [...]}`。
  - `POST /convert`：`{"audio_wav_b64", "model_path", "index_path"?, "speaker_id", "pitch", "f0_method", "index_rate", "resample_sr", "rms_mix_rate", "protect", "filter_radius"}` → `audio/wav` 字节；失败返回 JSON `{"error": ...}` + 4xx/5xx。
  - 输入/输出都走 `runtime/rvc_tmp/` 下的 ASCII 临时文件（`vc_single` 需要文件路径），用完即删；索引路径必须为 ASCII（见 5.7.4 重命名）。
- 不做认证（仅本机回环），与现有 GPT-SoVITS 本地 API 同级信任边界。

#### 5.7.3 主程序接入

- `src/rvc_tts.py` 新增 `RVCSpeaker`：
  - `synthesize(text) -> (float32 ndarray, sr)`：① `edge-tts`（`edge_tts.Communicate`，配置 base voice/rate/pitch/volume）生成 mp3 → 用 `soundfile`（新版 libsndfile 支持 mp3；不可用则回退 ffmpeg）解码为 wav 字节（必要时重采样/单声道）；② POST 到 RVC `/convert`；③ 返回 wav 解码后的 numpy 音频。
  - `update_emotion(emotion_config)`：不做参考音频切换；按情绪给 edge-tts 语调微调（映射为纯函数：`excited`: rate +8%、pitch +4Hz；`cold`: rate −6%、pitch −3Hz；`doubt`: rate −2%、pitch +5Hz；`normal` 用配置默认值）。L2D 表情链路不变。
  - 情绪通路的门控（builder 检查结论）：`update_emotion` 仍走现有 `EMOTION_VOICE_ENABLED` + `VoicePipeline._apply_emotion` 链路，但要做三处小改让 RVC 真正生效：
    1. `emotion_detector.detect_emotion_for_voice` 的"最终兜底"分支返回 `detect_emotion(text)` 算出的真实情绪（现在固定返回 `"normal"`，导致没有参考音频表的角色如 sakiko 永远 normal）。
    2. `VoicePipeline._apply_emotion` 的调用条件从"有 `ref_wav`"放宽为"有 `ref_wav` 或 speaker 标记 `emotion_without_ref = True`"；GPT-SoVITS 行为不变，`RVCSpeaker` 设该标记。
    3. `.env` 的 `EMOTION_VOICE_ENABLED` 置为 `true`（RVC 只调语调、无参考音频风险；启动器里仍可关闭）。
  - 任何一层失败抛 `RuntimeError`（`[TTS] 合成失败：...`，与现有管线一致，只输出文字不崩）。
- `TTSManager` 扩展：
  - `ensure_running`：`tts_provider == "rvc"` 时检查 `/health`，不通则用 `RVC_RUNTIME_PYTHON` 拉起 `src/rvc_server.py` 并等待健康检查（默认 90s，首次启动需加载 torch/HuBERT/RMVPE）；`stop_if_idle` 复用现有闲置停止逻辑（`TTS_IDLE_STOP_SECONDS`、`TTS_KEEP_ALIVE`）。
  - `speaker_for(voice)`：`tts_provider == "rvc"` 时读取 `voice.rvc` 配置构造 `RVCSpeaker`；该 voice 无 `rvc` 配置则返回 `None`（本次只文字并打印一次提示）。
  - `gpt_sovits` 分支原样保留。
- `app.py`：`pick_speaker` 现在按 `tts_provider == "rvc"` 走 `ensure_running` + `speaker_for`；闲置循环提示文案通用化（"已停止 TTS 服务"）。
- 管线：`VoicePipeline` 的 `SentenceSplitter` 分句 + 预取队列（2）不变，于是"LLM 文本 → 分句 → [edge-tts → RVC]（后台线程）→ 顺序播放"自然成立。默认 `VoicePipeline` 走 `synthesize`。
- 启动器：`TTS_PROVIDER` 选项变为 `rvc / gpt_sovits / pyttsx3`（默认 `rvc`）；新增字段如下；`_on_preview_voice` 通过 `TTSManager` 对 rvc 也可试听（状态提示"正在确认 RVC 语音服务…"）；`_tts_settings` 补齐新字段。

新增/变更配置（`config_schema.py` + `.env.example` + `.env` + `Settings`）：

| 键 | 说明 | 默认 |
|---|---|---|
| `TTS_PROVIDER` | choices `("rvc", "gpt_sovits", "pyttsx3")` | `rvc` |
| `RVC_URL` | 本地 RVC 服务地址 | `http://127.0.0.1:9890` |
| `RVC_DIR` | RVC 仓库目录 | `RVC` |
| `RVC_RUNTIME_PYTHON` | RVC 环境解释器 | `RVC/.venv/Scripts/python.exe` |
| `RVC_DEVICE` | 推理设备 | `cuda:0` |
| `RVC_TIMEOUT` | 单次转换超时秒 | `120` |
| `EDGE_TTS_VOICE` | 默认基础音色 | `zh-CN-XiaoxiaoNeural` |
| `EDGE_TTS_RATE` | 默认语速 | `+0%` |
| `EDGE_TTS_PITCH` | 默认音调 | `+0Hz` |
| `EDGE_TTS_VOLUME` | 默认音量 | `+0%` |
| `TTS_IDLE_STOP_SECONDS` | 沿用（同时管 RVC 服务） | `600` |

#### 5.7.4 角色包与模型导入

- `VoiceConfig` 新增 `rvc: dict | None`（来自 `desktop.voices[].rvc`）。
- voice 的 `rvc` 配置形状：

```json
"rvc": {
  "model_path": "characters/mutsumi/rvc/mutsumi.pth",
  "index_path": "characters/mutsumi/rvc/mutsumi.index",
  "speaker_id": 0, "f0_up_key": 0, "f0_method": "rmvpe",
  "index_rate": 0.75, "rms_mix_rate": 0.25, "protect": 0.33, "filter_radius": 3,
  "base_tts": {"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "pitch": "+0Hz", "volume": "+0%"}
}
```

  缺省键回退到 `.env` 的全局值。
- `characters/mutsumi/rvc/`、`characters/sakiko/rvc/` 存放 ASCII 文件名的 `.pth`/`.index`（复制自压缩包并按角色重命名，规避 faiss 中文路径问题）；`.gitignore` 加 `characters/*/rvc/`，`scripts/prepare_share.py` 的排除规则加 `characters/*/rvc`。
- `characters/mutsumi/character.json`：`mutsumi` 与 `mortis` 两个 voice 补 `rvc` 段（压缩包里有的模型才填，缺的留空）。
- `characters/sakiko/character.json`：`voices` 新增一项 `{"id": "sakiko", "display_name": "祥子", "default": true, "trigger_keywords": [], "rvc": {...}}`。`trigger_keywords` 必须为空，避免污染主角色按关键词切换 `mutsumi/mortis` 语音的逻辑；`pick_speaker(cid)` 本来就按角色包取 voice，因此无需改 `app.py` 的切换逻辑。
- 压缩包下载完成（`D:\度盘下载\两团RVC语言模型.zip`）后：检查内容 → 对应 睦 / Mortis / 祥子 的模型复制进上述目录 → 逐个实测 `RVCSpeaker` 试听并调 `f0_up_key`、基础音色（睦用晓晓系、祥子/ Mortis 可按听感选小艺系或调音调参数），把最终值写回 `character.json`。

### 5.8 缩放桌宠大小（追加需求）

- 交互：鼠标在角色身上滚动滚轮 → 放大/缩小（每格 ±0.08）；右键菜单新增「放大」「缩小」（`zoom_in` / `zoom_out`，紧随「让她帮忙…」之后）。
- 缩放范围 `0.6–1.8`（`clamp_scale`），非法值回退 1.0。窗口基准尺寸 = `window_size_for(n, base)`（主窗）/ `base`（拆出窗）；实际尺寸 = `round(base * scale)`，即 Live2D 按窗口比例整体放大缩小，气泡/胶囊字号保持可读不变。
- 以**底边中点**为锚点缩放：新左上角 = `(x + (oldW-newW)//2, y + (oldH-newH))`，角色脚底位置不动。
- 持久化：与位置同一个 `runtime/pet_window.json`：`{"main": [x, y], "scale": 1.25}`；拖拽结束或缩放后 400ms debounce 写入。启动时存档里的 scale 优先（钳制到范围），没有存档则用配置 `PET_SCALE`（默认 `1.0`，`ui` 分组，启动器可改）。
- 实现：页面 `.char` 上 `wheel` 监听（非 passive，`preventDefault`）→ 桥接 `leaf.zoom(id, direction)`（+1 / −1）→ 控制器 `_handle_zoom(direction)` 调 `_set_scale` 对全部窗口按锚点 `setGeometry`，页面 `resize` 后自然重排并重新上报命中矩形。菜单 `zoom_in` / `zoom_out` 走 `_handle_action` → 同一个 `_handle_zoom`。

### 5.9 涉及文件

- `src/app.py`：状态写入 `text/text_id`；`speak_fn` 顺序（先气泡后取 speaker）；idle 文案；`pick_speaker` 的 rvc 分支。
- `src/voice_pipeline.py`、`src/emotion_detector.py`：5.7.3 的情绪门控三处小改。
- `src/desktop_ui.py`：桥、拖窗、点击/悬停动作、输入条锚定、位置记忆、点击穿透、气泡下发、移除拖动条。
- `ui/live2d.html`：气泡、胶囊、指针交互、命中矩形上报、布局留白。
- `ui/libs/qwebchannel.js`（新增，自动补齐）。
- `src/ui_protocol.py`：新协议纯函数（气泡停留时长、位置存档校验、胶囊动作表等）。
- `src/rvc_tts.py`（新增）、`src/rvc_server.py`（新增）、`src/tts_manager.py`、`src/tts_engine.py`（仅少量共享）。
- `src/config_schema.py`、`src/config.py`、`.env.example`、`.env`、`requirements.txt`（加 `edge-tts`）。
- `src/characters.py`、`characters/mutsumi/character.json`、`characters/sakiko/character.json`。
- `src/launcher.py`（试听与 settings）。
- `scripts/setup_rvc.py`（新增）、`scripts/prepare_share.py`、`.gitignore`、`README.md`、`README-分享.md`。
- `tests/`：新增 `test_rvc_tts.py`、`test_ui_bridge_logic.py`、`test_desktop_text_bubble.py`；更新 `test_ui_protocol.py`、`test_config_schema.py`、`test_characters.py`、`test_live2d_assets.py`、`test_launcher_logic.py`。

### 5.10 测试要点

- `ui_protocol`：气泡停留时长上下限；窗口位置/缩放存档校验（屏幕外钳制、显式配置优先）；胶囊动作随 chatting/角色数变化；缩放钳制与底边锚点。
- `desktop_ui`（纯逻辑 + 假页面）：`text_id` 变化才调用 `setLive2DBubble`；`interrupt` 调 `clearLive2DBubble`；`dragBy` 浮点累积与取整位移；命中矩形并集判定与穿透状态机；拖动期间锁定可交互。
- `rvc_tts`：`RVCSpeaker.synthesize` 请求体（model/index/参数/基础音色）与情绪语调映射；无 rvc 配置返回 None；`TTSManager.ensure_running/speaker_for/stop_if_idle` 的 rvc 分支（假请求/假进程）。
- `characters`：`VoiceConfig.rvc` 解析；sakiko voice 不产生关键词映射。
- `live2d_assets`：`qwebchannel.js` 存在、脚本顺序正确、无冲突 bundle。
- RVC 服务：在 RVC 环境装好后做一次真实冒烟（health + 转换一段 edge-tts 音频），不纳入单测。

## 6. 风险与应对

| 风险 | 应对 |
|---|---|
| QWebChannel 拖动延迟/卡顿 | 每帧只发一次 `dragBy`，Qt 直接 `move`；本地桥接延迟亚毫秒；实测若卡顿改为 `window.move` 累积批量。 |
| DPI 缩放下指针位移换算 | JS 用 `movementX/movementY`（回退 `screenX` 差值）并乘 `devicePixelRatio`，Qt 累积余数；实测验证。 |
| `qrc:` 的 qwebchannel.js 不能从 http 页面加载 | 直接把 JS 文件 vendor 到 `ui/libs/`。 |
| `WS_EX_TRANSPARENT` 与 WebEngine 透明窗口冲突/抖动 | 状态变化才切换；拖动期间锁定；提供 `PET_CLICK_THROUGH=false` 兜底；实测穿透与回穿。 |
| RVC 安装耗时长/网络不稳 | `setup_rvc.py` 幂等、可断点重试，支持镜像；放后台跑；torch cu118 约 2.5GB，磁盘 327GB 可用。 |
| 6GB 显存不足 | 只用一个 TTS 后端；闲置停止会终止进程；RVC 仅 1–2GB 占用。 |
| faiss 中文路径失败 | 角色模型目录与文件名全部 ASCII。 |
| RVC 模型版本（v1/v2）或文件损坏 | 逐个加载实测；失败的 voice 回退到"无语音/文字"，不影响主流程，并在日志明确报错。 |
| edge-tts 断网 | 合成抛错由管线捕获，只输出文字并打印原因；不阻塞对话。 |
| 压缩包尚未下载完 | 气泡/交互/RVC 运行时先做；模型接线等压缩包就绪后完成（或先留配置位）。 |

## 7. 留给实现者的小决定

- 胶囊按钮图标的具体 SVG 线稿与间距、气泡字号/阴影的细值（遵循 `ui_theme` 色板即可）。
- `qwebchannel.js` 在已安装 PySide6 中的确切路径；`soundfile` 解码 mp3 是否可用（否则用 `imageio-ffmpeg` 的 ffmpeg 或 RVC 目录的 ffmpeg）。
- RVC 仓库 `Config`/`VC` 的确切签名与所需环境变量（克隆后读源码确认）。
- 压缩包内容与角色映射、各模型最终 `f0_up_key` 与基础音色参数（试听调）。
