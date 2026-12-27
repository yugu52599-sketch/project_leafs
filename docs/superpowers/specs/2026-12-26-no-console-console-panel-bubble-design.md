# 无黑框启动 + L2D 控制台 + 气泡改造 设计

日期：2026-12-26 · 分支：overhaul

## 意图

桌宠日常使用时一直露着命令行黑框显得简陋；用户希望像正常桌面软件一样双击 exe 启动，并在角色上有一个可展开的「控制台」面板（教程 + 日志 + 输入），同时把对话气泡做大、随文字增长，并支持双击收起。

## 目标

1. **无黑框**：双击根目录 `Project Leaf.exe` 启动启动器；启动器/主程序/桌宠/QQ Bot 以及按需启动的 GPT-SoVITS、RVC 服务全部不弹控制台窗口。
2. **控制台面板**：悬停胶囊新增「控制台」图标；点击后从图标位置从小到大展开一个纸与庭院风格窗口，内含「使用指南」「运行日志」页签和底部常驻输入条，输入等同于以前控制台 stdin（普通文字、`/w 任务`、`你们聊聊`、`q`）。
3. **气泡**：宽度上限 340px；文字越多气泡自动变高（优先向上，空间用完后向下盖过头部，最多约窗口高 56%，再长内部滚动）；双击气泡播放「破裂」动画并收起当前气泡，不打断语音。

## 非目标

- 不把 Python / PySide6 / QtWebEngine 全量打进 exe（仍使用 `.venv`；GPT-SoVITS / RVC 仍需各自环境）。
- 不改角色卡、预设、世界书、群聊提示词。
- 不改变右键菜单结构（控制台入口只在悬停胶囊）。
- 不新增 `.env` 配置项。

## 约束

- 个人使用限制：模型权重、角色 Live2D、RVC 不进分享包（沿用现有 gitignore / prepare_share）。
- 纸与庭院视觉风格（暖白纸底、墨色文字、鼠尾草绿强调、衬线标题），不做成黑底终端。
- 兼容仍从终端运行（`launch.bat` / `python -m src.app`）：有控制台时保持原 stdout 行为。

## 方案与取舍

- 启动：选「隐藏控制台 + 小 exe 启动壳」（已由用户确认）。全量 PyInstaller 打包体积 300MB+、资源路径脆弱且仍需外部 TTS 环境；`.vbs`/快捷方式不是 exe 观感。
- 控制台窗口：原生 Qt QWidget（新增 `src/console_window.py`），不引入第二个 QtWebEngineView，避免内存与闪烁风险；复用桌面 UI 已有的 `runtime/desktop_ui_commands.jsonl` 命令通道，不新增 IPC。
- 气泡：参考 Sakura 的「按内容测高、锚点固定、向上扩展后滚动」、Aliya_pet 的「先测量再自适应」与 dsh-capyreporter 的「双击关闭、不打断进行中任务」。定位用 `top` 计算：默认底边贴头顶上方 `topY + 12`；内容超高后 `top` 夹在 6px，向下延伸最多 56% 窗口高。

## 组成部分

### 1. 隐藏启动（`src/win_launch.py`）
- `gui_python()`：优先同目录 `pythonw.exe`。
- `hidden_flags()`：Windows `CREATE_NO_WINDOW`。
- `spawn_python(args, log_name, cwd)`：`[gui_python, -u, *args]`，stdin=DEVNULL，stdout/stderr 追加到 `runtime/logs/<log_name>`（utf-8，超 1MB 轮转为 `.old`），env 加 `PYTHONIOENCODING=utf-8`，`CREATE_NO_WINDOW`。
- `notify_error(title, text)`：无控制台（stdin 非 tty）时用 `MessageBoxW` 弹窗，否则 print。
- 接入点：`launcher._on_save_and_launch`（app.log）、`_on_save_and_launch_bot`（bot.log）、`app._start_desktop_ui`（desktop_ui.log）、`desktop_ui` 打开设置（launcher.log）、`tts_manager._default_launch`（`creationflags=hidden_flags()`）。日志：`runtime/logs/{app,launcher,bot,desktop_ui}.log`。
- `scripts/launcher_stub.py` + `scripts/build_launcher_exe.py` → 根目录 `Project Leaf.exe`（PyInstaller onefile windowed，图标 `assets/leaf.ico` 由 Pillow 生成）。stub：找 `.venv\Scripts\pythonw.exe`，缺失弹窗提示先跑 `launch.bat`；否则静默启动 `-m src.launcher`。`launch.bat` 保留。

