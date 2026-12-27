"""Live2D desktop window manager (main window with side-by-side chars + detached windows)."""

from __future__ import annotations

import argparse
import ctypes
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from threading import Thread
import time
from urllib.parse import urlencode
from urllib.request import urlretrieve

from PySide6.QtCore import QObject, QTimer, QUrl, Qt, Slot
from PySide6.QtGui import QCursor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src import ui_theme
from src.console_window import ConsoleWindow
from src.win_launch import spawn_python
from src.ui_protocol import (
    anchored_origin,
    assign_windows,
    clamp_scale,
    format_window_state,
    menu_actions,
    parse_command_line,
    parse_hit_rects,
    parse_window_state,
    resolve_window_origin,
    scaled_window_size,
    should_be_click_through,
    step_drag,
    window_size_for,
)

_ACTION_LABELS = {
    "group_chat": "她们聊聊",
    "stop_chat": "停止闲聊",
    "text_input": "打字输入",
    "console": "控制台",
    "interrupt": "打断",
    "agent": "让她帮忙…",
    "zoom_in": "放大",
    "zoom_out": "缩小",
    "detach": "拆出窗口",
    "attach": "收回窗口",
    "settings": "设置",
    "toggle_awareness": "暂停/恢复感知",
    "quit": "退出",
}

_GWL_EXSTYLE = -20
_WS_EX_TRANSPARENT = 0x20
_WS_EX_LAYERED = 0x80000


def webview_chromium_flags() -> str:
    """Chromium flags for the desktop pet web views (no --disable-gpu).

    - 软件页面合成（--disable-gpu-compositing）避免透明 QtWebEngine 窗口在 GPU 合成时
      闪白/闪烁；WebGL 仍由 GPU 进程渲染。
    - 半透明置顶窗口容易被 Windows 判定为被遮挡而暂停合成，关闭遮挡节流。
    - 5 人同屏时 JS 堆放宽到 128MB（原 64MB），减少 GC 卡顿。
    - 不再使用 --enable-low-end-device-mode：它会压缩 GPU/内存预算，多人同屏时更容易出问题。
    """
    return (
        "--process-per-site --renderer-process-limit=1 "
        "--js-flags=--max-old-space-size=128 "
        "--disable-gpu-compositing "
        "--disable-backgrounding-occluded-windows "
        "--disable-features=CalculateNativeWinOcclusion"
    )


def _ensure_ui_libs(ui_dir: Path) -> None:
    libs_dir = ui_dir / "libs"
    libs_dir.mkdir(parents=True, exist_ok=True)
    # Naming note: live2d.min.js is actually pixi-live2d-display's index bundle
    # (all-in-one for Cubism 2 & 3/4). live2d.runtime.min.js is the Cubism 2 core
    # (classic live2d.min.js upstream); live2dcubismcore.min.js is the Cubism 4 core.
    # Per official docs, load the cores + index bundle only — NOT cubism2/cubism4 bundles.
    targets = {
        "pixi.min.js": "https://cdn.jsdelivr.net/npm/pixi.js@6.5.10/dist/browser/pixi.min.js",
        "live2d.runtime.min.js": "https://cdn.jsdelivr.net/gh/stevenjoezhang/live2d-widget@latest/live2d.min.js",
        "live2d.min.js": "https://cdn.jsdelivr.net/npm/pixi-live2d-display/dist/index.min.js",
        "live2dcubismcore.min.js": "https://cubism.live2d.com/sdk-web/cubismcore/live2dcubismcore.min.js",
        # Qt's QWebChannel client shim (PySide6 6.11 no longer ships it as a file).
        "qwebchannel.js": "https://cdn.jsdelivr.net/gh/qt/qtwebchannel@v6.8.0/examples/webchannel/shared/qwebchannel.js",
    }
    for filename, url in targets.items():
        out_path = libs_dir / filename
        if out_path.exists() and out_path.stat().st_size > 2048:
            continue
        try:
            urlretrieve(url, out_path.as_posix())
        except OSError:
            print(f"[UI] 下载库文件失败：{filename}，首次启动可能无法显示模型。")


