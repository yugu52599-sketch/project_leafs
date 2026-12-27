# 实施计划：无黑框启动 + L2D 控制台 + 气泡改造

1. `src/win_launch.py`：`gui_python / hidden_flags / rotate_log / log_path / spawn_python / notify_error`。
2. 接入隐藏启动：
   - `src/launcher.py`：`_on_save_and_launch`、`_on_save_and_launch_bot` 用 `spawn_python`。
   - `src/app.py`：`_start_desktop_ui` 用 `spawn_python`（日志 desktop_ui.log），启动失败 `notify_error`。
   - `src/desktop_ui.py`：`settings` 动作用 `spawn_python`。
   - `src/tts_manager.py`：`_default_launch` 的 `Popen` 加 `creationflags=hidden_flags()`。
3. `src/app.py`：处理 `console_input` 命令（idle / worker 两个循环）；3s 心跳写 `runtime/app_heartbeat`。
4. `src/console_window.py`：
   - 纯逻辑：`GUIDE_SECTIONS`、`guide_html()`、`console_command_payload()`、`LogTail`、`clamp_console_rect()`、`heartbeat_fresh()`。
   - `ConsoleWindow`（Qt）：页签、日志轮询、输入条、历史、展开/收起动画、几何记忆。
5. `src/desktop_ui.py`：`_ACTION_LABELS["console"]`、`_handle_action("console")`、`_open_console()`。
6. `ui/live2d.html`：胶囊新增控制台图标；气泡 CSS/JS 自适应；双击破裂动画与纸屑。
7. `src/ui_protocol.py`：`pill_buttons` 增加 console。
8. 测试：test_win_launch、test_console_window、更新 test_live2d_assets / test_ui_protocol / test_tts。
9. 打包：`scripts/launcher_stub.py`、`scripts/build_launcher_exe.py`、`assets/leaf.ico`；安装 PyInstaller 构建 `Project Leaf.exe`；probe 验证。
10. README 更新；全量测试；`.gitignore` 加 `build/`。
