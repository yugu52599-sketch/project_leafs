# M0 Spike 结果（2026-12-26）

1. **`deepseek-flash` function calling：stable ✅**
   - 第 0 轮一次返回两个并行 `tool_calls`：`add({"a":2,"b":3})`、`get_time({})`，参数 JSON 合法
   - 回填 `role=tool` 结果后，第 1 轮正常给出最终文本回答；`reasoning_effort: "none"` 可用
   - 结论：Agent 默认模型保持 `deepseek-flash` 可行（Task 23/24 无需切换）
2. **GPT-SoVITS 单句延迟：未测**
   - 运行 spike 时 `127.0.0.1:9880` 未启动，跳过；M3 实测时补记
3. **Cubism 4 运行时：已下载**
   - `ui/libs/cubism4.min.js`（119,922 bytes）、`ui/libs/live2dcubismcore.min.js`（207,155 bytes）
   - 能否加载 `.moc3` 模型 → 待 M4 人工验证（Task 14/15）
