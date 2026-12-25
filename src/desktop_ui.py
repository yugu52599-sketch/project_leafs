"""Live2D desktop window manager (main window with side-by-side chars + detached windows)."""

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

from PySide6.QtCore import QObject, QTimer, QUrl, Qt
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QWidget

from src.ui_protocol import assign_windows, parse_command_line, window_size_for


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

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._press_window_pos = self.window().pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._press_global is not None and self._press_window_pos is not None:
            now = event.globalPosition().toPoint()
            delta = now - self._press_global
            if delta.manhattanLength() > 4:
                self.window().move(self._press_window_pos + delta)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = None
            self._press_window_pos = None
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
    ) -> None:
        super().__init__()
        self._project_root = project_root
        self._static_server = static_server
        self.char_ids = [d["id"] for d in char_defs]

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
        self._web.setStyleSheet("background: transparent;")
        self._web.page().setBackgroundColor(Qt.GlobalColor.transparent)
        self._web.setGeometry(0, 0, width, height)
        self._drag_handle = _DragHandle(self)
        self._drag_handle.setGeometry(0, 0, width, 42)
        self._drag_handle.raise_()
        self._page_loaded = False
        self._web.loadFinished.connect(lambda ok: setattr(self, "_page_loaded", True))

        self.load_chars(char_defs)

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
    ) -> None:
        super().__init__()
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
            )
            self._windows[key] = win
            win.show()
        main = self._windows.get("main")
        if main is not None and "main" in mapping:
            wx, wy = window_size_for(len(mapping["main"]), base=self._base_size)
            if main.width() != wx or main.height() != wy:
                main.resize(wx, wy)

    # ── state sync ───────────────────────────────────────────
    def _window_keys_for(self, char_id: str) -> list[str]:
        return [key for key, win in self._windows.items() if char_id in win.char_ids]

    def _apply_state_payload(self, payload: dict) -> None:
        timestamp = int(payload.get("timestamp", -1))
        if timestamp <= self._last_timestamp:
            return
        self._last_timestamp = timestamp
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
                if cid in self._char_defs and cid not in self._detached:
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

    def _tick(self) -> None:
        self._apply_window_commands()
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

    app = QApplication([])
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
    )
    if not controller._windows:
        print("[UI] 没有可显示的角色（characters 为空）。")
    app.exec()


if __name__ == "__main__":
    main()
