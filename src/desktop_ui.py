"""Live2D desktop window manager (main window with side-by-side chars + detached windows)."""

from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time
from urllib.parse import urlencode
from urllib.request import urlretrieve

from PySide6.QtCore import QObject, QTimer, QUrl, Qt
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src import ui_theme
from src.ui_protocol import assign_windows, menu_actions, parse_command_line, window_size_for

_ACTION_LABELS = {
    "group_chat": "她们聊聊",
    "stop_chat": "停止闲聊",
    "text_input": "打字输入",
    "interrupt": "打断",
    "agent": "让她帮忙…",
    "detach": "拆出窗口",
    "attach": "收回窗口",
    "settings": "设置",
    "toggle_awareness": "暂停/恢复感知",
    "quit": "退出",
}


def webview_chromium_flags() -> str:
    """Low-footprint Chromium flags for the desktop pet web views (no --disable-gpu)."""
    return (
        "--enable-low-end-device-mode --process-per-site "
        "--renderer-process-limit=1 --js-flags=--max-old-space-size=64"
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


class _SilentStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:  # noqa: D401
        return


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


class _DragWebView(QWebEngineView):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._press_global = None
        self._press_window_pos = None
        self._dragged = False
        self.context_menu_callback = None
        self.click_callback = None

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        # QWebEngineView swallows right-clicks into its own page menu; intercept and use ours.
        if self.context_menu_callback is not None:
            self.context_menu_callback(event.pos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._press_window_pos = self.window().pos()
            self._dragged = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._press_global is not None and self._press_window_pos is not None:
            now = event.globalPosition().toPoint()
            delta = now - self._press_global
            if delta.manhattanLength() > 4:
                self._dragged = True
                self.window().move(self._press_window_pos + delta)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            was_click = self._press_global is not None and not self._dragged
            self._press_global = None
            self._press_window_pos = None
            if was_click and self.click_callback is not None:
                self.click_callback(event.position().toPoint())
        super().mouseReleaseEvent(event)


class _DragHandle(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._press_global = None
        self._press_window_pos = None
        self.context_menu_callback = None
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet("background: rgba(0, 0, 0, 0.01);")
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self.context_menu_callback is not None:
            self.context_menu_callback(event.pos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._press_window_pos = self.window().pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._press_global is not None and self._press_window_pos is not None:
            now = event.globalPosition().toPoint()
            delta = now - self._press_global
            self.window().move(self._press_window_pos + delta)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = None
            self._press_window_pos = None
            event.accept()
            return
        super().mouseReleaseEvent(event)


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
    ) -> None:
        super().__init__()
        self._project_root = project_root
        self._static_server = static_server
        self.char_ids = [d["id"] for d in char_defs]
        self._menu_state_provider = menu_state_provider
        self._on_menu_action = on_menu_action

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

        self._web = _DragWebView(self)
        self._profile = QWebEngineProfile(self)
        self._web.setPage(_ConsolePage(self._profile, self._web))
        self._web.setStyleSheet("background: transparent;")
        self._web.page().setBackgroundColor(Qt.GlobalColor.transparent)
        self._web.setGeometry(0, 0, width, height)
        self._drag_handle = _DragHandle(self)
        self._drag_handle.setGeometry(0, 0, width, 42)
        self._drag_handle.raise_()
        self._page_loaded = False
        self._web.loadFinished.connect(lambda ok: setattr(self, "_page_loaded", True))
        # Right-click menu handled by Qt (overrides the web view's own page menu);
        # a plain left-click on a character opens the on-demand text input bar.
        self._web.context_menu_callback = self._show_context_menu
        self._web.click_callback = self._on_click_char
        self._drag_handle.context_menu_callback = self._show_context_menu
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        # Loading before the window is shown gets dropped by QtWebEngine; defer to showEvent.
        self._initial_defs = list(char_defs)

    def _on_click_char(self, pos) -> None:
        if not self.char_ids or self._on_menu_action is None:
            return
        target = self._char_at(pos.x())
        self._on_menu_action("text_input", target)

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

    def _show_context_menu(self, pos) -> None:
        if not self.char_ids or self._menu_state_provider is None or self._on_menu_action is None:
            return
        target = self._char_at(pos.x())
        state = self._menu_state_provider(target)
        actions = menu_actions(state)
        menu = QMenu(self)
        for act in actions:
            menu.addAction(_ACTION_LABELS.get(act, act))
        chosen = menu.exec(self.mapToGlobal(pos))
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
        page_url = QUrl(
            f"{self._static_server.base_url}/ui/live2d.html?"
            f"{urlencode({'config': json.dumps(config, ensure_ascii=False)})}"
        )
        self._web.load(page_url)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._web.setGeometry(0, 0, self.width(), self.height())
        self._drag_handle.setGeometry(0, 0, self.width(), 42)
        self._drag_handle.raise_()

    def run_js(self, script: str) -> None:
        if self._page_loaded:
            self._web.page().runJavaScript(script)


class _InputBar(QWidget):
    """On-demand input bar (underline style) shown only when the user wants to type."""

    def __init__(self, on_submit, on_interrupt) -> None:
        super().__init__()
        self._on_submit = on_submit
        self._on_interrupt = on_interrupt
        self._stop_mode = False
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        c = ui_theme.COLORS
        self.setStyleSheet(
            f"QWidget {{ background: {c['paper_raised']}; border: 1px solid {c['border']}; border-radius: 6px; }}"
            f"QLineEdit {{ background: transparent; border: none; border-bottom: 1px solid {c['muted']};"
            f" border-radius: 0; padding: 4px 2px; color: {c['ink']}; font-size: 13px; }}"
            f"QPushButton {{ background: transparent; border: none; color: {c['ink']}; padding: 4px 8px; }}"
            f"QPushButton:hover {{ color: {c['accent']}; }}"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 6, 6)
        layout.setSpacing(6)
        self._line = QLineEdit()
        self._line.setPlaceholderText("说点什么…")
        self._line.returnPressed.connect(self._submit)
        self._line.installEventFilter(self)
        layout.addWidget(self._line, 1)
        self._btn = QPushButton("发送 →")
        self._btn.clicked.connect(self._click)
        layout.addWidget(self._btn)
        self.resize(330, 42)

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self._line and event.type() == event.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.hide()
                return True
        return super().eventFilter(obj, event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        if not self.isActiveWindow():
            self.hide()

    def set_stop_mode(self, stop_mode: bool) -> None:
        self._stop_mode = stop_mode
        self._btn.setText("停止" if stop_mode else "发送 →")

    def show_for(self, cx: int, cy: int) -> None:
        self.move(int(cx - self.width() / 2), int(cy))
        self.show()
        self.raise_()
        self.activateWindow()
        self._line.setFocus()

    def _submit(self) -> None:
        text = self._line.text().strip()
        if not text:
            self.hide()
            return
        self._line.clear()
        self.hide()
        self._on_submit(text)

    def _click(self) -> None:
        if self._stop_mode:
            self.hide()
            self._on_interrupt()
        else:
            self._submit()


class _ApprovalBar(QWidget):
    """Paper-white approval bar shown when the agent wants to write/run something."""

    def __init__(self, on_decision) -> None:
        super().__init__()
        self._on_decision = on_decision
        self._request_id = ""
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
        self._request_id = str(request.get("id", ""))
        self._title.setText(f"{request.get('actor', '?')} 想执行 {request.get('tool', '?')}")
        preview = str(request.get("preview") or request.get("args_summary") or "")[:400]
        self._preview.setText(preview)
        screen = QApplication.primaryScreen()
        if screen is not None:
            geom = screen.availableGeometry()
            self.move(geom.x() + (geom.width() - self.width()) // 2, geom.y() + geom.height() - self.height() - 48)
        self.show()
        self.raise_()

    def _decide(self, decision: str) -> None:
        req_id = self._request_id
        self._request_id = ""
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
        self._base_size = (width, height)
        self._origin = (x, y)
        self._last_timestamp = -1
        self._last_state: dict[str, dict] = {}
        self._cmd_read_pos = 0
        self._input_bar = _InputBar(self._submit_text, self._request_interrupt)
        self._approval_bar = _ApprovalBar(self._answer_approval)
        self._approval_seen_id = ""

        self._sync_windows()
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ── window management ────────────────────────────────────
    def _sync_windows(self) -> None:
        mapping = assign_windows(self._order, self._detached)
        for key in list(self._windows):
            if key not in mapping:
                win = self._windows.pop(key)
                win.close()
                win.deleteLater()
        for key, ids in mapping.items():
            defs = [self._char_defs[i] for i in ids if i in self._char_defs]
            if key in self._windows:
                if self._windows[key].char_ids != ids:
                    self._windows[key].load_chars(defs)
                continue
            if key == "main":
                wx, wy = window_size_for(len(ids), base=self._base_size)
                px, py = self._origin
            else:
                wx, wy = self._base_size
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
            )
            self._windows[key] = win
            win.show()
        main = self._windows.get("main")
        if main is not None and "main" in mapping:
            wx, wy = window_size_for(len(mapping["main"]), base=self._base_size)
            if main.width() != wx or main.height() != wy:
                main.resize(wx, wy)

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

    def _submit_text(self, text: str) -> None:
        self._append_command({"type": "text", "text": text})

    def _request_interrupt(self) -> None:
        self._append_command({"type": "interrupt"})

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
        elif action == "toggle_awareness":
            self._append_command({"type": "toggle_awareness"})
        elif action == "detach":
            self._append_command({"type": f"detach:{target}"})
        elif action == "attach":
            self._append_command({"type": f"attach:{target}"})
        elif action == "settings":
            try:
                subprocess.Popen([sys.executable, "-m", "src.launcher"], cwd=str(self._project_root))
            except OSError as exc:
                print(f"[UI] 无法打开设置: {exc}")
        elif action == "quit":
            self._append_command({"type": "quit"})
        elif action == "text_input":
            status = str((self._last_state.get(target) or {}).get("status", "idle"))
            self._input_bar.set_stop_mode(status in ("thinking", "speaking", "working"))
            win = None
            for key in self._window_keys_for(target):
                win = self._windows.get(key)
                break
            if win is not None:
                self._input_bar.show_for(win.x() + win.width() // 2, win.y() + win.height() - 54)

    def _window_keys_for(self, char_id: str) -> list[str]:
        return [key for key, win in self._windows.items() if char_id in win.char_ids]

    def _apply_state_payload(self, payload: dict) -> None:
        timestamp = int(payload.get("timestamp", -1))
        if timestamp <= self._last_timestamp:
            return
        self._last_timestamp = timestamp
        self._chatting = bool(payload.get("chatting", False))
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
            prev = self._last_state.get(cid, {})
            if status != prev.get("status"):
                cid_js = json.dumps(cid, ensure_ascii=False)
                status_js = json.dumps(status, ensure_ascii=False)
                for key in self._window_keys_for(cid):
                    self._windows[key].run_js(f"window.setLive2DStatus({cid_js}, {status_js});")
            if emotion and emotion != prev.get("emotion"):
                cid_js = json.dumps(cid, ensure_ascii=False)
                emo_js = json.dumps(emotion, ensure_ascii=False)
                voice_js = json.dumps(voice, ensure_ascii=False)
                for key in self._window_keys_for(cid):
                    self._windows[key].run_js(
                        f"window.setLive2DEmotion({cid_js}, {emo_js}, {voice_js});"
                    )
            self._last_state[cid] = {"status": status, "emotion": emotion, "voice": voice}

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
            if ctype.startswith("detach:"):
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
        try:
            (runtime_dir / "agent_approval.json").unlink()
        except OSError:
            pass
        self._approval_seen_id = request_id

    def _check_approval(self) -> None:
        req_path = self._command_path.parent / "agent_approval.json"
        try:
            request = json.loads(req_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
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
    )
    if not controller._windows:
        print("[UI] 没有可显示的角色（characters 为空）。")
    app.exec()


if __name__ == "__main__":
    main()
