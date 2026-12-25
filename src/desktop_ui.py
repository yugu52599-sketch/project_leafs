from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
import time
from urllib.parse import urlencode
from urllib.request import urlretrieve

from PySide6.QtCore import QEvent, QTimer, QUrl, Qt, Signal
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLineEdit,
)


def _ensure_ui_libs(ui_dir: Path) -> None:
    libs_dir = ui_dir / "libs"
    libs_dir.mkdir(parents=True, exist_ok=True)
    # Naming note: live2d.min.js is actually pixi-live2d-display's index bundle,
    # live2d.runtime.min.js is the upstream Cubism 2 core (classic live2d.min.js),
    # cubism4.min.js + live2dcubismcore.min.js add Cubism 3/4 (.moc3) support.
    targets = {
        "pixi.min.js": "https://cdn.jsdelivr.net/npm/pixi.js@6.5.10/dist/browser/pixi.min.js",
        "live2d.runtime.min.js": "https://cdn.jsdelivr.net/gh/stevenjoezhang/live2d-widget@latest/live2d.min.js",
        "cubism2.min.js": "https://cdn.jsdelivr.net/npm/pixi-live2d-display/dist/cubism2.min.js",
        "live2d.min.js": "https://cdn.jsdelivr.net/npm/pixi-live2d-display/dist/index.min.js",
        "cubism4.min.js": "https://cdn.jsdelivr.net/npm/pixi-live2d-display/dist/cubism4.min.js",
        "live2dcubismcore.min.js": "https://cubism.live2d.com/sdk-web/cubismcore/live2dcubismcore.min.js",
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
        # wait for server to be ready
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


class _DragWebView(QWebEngineView):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._press_global = None
        self._press_window_pos = None
        self._dragging = False
        self._can_drag_window = False

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._press_window_pos = self.window().pos()
            self._dragging = False
            self._can_drag_window = True
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._can_drag_window and self._press_global is not None and self._press_window_pos is not None:
            now = event.globalPosition().toPoint()
            delta = now - self._press_global
            if delta.manhattanLength() > 4:
                self._dragging = True
                self.window().move(self._press_window_pos + delta)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._can_drag_window:
            self._press_global = None
            self._press_window_pos = None
            self._dragging = False
            self._can_drag_window = False
        super().mouseReleaseEvent(event)


class _DragHandle(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._press_global = None
        self._press_window_pos = None
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet("background: rgba(0, 0, 0, 0.01);")
        self.setCursor(Qt.CursorShape.SizeAllCursor)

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


# ── button styles ──

_BUTTON_BASE = (
    "QPushButton {"
    "background: rgba(255, 255, 255, 0.88);"
    "border: 1px solid rgba(80, 80, 80, 0.18);"
    "border-radius: 10px;"
    "padding: 6px 14px;"
    "font-size: 14px;"
    "color: #2b2b2b;"
    "}"
    "QPushButton:hover {"
    "background: rgba(255, 255, 255, 0.96);"
    "}"
    "QPushButton:pressed {"
    "background: rgba(200, 200, 200, 0.88);"
    "}"
)

_INPUT_BASE = (
    "QLineEdit {"
    "background: rgba(255, 255, 255, 0.88);"
    "border: 1px solid rgba(80, 80, 80, 0.18);"
    "border-radius: 10px;"
    "padding: 6px 14px;"
    "font-size: 14px;"
    "color: #2b2b2b;"
    "}"
)


# ── floating controls window (text input + buttons) ──


class _ControlsWindow(QWidget):
    """Tiny independent window placed near the Live2D model."""

    text_submitted = Signal(str)
    voice_triggered = Signal()

    def __init__(
        self,
        on_text: object = None,
        on_voice: object = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("助手")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(6)

        self._text_input = QLineEdit()
        self._text_input.setPlaceholderText("输入文字后按回车发送...")
        self._text_input.setStyleSheet(_INPUT_BASE)
        self._text_input.setMinimumWidth(220)
        self._text_input.returnPressed.connect(self._emit_text)
        self._text_input.textChanged.connect(self._on_text_changed)
        layout.addWidget(self._text_input)

        self._send_btn = QPushButton("发送")
        self._send_btn.setStyleSheet(_BUTTON_BASE)
        self._send_btn.clicked.connect(self._emit_text)
        self._send_btn.setEnabled(False)
        layout.addWidget(self._send_btn)

        self._voice_btn = QPushButton("语音")
        self._voice_btn.setStyleSheet(_BUTTON_BASE)
        self._voice_btn.clicked.connect(self.voice_triggered.emit)
        layout.addWidget(self._voice_btn)

        self.adjustSize()

        if on_text:
            self.text_submitted.connect(on_text)
        if on_voice:
            self.voice_triggered.connect(on_voice)

    def _on_text_changed(self, text: str) -> None:
        self._send_btn.setEnabled(bool(text.strip()))

    def _emit_text(self) -> None:
        text = self._text_input.text().strip()
        if text:
            self.text_submitted.emit(text)
            self._text_input.clear()

    def set_status(self, status: str) -> None:
        if status == "speaking":
            self._text_input.setEnabled(False)
            self._send_btn.setEnabled(False)
            self._voice_btn.setText("说话中")
            self._voice_btn.setStyleSheet(
                _BUTTON_BASE.replace("rgba(255, 255, 255",
                                      "rgba(100, 220, 100")
            )
            self._voice_btn.setEnabled(False)
        elif status == "thinking":
            self._text_input.setEnabled(False)
            self._send_btn.setEnabled(False)
            self._voice_btn.setText("思考中")
            self._voice_btn.setStyleSheet(
                _BUTTON_BASE.replace("rgba(255, 255, 255",
                                      "rgba(255, 180, 80")
            )
            self._voice_btn.setEnabled(False)
        elif status == "listening":
            self._text_input.setEnabled(True)
            self._send_btn.setEnabled(bool(self._text_input.text().strip()))
            self._voice_btn.setText("聆听中")
            self._voice_btn.setStyleSheet(
                _BUTTON_BASE.replace("rgba(255, 255, 255",
                                      "rgba(80, 180, 255")
            )
            self._voice_btn.setEnabled(False)
        elif status == "recording":
            self._text_input.setEnabled(False)
            self._send_btn.setEnabled(False)
            self._voice_btn.setText("录音中")
            self._voice_btn.setStyleSheet(
                _BUTTON_BASE.replace("rgba(255, 255, 255",
                                      "rgba(255, 100, 100")
            )
            self._voice_btn.setEnabled(False)
        else:  # idle, listening, or unknown
            self._voice_btn.setText("语音")
            self._voice_btn.setStyleSheet(_BUTTON_BASE)
            self._voice_btn.setEnabled(True)
            self._text_input.setEnabled(True)
            self._send_btn.setEnabled(bool(self._text_input.text().strip()))


class Live2DWindow(QWidget):
    def __init__(
        self,
        model_path: Path,
        state_path: Path,
        command_path: Path,
        width: int,
        height: int,
        x: int,
        y: int,
        project_root: Path,
        static_server: _LocalStaticServer,
    ) -> None:
        super().__init__()
        self._state_path = state_path
        self._command_path = command_path
        self._last_timestamp = -1
        self._project_root = project_root
        self._static_server = static_server
        self._base_width = width
        self._base_height = height
        self._scale = 1.0
        self._current_status = "idle"

        self.setWindowTitle("Live2D Desktop UI")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(width, height)
        screen = QApplication.primaryScreen()
        if screen and (x < 0 or y < 0):
            geom = screen.availableGeometry()
            cx = geom.x() + max(0, (geom.width() - width) // 2)
            cy = geom.y() + max(0, (geom.height() - height) // 2)
            self.move(cx, cy)
        else:
            self.move(x, y)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._web = _DragWebView(self)
        self._web.setStyleSheet("background: transparent;")
        self._web.page().setBackgroundColor(Qt.GlobalColor.transparent)
        layout.addWidget(self._web)
        self._drag_handle = _DragHandle(self)
        self._drag_handle.raise_()

        self._page_loaded = False
        self._web.loadFinished.connect(lambda ok: setattr(self, "_page_loaded", True))

        model_rel = model_path.resolve().relative_to(self._project_root.resolve()).as_posix()
        model_url = f"{self._static_server.base_url}/{model_rel}"
        char_config = [
            {
                "id": "main",
                "name": "",
                "modelUrl": model_url,
                "idleMotion": None,
                "expressions": {},
                "motions": {},
            }
        ]
        page_url = QUrl(
            f"{self._static_server.base_url}/ui/live2d.html?"
            f"{urlencode({'config': json.dumps(char_config, ensure_ascii=False)})}"
        )
        self._web.load(page_url)

        self._controls = _ControlsWindow(self._send_text_command, self._send_voice_command)

        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._sync_state)
        self._timer.start()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._ensure_controls_visible()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._controls.hide()
        super().hideEvent(event)

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        self._ensure_controls_visible()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._web.setGeometry(0, 0, self.width(), self.height())
        self._drag_handle.setGeometry(0, 0, self.width(), 42)
        self._drag_handle.raise_()
        self._ensure_controls_visible()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._controls.close()
        super().closeEvent(event)

    def _sync_controls_geometry(self) -> None:
        controls_size = self._controls.sizeHint()
        controls_width = controls_size.width()
        controls_height = controls_size.height()
        controls_x = self.x() + max(0, (self.width() - controls_width) // 2)
        controls_y = self.y() + max(0, int(self.height() * 0.94) - controls_height // 2)
        self._controls.setGeometry(controls_x, controls_y, controls_width, controls_height)

    def _ensure_controls_visible(self) -> None:
        self._sync_controls_geometry()
        self._controls.show()
        self._controls.raise_()

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._ensure_controls_visible()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isVisible():
            self._ensure_controls_visible()

    def _append_command(self, payload: dict) -> None:
        payload["timestamp"] = payload.get("timestamp") or int(time.time() * 1000)
        self._command_path.parent.mkdir(parents=True, exist_ok=True)
        with self._command_path.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def _send_text_command(self, text: str) -> None:
        self._append_command({"type": "text", "text": text})
        self._ensure_controls_visible()

    def _send_voice_command(self) -> None:
        self._append_command({"type": "voice"})
        self._ensure_controls_visible()

    def _sync_state(self) -> None:
        if not self._state_path.exists():
            return
        try:
            payload = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        timestamp = int(payload.get("timestamp", -1))
        if timestamp <= self._last_timestamp:
            return
        self._last_timestamp = timestamp

        status = payload.get("status", "idle")

        # push status to web view and controls
        if status != self._current_status:
            self._current_status = status
            if self._page_loaded:
                safe_status = json.dumps(status, ensure_ascii=False)
                self._web.page().runJavaScript(
                    f"window.setLive2DStatus({safe_status});"
                )
            self._controls.set_status(status)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--state", required=True)
    parser.add_argument("--commands", required=True)
    parser.add_argument("--width", type=int, default=420)
    parser.add_argument("--height", type=int, default=680)
    parser.add_argument("--x", type=int, default=-1)
    parser.add_argument("--y", type=int, default=-1)
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    ui_dir = project_root / "ui"
    _ensure_ui_libs(ui_dir)
    static_server = _LocalStaticServer(project_root)
    static_server.start()

    app = QApplication([])
    window = Live2DWindow(
        model_path=Path(args.model),
        state_path=Path(args.state),
        command_path=Path(args.commands),
        width=args.width,
        height=args.height,
        x=args.x,
        y=args.y,
        project_root=project_root,
        static_server=static_server,
    )
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
