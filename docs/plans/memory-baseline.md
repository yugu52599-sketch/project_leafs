# 内存 / GPU 基线记录（Task 25）

## 已做的减负（改造后）

- **移除 STT**：启动不再加载 faster-whisper（原 `model/` 2.9GB，medium / cuda；加载即占数 GB 内存与显存）；`.venv` 已去掉 `faster-whisper` 依赖。
- **GPT-SoVITS 不再随启动自动拉起**：`start.ps1` 只提示端口未开；`TTSManager.ensure_running()` 在首次真正需要语音时按需启动（最多等 30s），闲置 `TTS_IDLE_STOP_SECONDS`（默认 600s）后由 app 每 60s 检查一次并终止子进程；`TTS_KEEP_ALIVE=true` 可常驻。
- **QtWebEngine 减负**：`QTWEBENGINE_CHROMIUM_FLAGS` 设为 `--enable-low-end-device-mode --process-per-site --renderer-process-limit=1 --js-flags=--max-old-space-size=64`（未用 `--disable-gpu`，避免拖慢 Live2D）；每个窗口独立 `QWebEngineProfile`，拆出窗口收回/关闭即 `deleteLater` 释放渲染进程。
- 拆出独立窗口默认最多 1 个（`MAX_DETACHED_WINDOWS=1`）——每个都是额外 Chromium renderer（约 200MB+）。

## 改造前静态基线（2026-12-26 测量）

| 项 | 大小 / 占用 |
|---|---|
| `.venv` | ~2.9 GB（含 faster-whisper 及其依赖） |
| `model/`（whisper medium） | ~2.9 GB（启动即加载，CUDA float16） |
| GPT-SoVITS 服务（若启动） | 约 1.5–2 GB 显存 + 3 GB+ 内存 |
| `338_casual-2023` | ~1.3 MB |

## 改造后待用户实测（本环境无法打开 GUI）

在启动器「总览」→「启动桌面版」后，另开终端执行并记录：

```powershell
tasklist /fi "imagename eq python.exe" /fo table
tasklist /fi "imagename eq QtWebEngineProcess.exe" /fo table
```

- 观察点 1：空闲（未说话、TTS 未启动）时 python.exe + QtWebEngineProcess.exe 总内存（目标量级 ~250–400MB；单角色主窗）。
- 观察点 2：任务管理器 性能 → GPU 显存占用，空闲应接近 0（GPT-SoVITS 未运行时）；首次说话触发 TTS 启动后才上升，闲置 10 分钟后应回落。
- 观察点 3：右键「拆出窗口」后进程数 +1（预期代价），收回后消失。

（实测结果可在本文件下方追加一行：`YYYY-MM-DD 单角色空闲合计 XXX MB；TTS 冷启动 XX s；闲置停止 OK/未触发`）