### 2. 主程序（`src/app.py`）
- 桌面 UI 命令新增 `{"type": "console_input", "text": "..."}`：在空闲循环与 worker 循环中与 stdin 相同地 `parse_input` 处理。
- 每 ~3s 写 `runtime/app_heartbeat`（内容为 epoch 秒），供控制台显示「主程序运行中」。
- 启动失败（无 API Key / 无角色包）时 `notify_error` 弹窗。

### 3. 控制台窗口（`src/console_window.py` + `desktop_ui.py` + `live2d.html`）
- `live2d.html` 胶囊新增 `console` 按钮（终端图标 `>_`，提示「控制台」，位于「更多」之前），点击走 bridge `action(id, "console")`。
- `desktop_ui._handle_action("console")` → 懒创建 `ConsoleWindow`，`expand_from(QCursor.pos())`：从锚点附近约 55% 尺寸 + 透明度 0 → 100% 尺寸 240ms OutCubic；位置/尺寸夹在屏幕可用区域并记忆到 `runtime/console_window.json`。
- 窗口：标题栏区域（「控制台」衬线标题 + 状态徽章「● 主程序运行中 / ○ 主程序未启动」+ 说明）；QTabWidget 两页：
  - 使用指南：卡片式 HTML 教程（和她们说话、她们互聊、`/w 任务`、打断、双击收气泡、常用指令、设置）。
  - 运行日志：QPlainTextEdit 只读，300ms 轮询 `runtime/logs/app.log` 增量（处理截断/轮转、utf-8 半个字符），最多 600 行，贴底才自动滚动；无日志时显示提示。
  - 底部输入条 `›` + QLineEdit + 发送按钮（发送后切到日志页、保留 ↑/↓ 历史）。写入 `{"type":"console_input","text":...}` 到命令文件。
- 纯逻辑（指南数据、命令 JSON 行、`LogTail`、`clamp_console_rect`、`heartbeat_fresh`）与 Qt 解耦，便于单测。

### 4. 气泡（`ui/live2d.html`）
- CSS：`max-width: min(340px, calc(100% - 16px))`，`padding: 10px 14px 11px`，字号 14px/1.6；去掉固定 112px max-height。
- JS：`layout()` 记录每个角色 `geom {topY, h}`；`positionBubble(id)` 设 `maxHeight = max(96, round(h*0.56))`，`top = max(6, topY + 12 - bubble.offsetHeight)`；在 layout / startSpeak / 打字 tick / finishTyping 调用；变化时 `reportHits()`。
- 双击：`.bubble` dblclick → `burstBubble(id)`：停计时器、RT 置空、清除选区，加 `.bursting`（缩放+淡出 260ms）并在 slot 生成 8 片小纸屑飞散 320ms，结束移除 `.show`；新回复 `startSpeak` 先取消 burst。单击/悬停行为不变。

## 测试

- 新增 `tests/test_win_launch.py`、`tests/test_console_window.py`；更新 `tests/test_live2d_assets.py`、`tests/test_ui_protocol.py`（pill 5 个按钮）、`tests/test_tts.py`（Popen creationflags）；静态校验 live2d.html 新行为。
- 全量 `unittest discover -s tests`；编译 exe 并用 probe 模式验证 stub 解析出的命令；离屏冒烟控制台窗口构造（若环境允许）。

## 执行者对打包的说明

- PyInstaller 仅作为本地打包工具安装到 `.venv`，不加入 `requirements.txt`。
- 构建脚本可重复执行；`build/` 加入 `.gitignore`，根目录 exe 作为产物保留。
