# 最终检查记录（Task 28）

日期：2026-12-26

## 自动化检查（已完成）

- 单元测试：`.venv\Scripts\python.exe -m unittest discover -s tests -v` → **212+ 全绿**（覆盖 config schema/加载、SessionStore、截图压缩与 dhash、providers、双协议 LLM 客户端与能力探测、屏幕感知与注入、SentenceSplitter/StreamSanitizer/mortis 前缀、TTS synthesize/按需服务管理、VoicePipeline、角色包加载与自识别文案、人设/回复清洗、Bot PersonaManager、Live2D 资源与 JS API 字符串、desktop_ui 协议/菜单/窗口尺寸、ui_theme/EnvFile、launcher collect_updates、群聊编排、app 输入解析、Agent 工具/权限/循环/子代理/审批协议、WebView flags、分享包过滤、人设卡与干净预设、persona_eval 检查、.env.example 与 schema 一致）。
- 无头冒烟：`QT_QPA_PLATFORM=offscreen` 创建 Launcher 并切换 8 页通过；`app.py` / `desktop_ui.py` / `launcher.py` 编译通过。
- 分享包：`scripts/prepare_share.py` 实测生成 116 个文件，确认不含 `.env` / `runtime` / 模型 / 权重。
- 人设探针：`scripts/persona_eval.py` 用真实 API 跑了 14 条探针 → **0 条格式违规**（详见 `docs/plans/persona-eval-output.txt` / `.json`）。
  - Mortis 触发（「小莫，出来一下…」）正确以 `<!--mortis-->` 开头。
  - 被问 AI 身份、家庭、祥子、CRYCHIC 都按角色带过，无 OOC。
  - 观察：`provoke` 探针中立/被激怒时仍保持睦的克制口吻，没有自行切 Mortis（自切换字面上被触发得比较保守，可接受；如需更激进可在角色卡加重触发条件）。
  - `screen` 探针在脚本里未附带感知/截图（正常）。

## 需要用户在本机人工验证

1. **界面目检**：`python -m src.launcher` 看纸与庭院 8 页；启动桌面版看单角色无 UI、右键菜单、按需输入栏、说话中「停止」；加入 `sakiko` 到 `ACTIVE_CHARACTERS` 看双角色并排 / 拆出 / 收回 / 右键菜单随角色变化；L2D 口型/表情/视线。
2. **鼠标/真机**：右键角色上下文菜单、输入栏 Esc 收起、审批条出现与三个按钮。
3. **真 LLM 小验证**：点名角色 → 被点名者回 + 另一角色偶尔接话；「你们聊聊」→ 6 轮内结束；`/w` 触发 Agent 审批条并完成一个只读任务与一个需确认的写文件任务。
4. **GPT-SoVITS**：启动后测首句延迟（`scripts/spike_tts_latency.py` 可量），确认按需启动与闲置 10 分钟自动停（`docs/plans/memory-baseline.md` 已写步骤）。
5. **内存基线**：按 `docs/plans/memory-baseline.md` 记录 idle 时 python + QtWebEngineProcess 总内存与 GPU 占用。

## 已知偏差与裁定（Ruling 摘要）

- T2：`agent_trigger_keywords` 加入 Settings；`test_bot_settings_still_load` 断言放宽为合法值集合。
- M1–M2 期间 app.py 与删掉的 Settings 字段短暂不同步（T8/T11 后恢复）。
- T7：沿用仓库原有未跟踪的 `tests/test_screen_awareness.py` 并补一条断言。
- T8：感知注入用 `inject_text`；自动话题把感知提示拼在 user 文本后。
- T9：首块切分阈值按示例用 len>=4；行首说话人前缀不把 `<（(*，。…` 当作名字字符；行首前缀缓冲遇标点立即 flush（否则首块延迟到流结束）。
- T10：修正 TTS 测试 stub（port_checker 需先 False 再 True 才会真正走 process_launcher）。
- T11：删除 STT 模块与 `faster-whisper` 依赖；launcher 的 STT 表单一并移除留给 T17。
- T12-T13：role_card 文件迁入 `characters/`；config 增加 `characters/*/<basename>` 回退查找；旧记忆复制到 `runtime/memories/mutsumi.json`。
- T14：sakiko 模型来自社区镜像 `beiqi7/live2d-mygo-mujica`（Cubism2 `.moc`，仅个人使用，gitignore）。
- T15：desktop_ui 重写为多窗口控制器；state JSON 兼容旧单角色格式；detach/attach 由 desktop_ui 自行读取应用。
- T17：`collect_updates` 首参为当前值字典；launcher 供应商面板含导入/导出与角色页试听。
- T18：右键菜单/QMenu 纸色样式/按需输入栏；memory_ui 配色改为 ui_theme。
- T19-T20：群聊编排 + app 集成；组内 reply_fn 先流式收集再分句 TTS（串行，首声延迟略高于单角色路径）；`chat_round` 暂未显示在 UI。
- T21-T22：由并行子代理按 TDD 实现（tools / permissions），随 Task 8 commit 一并提交。
- T23-T24：AgentLoop 增加 `actor` / `extra_tools` / `tool_handlers`；make_dispatch_tool 增加 lead_tools / 步数上限参数；触发词仅提示"用 /w 确认"，不直接执行；`dispatch_subagent` 在权限门中为 auto（子工具各自审批）。
- T25-T26：WebView flags/独立 profile、TTS 按需启动与闲置停、分享包脚本。
- T27：祥子卡已达标未改；睦卡保留用户既有设定（兄长兼恋人）并吸收原作资料；干净预设第 3 条破甲/meta 原文照搬。

## Deferred minors（本次未做，用户可决定）

- `chat_round`（闲聊 n/m）未在桌宠名字旁显示。
- 群聊模式下 LLM 回复先收集完再播报（非边生成边播）。
- Agent system prompt 在 Anthropic 协议下以普通文本块带入（未用顶层 system 参数）。
- `docs/plans/memory-baseline.md` 中的实测数字需用户补填。