def _set_window_click_through(hwnd: int, enabled: bool) -> bool:
    """Toggle WS_EX_TRANSPARENT on a top-level window (Windows only)."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        get_style = user32.GetWindowLongPtrW
        set_style = user32.SetWindowLongPtrW
        get_style.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_style.restype = ctypes.c_ssize_t
        set_style.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        set_style.restype = ctypes.c_ssize_t
        style = get_style(int(hwnd), _GWL_EXSTYLE)
        if enabled:
            new_style = style | _WS_EX_TRANSPARENT | _WS_EX_LAYERED
        else:
            new_style = (style | _WS_EX_LAYERED) & ~_WS_EX_TRANSPARENT
        if new_style != style:
            set_style(int(hwnd), _GWL_EXSTYLE, new_style)
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[UI] 切换点击穿透失败：{exc}")
        return False


def static_path_allowed(rel_posix: str) -> bool:
    """Only the web UI and per-character Live2D model folders may be served.

    Never expose .env, runtime/ (API keys, memories), characters' JSON or source.
    """
    rel = (rel_posix or "").replace("\\", "/").strip("/")
    if not rel:
        return False
    parts = [p for p in rel.split("/") if p]
    if not parts or any(p.startswith(".") for p in parts):
        return False
    if parts[0] == "ui":
        return len(parts) >= 2
    if parts[0] == "characters" and len(parts) >= 4 and parts[2] == "live2d":
        return True
    return False


class _SilentStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:  # noqa: D401
        return

    def list_directory(self, path):  # noqa: D401
        # No directory listings.
        self.send_error(404, "Not Found")
        return None

    def translate_path(self, path: str) -> str:
        fs_path = super().translate_path(path)
        directory = getattr(self, "directory", "") or "."
        try:
            rel = Path(fs_path).resolve().relative_to(Path(directory).resolve()).as_posix()
        except (OSError, ValueError):
            rel = ""
        if not static_path_allowed(rel):
            return str(Path(directory) / "__not_found__")
        return fs_path


class _LocalStaticServer:
    def __init__(self, root_dir: Path) -> None:
        self._root = root_dir
        self._port = 0
        self._server: ThreadingHTTPServer | None = None

    def start(self) -> None:
        Thread(target=self._listen, daemon=True).start()
        deadline = time.monotonic() + 5
        while self._port == 0 and time.monotonic() < deadline:
            time.sleep(0.02)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    def _listen(self) -> None:
        self._server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            partial(_SilentStaticHandler, directory=self._root.as_posix()),
        )
        self._port = self._server.server_address[1]
        self._server.serve_forever()


class _ConsolePage(QWebEnginePage):
    """Forward page warnings/errors to the console window (helps debugging)."""

    def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802
        try:
            if "InfoMessageLevel" in str(level):
                return
            print(f"[UI-JS] {message} ({Path(source).name}:{line})")
        except Exception:  # noqa: BLE001
            pass


class _LeafBridge(QObject):
    """QWebChannel object exposed to live2d.html as `leaf`."""

    def __init__(self, window) -> None:
        super().__init__()
        self._win = window

    @Slot(str)
    def dragStart(self, char_id: str) -> None:  # noqa: N802
        self._win.drag_start(char_id)

    @Slot(float, float)
    def dragBy(self, dx: float, dy: float) -> None:  # noqa: N802
        self._win.drag_by(dx, dy)

    @Slot()
    def dragEnd(self) -> None:  # noqa: N802
        self._win.drag_end()

    @Slot(str, str)
    def submitText(self, char_id: str, text: str) -> None:  # noqa: N802
        self._win.on_text_submitted(char_id, text)

    @Slot()
    def activate(self) -> None:
        self._win.activate_pet_window()

    @Slot(str, str)
    def action(self, char_id: str, action: str) -> None:
        self._win.on_bridge_action(char_id, action)

    @Slot(str)
    def menu(self, char_id: str) -> None:
        self._win.on_menu_requested(char_id)

    @Slot(str, int)
    def zoom(self, char_id: str, direction: int) -> None:
        self._win.on_zoom_requested(direction)

    @Slot(str)
    def setHitRects(self, rects_json: str) -> None:  # noqa: N802
        self._win.on_hit_rects(rects_json)


class _ClickThroughWatcher(QObject):
    """Polls the global cursor and toggles WS_EX_TRANSPARENT for one pet window."""

    def __init__(self, window, input_open_fn=None, enabled: bool = True, interval_ms: int = 50) -> None:
        super().__init__(window)
        self._win = window
        self._input_open = input_open_fn or (lambda: False)
        self._enabled = bool(enabled)
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self._tick)
        if self._enabled:
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        if not self._enabled:
            return
        if not QApplication.instance():
            return
        try:
            cursor = QCursor.pos()
        except Exception:  # noqa: BLE001
            return
        flag = should_be_click_through(
            cursor=(cursor.x(), cursor.y()),
            win_origin=(self._win.x(), self._win.y()),
            rects=getattr(self._win, "_hit_rects", []),
            has_rects=bool(getattr(self._win, "_hit_rects_ready", False)),
            dragging=bool(getattr(self._win, "_dragging", False)),
            input_open=bool(self._input_open()),
            enabled=self._enabled,
        )
        if flag != bool(getattr(self._win, "_click_through", False)):
            self._win.set_click_through(flag)


class _CharWindow(QWidget):
    """One frameless translucent window rendering 1..N Live2D characters side by side."""

    def __init__(
        self,
        char_defs: list[dict],
        width: int,
        height: int,
        x: int,
        y: int,
        project_root: Path,
        static_server: _LocalStaticServer,
        menu_state_provider=None,
        on_menu_action=None,
        on_submit_text=None,
        on_zoom=None,
        on_drag_end=None,
        on_page_loaded=None,
    ) -> None:
        super().__init__()
        self._project_root = project_root
        self._static_server = static_server
        self.char_ids = [d["id"] for d in char_defs]
        self._menu_state_provider = menu_state_provider
        self._on_menu_action = on_menu_action
        self._on_submit_text = on_submit_text
        self._on_zoom = on_zoom
        self._on_drag_end = on_drag_end
        self._on_page_loaded = on_page_loaded
        self._dragging = False
        self._drag_accum: tuple[float, float] = (0.0, 0.0)
        self._hit_rects: list[tuple[float, float, float, float]] = []
        self._hit_rects_ready = False
        self._click_through = False

        self.setWindowTitle("Project Leaf")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(width, height)
        screen = QApplication.primaryScreen()
        if screen and (x < 0 or y < 0):
            geom = screen.availableGeometry()
            cx = geom.x() + max(0, (geom.width() - width) // 2)
            cy = geom.y() + max(0, (geom.height() - height) // 2)
            self.move(cx, cy)
        else:
            self.move(max(0, x), max(0, y))

        self._web = QWebEngineView(self)
        self._profile = QWebEngineProfile(self)
        self._web.setPage(_ConsolePage(self._profile, self._web))
        self._web.setStyleSheet("background: transparent;")
        self._web.page().setBackgroundColor(Qt.GlobalColor.transparent)
        self._web.setGeometry(0, 0, width, height)
        # Page JS talks to Qt through this channel (object name: "leaf").
        self._bridge = _LeafBridge(self)
        self._channel = QWebChannel(self._web.page())
        self._channel.registerObject("leaf", self._bridge)
        self._web.page().setWebChannel(self._channel)
        self._page_loaded = False
        self._web.loadFinished.connect(self._on_load_finished)
        # Loading before the window is shown gets dropped by QtWebEngine; defer to showEvent.
        self._initial_defs = list(char_defs)

    # ── bridge handlers (called from page JS) ────────────────
    def drag_start(self, char_id: str = "") -> None:
        self._dragging = True
        self._drag_accum = (0.0, 0.0)

    def drag_by(self, dx: float, dy: float) -> None:
        ix, iy, acc = step_drag(self._drag_accum, float(dx), float(dy))
        self._drag_accum = acc
        if ix or iy:
            self.move(self.x() + ix, self.y() + iy)

    def drag_end(self) -> None:
        self._dragging = False
        self._drag_accum = (0.0, 0.0)
        if self._on_drag_end is not None:
            self._on_drag_end()

    def on_text_submitted(self, char_id: str, text: str) -> None:
        if self._on_submit_text is not None:
            self._on_submit_text(char_id, text)

    def on_bridge_action(self, char_id: str, action: str) -> None:
        if self._on_menu_action is not None:
            self._on_menu_action(action, char_id)

    def on_menu_requested(self, char_id: str) -> None:
        self._show_context_menu(char_id, QCursor.pos())

    def on_zoom_requested(self, direction: int) -> None:
        if self._on_zoom is not None:
            self._on_zoom(direction)

    def activate_pet_window(self) -> None:
        """Give the pet window keyboard focus so the in-page input receives typing."""
        self.raise_()
        self.activateWindow()
        self._web.setFocus()

    def on_hit_rects(self, rects_json: str) -> None:
        rects = parse_hit_rects(rects_json)
        self._hit_rects = rects
        self._hit_rects_ready = bool(rects)

    def set_click_through(self, flag: bool) -> None:
        flag = bool(flag)
        if sys.platform != "win32":
            return
        if _set_window_click_through(int(self.winId()), flag):
            self._click_through = flag

    def _on_load_finished(self, ok: bool) -> None:
        self._hit_rects = []
        self._hit_rects_ready = False
        self._page_loaded = bool(ok)
        if ok and self._on_page_loaded is not None:
            self._on_page_loaded(self)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        defs = getattr(self, "_initial_defs", None)
        if defs is not None:
            self._initial_defs = None
            QTimer.singleShot(0, lambda d=defs: self.load_chars(d))

    def _char_at(self, x: float) -> str:
        n = max(1, len(self.char_ids))
        idx = min(n - 1, max(0, int(x / max(1, self.width() / n))))
        return self.char_ids[idx] if self.char_ids else ""

    def _show_context_menu(self, target: str, global_pos) -> None:
        if not self.char_ids or self._menu_state_provider is None or self._on_menu_action is None:
            return
        if target not in self.char_ids:
            target = self._char_at(global_pos.x() - self.x())
        state = self._menu_state_provider(target)
        actions = menu_actions(state)
        menu = QMenu(self)
        for act in actions:
            menu.addAction(_ACTION_LABELS.get(act, act))
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        label = chosen.text()
        for act in actions:
            if _ACTION_LABELS.get(act, act) == label:
                self._on_menu_action(act, target)
                break

    def _model_url(self, rel_path: str) -> str:
        try:
            rel = Path(rel_path).resolve().relative_to(self._project_root.resolve()).as_posix()
        except ValueError:
            rel = Path(rel_path).as_posix().lstrip("/")
        return f"{self._static_server.base_url}/{rel}"

    def load_chars(self, char_defs: list[dict]) -> None:
        self.char_ids = [d["id"] for d in char_defs]
        config = []
        for d in char_defs:
            model_path = d.get("model_path") or d.get("modelUrl") or ""
            model_url = model_path if str(model_path).startswith("http") else (self._model_url(model_path) if model_path else "")
            config.append(
                {
                    "id": d["id"],
                    "name": d.get("name", ""),
                    "modelUrl": model_url,
                    "idleMotion": d.get("idle_motion") or d.get("idleMotion") or None,
                    "expressions": d.get("expressions") or {},
                    "motions": d.get("motions") or {},
                    "accentColor": d.get("accent_color") or d.get("accentColor") or "#5F7355",
                }
            )
        self._page_loaded = False
        self._hit_rects = []
        self._hit_rects_ready = False
        page_url = QUrl(
            f"{self._static_server.base_url}/ui/live2d.html?"
            f"{urlencode({'config': json.dumps(config, ensure_ascii=False)})}"
        )
        self._web.load(page_url)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._web.setGeometry(0, 0, self.width(), self.height())

    def run_js(self, script: str) -> None:
        if self._page_loaded:
            self._web.page().runJavaScript(script)


class _ApprovalBar(QWidget):
    """Paper-white approval bar shown when the agent wants to write/run something."""

    def __init__(self, on_decision) -> None:
        super().__init__()
        self._on_decision = on_decision
        self._request_id = ""
        self._shown_id = ""
        c = ui_theme.COLORS
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(
            f"QWidget {{ background: {c['paper_raised']}; border: 1px solid {c['border']}; border-radius: 6px; }}"
            f"QLabel {{ border: none; color: {c['ink']}; font-size: 13px; }}"
            f"QLabel#warn {{ color: {c['warn']}; font-size: 11px; }}"
            f"QPushButton {{ background: {c['paper']}; border: 1px solid {c['border']}; border-radius: 6px;"
            f" padding: 6px 14px; color: {c['ink']}; }}"
            f"QPushButton:hover {{ background: {c['hover']}; }}"
            f"QPushButton#primary {{ background: {c['ink']}; color: {c['paper']}; border-color: {c['ink']}; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        self._title = QLabel("")
        self._title.setStyleSheet(f"border: none; color: {c['ink']}; font-size: 13px; font-weight: 600;")
        layout.addWidget(self._title)
        self._preview = QLabel("")
        self._preview.setWordWrap(True)
        self._preview.setMaximumWidth(460)
        layout.addWidget(self._preview)
        row = QHBoxLayout()
        for label, decision, primary in (
            ("允许一次", "once", True),
            ("本会话允许此类", "always", False),
            ("拒绝", "deny", False),
        ):
            btn = QPushButton(label)
            if primary:
                btn.setObjectName("primary")
            btn.clicked.connect(lambda _=False, d=decision: self._decide(d))
            row.addWidget(btn)
        layout.addLayout(row)
        self.resize(500, 180)

    def show_request(self, request: dict) -> None:
        req_id = str(request.get("id", ""))
        if req_id and req_id == self._shown_id and self.isVisible():
            return  # same request: don't repeatedly re-raise / steal focus
        self._shown_id = req_id
        self._request_id = req_id
        self._title.setText(f"{request.get('actor', '?')} 想执行 {request.get('tool', '?')}")
        preview = str(request.get("preview") or request.get("args_summary") or "")[:400]
        self._preview.setText(preview)
        screen = QApplication.primaryScreen()
        if screen is not None:
            geom = screen.availableGeometry()
            self.move(geom.x() + (geom.width() - self.width()) // 2, geom.y() + geom.height() - self.height() - 48)
        self.show()
        self.raise_()

    def dismiss(self) -> None:
        self._request_id = ""
        self._shown_id = ""
        self.hide()

    def _decide(self, decision: str) -> None:
        req_id = self._request_id
        self._request_id = ""
        self._shown_id = ""
        self.hide()
        if req_id:
            self._on_decision(req_id, decision)


class DesktopController(QObject):
    """Owns the main window and detached character windows; syncs state + window commands."""

    def __init__(
        self,
        *,
        state_path: Path,
        command_path: Path,
        project_root: Path,
        static_server: _LocalStaticServer,
        char_defs: list[dict],
        width: int,
        height: int,
        x: int,
        y: int,
        max_detached: int = 1,
        scale: float = 1.0,
        window_state_path: Path | None = None,
        screens_provider=None,
        click_through_enabled: bool | None = None,
    ) -> None:
        super().__init__()
        self._max_detached = max(0, int(max_detached))
        self._chatting = False
        self._state_path = state_path
        self._command_path = command_path
        self._project_root = project_root
        self._static_server = static_server
        self._char_defs = {d["id"]: d for d in char_defs}
        self._order = [d["id"] for d in char_defs]
        self._detached: set[str] = set()
        self._windows: dict[str, _CharWindow] = {}
        self._click_watchers: dict[str, _ClickThroughWatcher] = {}
        self._base_size = (width, height)
        self._last_timestamp = -1
        self._last_state: dict[str, dict] = {}
        self._cmd_read_pos = 0
        self._approval_bar = _ApprovalBar(self._answer_approval)
        self._approval_seen_id = ""
        self._console = None

        # position / scale memory + click-through
        self._screens_provider = screens_provider or self._default_screens
        self._window_state_path = (
            Path(window_state_path) if window_state_path else (state_path.parent / "pet_window.json")
        )
        if click_through_enabled is None:
            self._click_through_enabled = sys.platform == "win32" and os.getenv(
                "PET_CLICK_THROUGH", "true"
            ).strip().lower() not in ("0", "false", "no", "off")
        else:
            self._click_through_enabled = bool(click_through_enabled)
        saved = self._load_window_state()
        self._scale = clamp_scale(saved["scale"]) if saved.get("scale") is not None else clamp_scale(scale)
        try:
            screens = list(self._screens_provider() or [])
        except Exception:  # noqa: BLE001
            screens = []
        main_size = scaled_window_size(window_size_for(len(self._order), base=self._base_size), self._scale)
        self._origin = resolve_window_origin((x, y), saved.get("pos"), main_size, screens)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._save_window_state)

        self._sync_windows()
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    @staticmethod
    def _default_screens() -> list[tuple[int, int, int, int]]:
        out: list[tuple[int, int, int, int]] = []
        try:
            for scr in QApplication.screens():
                g = scr.availableGeometry()
                out.append((g.x(), g.y(), g.width(), g.height()))
        except Exception:  # noqa: BLE001
            pass
        return out

    # ── position / scale memory ──────────────────────────────
    def _load_window_state(self) -> dict:
        try:
            raw = self._window_state_path.read_text(encoding="utf-8")
        except OSError:
            return {"pos": None, "scale": None}
        return parse_window_state(raw)

    def _schedule_save(self) -> None:
        self._save_timer.start(400)

    def _save_window_state(self) -> None:
        main = self._windows.get("main")
        if main is None:
            return
        try:
            self._window_state_path.parent.mkdir(parents=True, exist_ok=True)
            self._window_state_path.write_text(
                format_window_state(main.x(), main.y(), self._scale), encoding="utf-8"
            )
        except OSError:
            pass

    # ── window management ────────────────────────────────────
    def _sync_windows(self) -> None:
        mapping = assign_windows(self._order, self._detached)
        for key in list(self._windows):
            if key not in mapping:
                win = self._windows.pop(key)
                watcher = self._click_watchers.pop(key, None)
                if watcher is not None:
                    watcher.stop()
                win.close()
                win.deleteLater()
        for key, ids in mapping.items():
            defs = [self._char_defs[i] for i in ids if i in self._char_defs]
            if key in self._windows:
                win = self._windows[key]
                if win.char_ids != ids:
                    win.load_chars(defs)
                base = window_size_for(len(ids), base=self._base_size) if key == "main" else self._base_size
                wx, wy = scaled_window_size(base, self._scale)
                if win.width() != wx or win.height() != wy:
                    ax, ay = anchored_origin((win.x(), win.y()), (win.width(), win.height()), (wx, wy))
                    win.setGeometry(ax, ay, wx, wy)
                continue
            if key == "main":
                wx, wy = scaled_window_size(window_size_for(len(ids), base=self._base_size), self._scale)
                px, py = self._origin
            else:
                wx, wy = scaled_window_size(self._base_size, self._scale)
                px, py = self._origin[0] + 40, self._origin[1] + 40
            win = _CharWindow(
                defs,
                wx,
                wy,
                px,
                py,
                self._project_root,
                self._static_server,
                menu_state_provider=self._menu_state,
                on_menu_action=self._handle_action,
                on_submit_text=self._on_text_submitted,
                on_zoom=self._handle_zoom,
                on_drag_end=self._schedule_save,
                on_page_loaded=self._replay_window,
            )
            self._windows[key] = win
            self._click_watchers[key] = _ClickThroughWatcher(
                win,
                enabled=self._click_through_enabled,
            )
            win.show()

    def _handle_zoom(self, direction: int) -> None:
        try:
            step = int(direction)
        except (TypeError, ValueError):
            return
        if not step:
            return
        new_scale = clamp_scale(self._scale + 0.08 * (1 if step > 0 else -1))
        if new_scale == self._scale:
            return
        for key, win in self._windows.items():
            base = window_size_for(len(win.char_ids), base=self._base_size) if key == "main" else self._base_size
            new_size = scaled_window_size(base, new_scale)
            new_origin = anchored_origin((win.x(), win.y()), (win.width(), win.height()), new_size)
            win.setGeometry(new_origin[0], new_origin[1], new_size[0], new_size[1])
        self._scale = new_scale
        self._schedule_save()

    def _on_text_submitted(self, cid: str, text: str) -> None:
        text = str(text or "").strip()
        if text:
            self._submit_text(text, target=cid)

    def _focus_input(self, cid: str) -> None:
        for key in self._window_keys_for(cid):
            self._windows[key].run_js(
                f"window.focusLive2DInput({json.dumps(cid, ensure_ascii=False)});"
            )
            break

    def _focus_agent_input(self, cid: str) -> None:
        """Open the character's input with a task placeholder after 「帮忙」."""
        for key in self._window_keys_for(cid):
            self._windows[key].run_js(
                f"window.focusLive2DAgentInput({json.dumps(cid, ensure_ascii=False)});"
            )
            break

    # ── state sync ───────────────────────────────────────────
    def _append_command(self, payload: dict) -> None:
        payload = dict(payload)
        payload.setdefault("timestamp", int(time.time() * 1000))
        try:
            self._command_path.parent.mkdir(parents=True, exist_ok=True)
            with self._command_path.open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _submit_text(self, text: str, target: str = "") -> None:
        payload: dict = {"type": "text", "text": text}
        if target:
            payload["target"] = target
        self._append_command(payload)

    def _menu_state(self, target: str) -> dict:
        chars = {}
        for cid in self._order:
            chars[cid] = dict(self._last_state.get(cid, {"status": "idle", "emotion": "", "voice": ""}))
        return {
            "characters": chars,
            "target": target,
            "detached": set(self._detached),
            "chatting": self._chatting,
        }

    def _handle_action(self, action: str, target: str) -> None:
        if action == "group_chat":
            self._append_command({"type": "group_chat_start"})
        elif action == "stop_chat":
            self._append_command({"type": "group_chat_stop"})
        elif action == "interrupt":
            self._append_command({"type": "interrupt"})
        elif action == "agent":
            self._append_command({"type": "work_mode_on"})
            self._focus_agent_input(target)
        elif action == "zoom_in":
            self._handle_zoom(1)
        elif action == "zoom_out":
            self._handle_zoom(-1)
        elif action == "toggle_awareness":
            self._append_command({"type": "toggle_awareness"})
        elif action == "detach":
            self._append_command({"type": f"detach:{target}"})
        elif action == "attach":
            self._append_command({"type": f"attach:{target}"})
        elif action == "settings":
            try:
                spawn_python(["-m", "src.launcher"], "launcher.log", cwd=self._project_root)
            except OSError as exc:
                print(f"[UI] 无法打开设置: {exc}")
        elif action == "console":
            self._open_console()
        elif action == "quit":
            self._append_command({"type": "quit"})
        elif action == "text_input":
            self._focus_input(target)

    def _open_console(self) -> None:
        """Open (or raise) the console panel, growing from the click point."""
        runtime_dir = self._command_path.parent
        try:
            if self._console is None:
                self._console = ConsoleWindow(
                    command_path=self._command_path,
                    log_path=runtime_dir / "logs" / "app.log",
                    heartbeat_path=runtime_dir / "app_heartbeat",
                )
            cursor = QCursor.pos()
            self._console.expand_from((cursor.x(), cursor.y()))
        except Exception as exc:  # noqa: BLE001
            print(f"[UI] 打开控制台失败: {exc}")

    def _window_keys_for(self, char_id: str) -> list[str]:
        return [key for key, win in self._windows.items() if char_id in win.char_ids]

    def _apply_state_payload(self, payload: dict) -> None:
        timestamp = int(payload.get("timestamp", -1))
        if timestamp <= self._last_timestamp:
            return
        self._last_timestamp = timestamp
        chatting = bool(payload.get("chatting", False))
        if chatting != self._chatting:
            self._chatting = chatting
            chat_js = "true" if chatting else "false"
            for win in self._windows.values():
                win.run_js(f"window.setLive2DChatting({chat_js});")
        chars = payload.get("characters")
        if not isinstance(chars, dict):
            chars = {
                "main": {
                    "status": payload.get("status", "idle"),
                    "emotion": payload.get("emotion", ""),
                    "voice": payload.get("voice", ""),
                }
            }
        for cid, info in chars.items():
            if not isinstance(info, dict):
                continue
            status = str(info.get("status", "idle"))
            emotion = str(info.get("emotion", "") or "")
            voice = str(info.get("voice", "") or "")
            text = str(info.get("text", "") or "")
            try:
                text_id = int(info.get("text_id", 0) or 0)
            except (TypeError, ValueError):
                text_id = 0
            prev = self._last_state.get(cid, {})
            cid_js = json.dumps(cid, ensure_ascii=False)
            if status != prev.get("status"):
                status_js = json.dumps(status, ensure_ascii=False)
                for key in self._window_keys_for(cid):
                    self._windows[key].run_js(f"window.setLive2DStatus({cid_js}, {status_js});")
            if emotion and (emotion != prev.get("emotion") or voice != prev.get("voice", "")):
                emo_js = json.dumps(emotion, ensure_ascii=False)
                voice_js = json.dumps(voice, ensure_ascii=False)
                for key in self._window_keys_for(cid):
                    self._windows[key].run_js(
                        f"window.setLive2DEmotion({cid_js}, {emo_js}, {voice_js});"
                    )
            if text and text_id and text_id != prev.get("text_id", 0):
                text_js = json.dumps(text, ensure_ascii=False)
                for key in self._window_keys_for(cid):
                    self._windows[key].run_js(f"window.setLive2DBubble({cid_js}, {text_js});")
            self._last_state[cid] = {
                "status": status,
                "emotion": emotion,
                "voice": voice,
                "text": text,
                "text_id": text_id,
            }

    def _replay_window(self, win) -> None:
        """Re-send the full current state after a page (re)load."""
        for cid in win.char_ids:
            st = self._last_state.get(cid) or {}
            cid_js = json.dumps(cid, ensure_ascii=False)
            status = str(st.get("status", "idle"))
            win.run_js(f"window.setLive2DStatus({cid_js}, {json.dumps(status, ensure_ascii=False)});")
            emotion = str(st.get("emotion", "") or "")
            if emotion:
                voice = str(st.get("voice", "") or "")
                win.run_js(
                    f"window.setLive2DEmotion({cid_js}, {json.dumps(emotion, ensure_ascii=False)}, "
                    f"{json.dumps(voice, ensure_ascii=False)});"
                )
            text = str(st.get("text", "") or "")
            if text:
                win.run_js(f"window.setLive2DBubble({cid_js}, {json.dumps(text, ensure_ascii=False)});")
        win.run_js(f"window.setLive2DChatting({'true' if self._chatting else 'false'});")

    def _apply_window_commands(self) -> None:
        try:
            if self._command_path.stat().st_size < self._cmd_read_pos:
                self._cmd_read_pos = 0
        except OSError:
            return
        try:
            with self._command_path.open("r", encoding="utf-8") as fp:
                fp.seek(self._cmd_read_pos)
                lines = fp.readlines()
                self._cmd_read_pos = fp.tell()
        except OSError:
            return
        changed = False
        for line in lines:
            cmd = parse_command_line(line)
            if not cmd:
                continue
            ctype = str(cmd.get("type", ""))
            if ctype == "interrupt":
                for win in self._windows.values():
                    for cid in win.char_ids:
                        win.run_js(f"window.clearLive2DBubble({json.dumps(cid, ensure_ascii=False)});")
            elif ctype.startswith("detach:"):
                cid = ctype.split(":", 1)[1]
                if (
                    cid in self._char_defs
                    and cid not in self._detached
                    and len(self._detached) < self._max_detached
                ):
                    self._detached.add(cid)
                    changed = True
            elif ctype.startswith("attach:"):
                cid = ctype.split(":", 1)[1]
                if cid in self._detached:
                    self._detached.discard(cid)
                    changed = True
            elif ctype == "detach" and cmd.get("id"):
                cid = str(cmd["id"])
                if cid in self._char_defs and cid not in self._detached:
                    self._detached.add(cid)
                    changed = True
            elif ctype == "attach" and cmd.get("id"):
                cid = str(cmd["id"])
                if cid in self._detached:
                    self._detached.discard(cid)
                    changed = True
        if changed:
            self._sync_windows()

    def _answer_approval(self, request_id: str, decision: str) -> None:
        runtime_dir = self._command_path.parent
        try:
            (runtime_dir / "agent_approval_result.json").write_text(
                json.dumps({"id": request_id, "decision": decision}), encoding="utf-8"
            )
        except OSError:
            pass
        # Only remove the request file if it still belongs to the request we answered;
        # a newer request may already have replaced it.
        try:
            current = json.loads((runtime_dir / "agent_approval.json").read_text(encoding="utf-8"))
            if isinstance(current, dict) and str(current.get("id", "")) == request_id:
                (runtime_dir / "agent_approval.json").unlink()
        except (OSError, json.JSONDecodeError):
            pass
        self._approval_seen_id = request_id

    def _check_approval(self) -> None:
        req_path = self._command_path.parent / "agent_approval.json"
        try:
            request = json.loads(req_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # Request gone (answered/cancelled elsewhere) → hide a stale bar.
            if self._approval_bar.isVisible():
                self._approval_bar.dismiss()
            return
        if not isinstance(request, dict):
            return
        req_id = str(request.get("id", ""))
        if not req_id or req_id == self._approval_seen_id:
            return
        self._approval_bar.show_request(request)

    def _tick(self) -> None:
        self._apply_window_commands()
        self._check_approval()
        try:
            payload = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(payload, dict):
            self._apply_state_payload(payload)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="")
    parser.add_argument("--characters", default="", help="JSON list of character defs")
    parser.add_argument("--state", required=True)
    parser.add_argument("--commands", required=True)
    parser.add_argument("--width", type=int, default=360)
    parser.add_argument("--height", type=int, default=500)
    parser.add_argument("--x", type=int, default=-1)
    parser.add_argument("--y", type=int, default=-1)
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--max-detached", type=int, default=1)
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    ui_dir = project_root / "ui"
    _ensure_ui_libs(ui_dir)
    static_server = _LocalStaticServer(project_root)
    static_server.start()

    char_defs: list[dict]
    if args.characters:
        char_defs = json.loads(args.characters)
    elif args.model:
        char_defs = [
            {
                "id": "main",
                "name": "",
                "model_path": args.model,
                "idle_motion": None,
                "expressions": {},
                "motions": {},
                "accent_color": "#5F7355",
            }
        ]
    else:
        char_defs = []

    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", webview_chromium_flags())
    app = QApplication([])
    app.setStyleSheet(ui_theme.qss())
    controller = DesktopController(
        state_path=Path(args.state),
        command_path=Path(args.commands),
        project_root=project_root,
        static_server=static_server,
        char_defs=char_defs,
        width=args.width,
        height=args.height,
        x=args.x,
        y=args.y,
        max_detached=args.max_detached,
        scale=args.scale,
    )
    if not controller._windows:
        print("[UI] 没有可显示的角色（characters 为空）。")
    app.exec()


if __name__ == "__main__":
    main()
