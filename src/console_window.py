"""In-app console panel: usage guide + live app log + command input.

Opened from the desktop pet's hover pill (「控制台」). Sends input through the
existing ``runtime/desktop_ui_commands.jsonl`` channel exactly like the old
console stdin, and tails ``runtime/logs/app.log`` so nothing is lost without a
console window.
"""

from __future__ import annotations

from html import escape as html_escape
import json
from pathlib import Path
import time

from PySide6.QtCore import QEasingCurve, QParallelAnimationGroup, QPoint, QPropertyAnimation, QRect, QTimer, Qt
from PySide6.QtGui import QKeyEvent, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src import ui_theme

HEARTBEAT_MAX_AGE = 12.0
CONSOLE_COMMAND_TYPE = "console_input"
CONSOLE_DEFAULT_SIZE = (560, 620)
CONSOLE_MIN_SIZE = (420, 380)
CONSOLE_GEOMETRY_NAME = "console_window.json"
LOG_INITIAL_TAIL_BYTES = 64_000
LOG_MAX_BLOCKS = 600

# (title, chip/command, description) — rendered as cards in the 使用指南 tab.
GUIDE_SECTIONS: list[tuple[str, str, str]] = [
    ("和她们说话", "打字", "悬停角色 → 点「打字」或下方滑出的输入框，回车发送；也可以直接在下面的输入条里输入。"),
    ("喊她们互相聊聊", "你们聊聊", "输入「你们聊聊 / 你们说说话」，或点胶囊里的「她们聊聊」。"),
    ("让她帮忙干活", "帮忙", "先点桌宠胶囊「帮忙」或右键「让她帮忙…」，在弹出的输入框里直接写任务；聊天里说「帮我…」不会触发 Agent。需要在启动器「大脑 → Agent」里启用 Agent，写文件、跑命令前会先弹确认条。"),
    ("打断正在说的话", "停止", "播报时点输入框旁的「停止」、右键「打断」，或直接输入新的话。"),
    ("收起气泡", "双击气泡", "嫌气泡挡视线？双击角色头顶的气泡，它会啪地碎掉消失（不会打断语音）。"),
    ("更多操作", "右键角色", "放大 / 缩小、拆出窗口、暂停或恢复屏幕感知、打开设置改模型和语音、退出。"),
    ("退出程序", "q", "在输入条里输入 q 回车，或右键角色 →「退出」。"),
]


# ── pure helpers (unit-tested without a QApplication) ───────


def console_command_payload(text: str) -> dict | None:
    raw = (text or "").strip()
    if not raw:
        return None
    return {"type": CONSOLE_COMMAND_TYPE, "text": raw}


def format_command_line(text: str) -> str | None:
    payload = console_command_payload(text)
    if payload is None:
        return None
    return json.dumps(payload, ensure_ascii=False)


def guide_html() -> str:
    c = ui_theme.COLORS
    rows = []
    for title, chip, desc in GUIDE_SECTIONS:
        rows.append(
            "<tr><td style='padding:9px 0; border-bottom:1px solid {line2};'>"
            "<div style='font-size:13px; font-weight:600; color:{ink};'>{title}</div>"
            "<div style='margin:3px 0 4px 0;'><span style='background:{hover}; color:{accent}; "
            "font-family:Consolas,\"Microsoft YaHei UI\",monospace; font-size:12px; "
            "padding:1px 7px; border-radius:4px;'>{chip}</span></div>"
            "<div style='color:#5b584e; font-size:12px; line-height:1.55;'>{desc}</div>"
            "</td></tr>".format(
                line2=c["line2"],
                ink=c["ink"],
                hover=c["hover"],
                accent=c["accent"],
                title=html_escape(title),
                chip=html_escape(chip),
                desc=html_escape(desc),
            )
        )
    return (
        "<html><body style=\"font-family:'Microsoft YaHei UI','Segoe UI',sans-serif; color:%s;\">"
        "<p style='color:%s; font-size:12px; margin:0 0 6px 0;'>"
        "这里的输入条和以前的命令行等价：普通文字直接聊天，也能输入下面的指令。</p>"
        "<table cellspacing='0' cellpadding='0' width='100%%'>%s</table>"
        "<p style='color:%s; font-size:11px; margin:10px 0 0 0;'>"
        "运行日志在旁边的「运行日志」页；日志文件位于 runtime/logs/app.log。</p>"
        "</body></html>"
    ) % (c["ink"], c["muted"], "".join(rows), c["weak"])


class LogTail:
    """Incrementally read appended UTF-8 log bytes; resets on truncation or rotation."""

    def __init__(self) -> None:
        self._path: Path | None = None
        self._offset = 0
        self._pending = b""

    def reset(self) -> None:
        self._offset = 0
        self._pending = b""

    def seek_end(self, path: Path) -> None:
        """Jump to the current end of the file so only future writes are returned."""
        self._path = Path(path)
        self._pending = b""
        try:
            self._offset = self._path.stat().st_size
        except OSError:
            self._offset = 0

    def read_new(self, path: Path) -> str:
        path = Path(path)
        if self._path != path:
            self._path = path
            self._offset = 0
            self._pending = b""
        try:
            size = path.stat().st_size
        except OSError:
            self.reset()
            return ""
        if size < self._offset:
            # truncated / rotated
            self._offset = 0
            self._pending = b""
        if size == self._offset:
            return ""
        try:
            with path.open("rb") as fp:
                fp.seek(self._offset)
                data = fp.read()
                self._offset = fp.tell()
        except OSError:
            return ""
        data = self._pending + data
        self._pending = b""
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            if exc.reason == "unexpected end of data" and 0 <= exc.start < len(data):
                self._pending = data[exc.start:]
                text = data[: exc.start].decode("utf-8", errors="replace")
            else:
                text = data.decode("utf-8", errors="replace")
        return text.replace("\r\n", "\n")


def read_log_tail(path: Path, max_bytes: int = LOG_INITIAL_TAIL_BYTES) -> str:
    """Read roughly the last ``max_bytes`` of a UTF-8 log (drops a partial first line)."""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return ""
    truncated = len(raw) > max_bytes
    if truncated:
        raw = raw[-max_bytes:]
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    if truncated and "\n" in text:
        text = text.split("\n", 1)[1]
    return text


def heartbeat_fresh(path: Path, now: float | None = None, max_age: float = HEARTBEAT_MAX_AGE) -> bool:
    """True when the app wrote its heartbeat file recently."""
    now = time.time() if now is None else now
    try:
        p = Path(path)
        mtime = p.stat().st_mtime
    except OSError:
        return False
    try:
        stamp = float(p.read_text(encoding="utf-8").strip())
        return abs(now - stamp) <= max_age
    except (OSError, ValueError):
        return (now - mtime) <= max_age


def clamp_console_rect(
    rect: tuple[int, int, int, int],
    screens: list[tuple[int, int, int, int]],
) -> tuple[int, int, int, int]:
    """Clamp size to the primary screen and keep the window on a visible screen."""
    x, y, w, h = (int(v) for v in rect)
    if not screens:
        return x, y, w, h
    sx, sy, sw, sh = screens[0]
    w = max(CONSOLE_MIN_SIZE[0], min(w, max(CONSOLE_MIN_SIZE[0], sw)))
    h = max(CONSOLE_MIN_SIZE[1], min(h, max(CONSOLE_MIN_SIZE[1], sh)))
    for rx, ry, rw, rh in screens:
        if x < rx + rw and x + w > rx and y < ry + rh and y + h > ry:
            x = max(rx, min(x, rx + rw - w))
            y = max(ry, min(y, ry + rh - h))
            return x, y, w, h
    return sx + (sw - w) // 2, sy + (sh - h) // 2, w, h


def console_target_rect(
    anchor: tuple[int, int],
    screens: list[tuple[int, int, int, int]],
    saved: tuple[int, int, int, int] | None = None,
    size: tuple[int, int] = CONSOLE_DEFAULT_SIZE,
) -> tuple[int, int, int, int]:
    """Where the console should end up: last remembered geometry, else near the click point."""
    if saved is not None:
        return clamp_console_rect(saved, screens)
    w, h = size
    ax, ay = int(anchor[0]), int(anchor[1])
    return clamp_console_rect((ax - w // 2, ay - int(h * 0.35), w, h), screens)


def expand_start_rect(
    target: tuple[int, int, int, int],
    anchor: tuple[int, int],
    scale: float = 0.55,
) -> tuple[int, int, int, int]:
    """Small rect centred on ``anchor`` inside the target rect — the 'grow from icon' origin."""
    tx, ty, tw, th = target
    sw = max(48, int(round(tw * scale)))
    sh = max(48, int(round(th * scale)))
    sx = max(tx, min(int(anchor[0] - sw / 2), tx + tw - sw))
    sy = max(ty, min(int(anchor[1] - sh / 2), ty + th - sh))
    return sx, sy, sw, sh


def parse_geometry(text: str) -> tuple[int, int, int, int] | None:
    try:
        data = json.loads(text or "")
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        x, y, w, h = (int(data[k]) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        return None
    if w < CONSOLE_MIN_SIZE[0] or h < CONSOLE_MIN_SIZE[1]:
        return None
    return x, y, w, h


def format_geometry(rect: tuple[int, int, int, int]) -> str:
    x, y, w, h = (int(v) for v in rect)
    return json.dumps({"x": x, "y": y, "w": w, "h": h})


# ── Qt widget ────────────────────────────────────────────────


def _console_qss() -> str:
    c = ui_theme.COLORS
    return f"""
QWidget#consoleRoot {{ background: {c['paper']}; }}
QLabel#consoleTitle {{
    font-family: {ui_theme.FONT_SERIF_CHAIN};
    font-size: 18px;
    color: {c['ink']};
    letter-spacing: 1px;
}}
QLabel#consoleStatus {{ color: {c['muted']}; font-size: 12px; }}
QLabel#consoleStatus[alive="true"] {{ color: {c['accent']}; }}
QPushButton#consoleClose {{
    border: none; background: transparent; color: {c['muted']};
    font-size: 16px; padding: 2px 8px; border-radius: 5px;
}}
QPushButton#consoleClose:hover {{ background: {c['hover']}; color: {c['ink']}; }}
QTabWidget#consoleTabs::pane {{
    border: 1px solid {c['line']}; border-radius: 8px; background: {c['paper_raised']}; top: -1px;
}}
QTabWidget#consoleTabs QTabBar::tab {{
    background: transparent; color: {c['muted']}; border: none;
    padding: 7px 16px; margin-right: 4px; font-size: 13px;
    border-bottom: 2px solid transparent;
}}
QTabWidget#consoleTabs QTabBar::tab:selected {{
    color: {c['ink']}; font-weight: 600; border-bottom: 2px solid {c['accent']};
}}
QTabWidget#consoleTabs QTabBar::tab:hover {{ color: {c['ink']}; }}
QTextBrowser#consoleGuide {{
    border: none; background: transparent; padding: 10px 14px;
    selection-background-color: {c['accent']}; selection-color: {c['paper']};
}}
QPlainTextEdit#consoleLog {{
    border: none; background: transparent; padding: 8px 12px;
    font-family: "Consolas", "Microsoft YaHei UI", monospace; font-size: 12px;
    color: {c['ink']}; selection-background-color: {c['accent']}; selection-color: {c['paper']};
}}
QLabel#consoleLogHint {{ color: {c['weak']}; font-size: 12px; padding: 14px; }}
QLabel#consolePrompt {{ color: {c['accent']}; font-size: 15px; font-weight: 600; }}
QLineEdit#consoleInput {{
    background: {c['paper_raised']}; border: 1px solid {c['border']}; border-radius: 7px;
    padding: 8px 11px; font-size: 13px; color: {c['ink']};
}}
QLineEdit#consoleInput:focus {{ border-color: {c['accent']}; }}
QPushButton#consoleSend {{
    background: {c['ink']}; color: {c['paper']}; border: 1px solid {c['ink']};
    border-radius: 7px; padding: 8px 18px;
}}
QPushButton#consoleSend:hover {{ background: {c['accent_hover']}; border-color: {c['accent_hover']}; }}
"""


class _ConsoleInput(QLineEdit):
    """Line edit with ↑/↓ input history and Esc-to-close."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._history: list[str] = []
        self._pos = 0

    def remember(self, text: str) -> None:
        text = text.strip()
        if text and (not self._history or self._history[-1] != text):
            self._history.append(text)
        self._pos = len(self._history)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key_Escape:
            win = self.window()
            if win is not None:
                win.close()
            event.accept()
            return
        if key == Qt.Key_Up and self._history:
            self._pos = max(0, self._pos - 1)
            self.setText(self._history[self._pos])
            self.setCursorPosition(len(self.text()))
            event.accept()
            return
        if key == Qt.Key_Down and self._history:
            self._pos = min(len(self._history), self._pos + 1)
            self.setText("" if self._pos >= len(self._history) else self._history[self._pos])
            self.setCursorPosition(len(self.text()))
            event.accept()
            return
        super().keyPressEvent(event)


class ConsoleWindow(QWidget):
    """Paper-styled console panel: guide tab, live log tab, persistent input line."""

    def __init__(
        self,
        *,
        command_path: Path,
        log_path: Path,
        heartbeat_path: Path,
        geometry_path: Path | None = None,
    ) -> None:
        super().__init__(None, Qt.Window)
        self._command_path = Path(command_path)
        self._log_path = Path(log_path)
        self._heartbeat_path = Path(heartbeat_path)
        self._geometry_path = (
            Path(geometry_path)
            if geometry_path is not None
            else (self._command_path.parent / CONSOLE_GEOMETRY_NAME)
        )
        self._tail = LogTail()
        self._loaded_log = False
        self._alive: bool | None = None
        self._anchor = QPoint(0, 0)
        self._closing = False
        self._anim: QParallelAnimationGroup | None = None
        self._anim_out: QPropertyAnimation | None = None

        self.setWindowTitle("Project Leaf · 控制台")
        self.setMinimumSize(*CONSOLE_MIN_SIZE)
        self.resize(*CONSOLE_DEFAULT_SIZE)
        self._build_ui()

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(300)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start()

    # ── UI ───────────────────────────────────────────────────
    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("consoleRoot")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        self.setStyleSheet(_console_qss())

        lay = QVBoxLayout(root)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(10)
        title = QLabel("控制台")
        title.setObjectName("consoleTitle")
        self._status = QLabel("○ 主程序未启动")
        self._status.setObjectName("consoleStatus")
        self._status.setProperty("alive", "false")
        close_btn = QPushButton("×")
        close_btn.setObjectName("consoleClose")
        close_btn.setFixedSize(30, 28)
        close_btn.setToolTip("收起控制台（Esc）")
        close_btn.clicked.connect(self.close)
        header.addWidget(title)
        header.addWidget(self._status)
        header.addStretch(1)
        header.addWidget(close_btn)
        lay.addLayout(header)

        self._tabs = QTabWidget()
        self._tabs.setObjectName("consoleTabs")
        self._guide = QTextBrowser()
        self._guide.setObjectName("consoleGuide")
        self._guide.setOpenExternalLinks(False)
        self._guide.setOpenLinks(False)
        self._guide.setHtml(guide_html())

        log_page = QWidget()
        log_lay = QVBoxLayout(log_page)
        log_lay.setContentsMargins(0, 0, 0, 0)
        self._log_edit = QPlainTextEdit()
        self._log_edit.setObjectName("consoleLog")
        self._log_edit.setReadOnly(True)
        self._log_edit.setMaximumBlockCount(LOG_MAX_BLOCKS)
        self._log_hint = QLabel("主程序还没有日志；启动桌面版后，运行日志会实时显示在这里。")
        self._log_hint.setObjectName("consoleLogHint")
        self._log_hint.setWordWrap(True)
        self._log_hint.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        log_lay.addWidget(self._log_edit, 1)
        log_lay.addWidget(self._log_hint, 1)

        self._tabs.addTab(self._guide, "使用指南")
        self._tabs.addTab(log_page, "运行日志")
        lay.addWidget(self._tabs, 1)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        prompt = QLabel("›")
        prompt.setObjectName("consolePrompt")
        self._input = _ConsoleInput()
        self._input.setObjectName("consoleInput")
        self._input.setPlaceholderText("输入文字或命令，回车发送…（如：你们聊聊、q；Agent 任务先点桌宠「帮忙」）")
        self._input.returnPressed.connect(self._submit)
        send_btn = QPushButton("发送")
        send_btn.setObjectName("consoleSend")
        send_btn.clicked.connect(self._submit)
        input_row.addWidget(prompt)
        input_row.addWidget(self._input, 1)
        input_row.addWidget(send_btn)
        lay.addLayout(input_row)

    # ── geometry memory / animation ──────────────────────────
    @staticmethod
    def _screens() -> list[tuple[int, int, int, int]]:
        out: list[tuple[int, int, int, int]] = []
        try:
            for scr in QApplication.screens():
                g = scr.availableGeometry()
                out.append((g.x(), g.y(), g.width(), g.height()))
        except Exception:  # noqa: BLE001
            pass
        return out

    def _load_geometry(self) -> tuple[int, int, int, int] | None:
        try:
            text = self._geometry_path.read_text(encoding="utf-8")
        except OSError:
            return None
        return parse_geometry(text)

    def _save_geometry(self) -> None:
        if not self.isVisible():
            return
        g = self.geometry()
        try:
            self._geometry_path.parent.mkdir(parents=True, exist_ok=True)
            self._geometry_path.write_text(
                format_geometry((g.x(), g.y(), g.width(), g.height())), encoding="utf-8"
            )
        except OSError:
            pass

    def _stop_anims(self) -> None:
        for anim in (self._anim, self._anim_out):
            if anim is not None:
                try:
                    anim.stop()
                except Exception:  # noqa: BLE001
                    pass
        self._anim = None
        self._anim_out = None
        self._closing = False

    def expand_from(self, anchor: QPoint | tuple[int, int] | None = None) -> None:
        """Show the panel, growing from the click point to its target geometry."""
        if anchor is None:
            anchor = (self.x() + self.width() // 2, self.y() + self.height() // 2)
        if hasattr(anchor, "x") and callable(getattr(anchor, "x")):
            ax, ay = int(anchor.x()), int(anchor.y())
        else:
            ax, ay = int(anchor[0]), int(anchor[1])
        self._anchor = QPoint(ax, ay)
        self._refresh_status()
        if not self._loaded_log:
            self._initial_load_log()
        self._poll()

        if self.isVisible():
            self.raise_()
            self.activateWindow()
            self._input.setFocus()
            return

        self._stop_anims()
        target = console_target_rect((ax, ay), self._screens(), self._load_geometry())
        start = expand_start_rect(target, (ax, ay))
        self.setWindowOpacity(0.0)
        self.setGeometry(*start)
        self.show()
        self.raise_()
        self.activateWindow()
        self._input.setFocus()

        group = QParallelAnimationGroup(self)
        geo = QPropertyAnimation(self, b"geometry", group)
        geo.setDuration(240)
        geo.setStartValue(QRect(*start))
        geo.setEndValue(QRect(*target))
        geo.setEasingCurve(QEasingCurve.OutCubic)
        fade = QPropertyAnimation(self, b"windowOpacity", group)
        fade.setDuration(160)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        group.addAnimation(geo)
        group.addAnimation(fade)
        self._anim = group
        group.start()

    def _animate_out(self) -> None:
        if not self.isVisible():
            return
        self._save_geometry()
        self._stop_anims()
        self._closing = True
        g = self.geometry()
        cur = (g.x(), g.y(), g.width(), g.height())
        end = expand_start_rect(cur, (self._anchor.x(), self._anchor.y()))
        anim = QPropertyAnimation(self, b"geometry", self)
        anim.setDuration(170)
        anim.setStartValue(QRect(*cur))
        anim.setEndValue(QRect(*end))
        anim.setEasingCurve(QEasingCurve.InCubic)
        self._anim_out = anim
        anim.finished.connect(self._finish_close)
        anim.start()

    def _finish_close(self) -> None:
        self._closing = False
        self._anim_out = None
        self.setWindowOpacity(1.0)
        self.hide()

    def closeEvent(self, event) -> None:  # noqa: N802
        event.ignore()
        if self.isVisible() and not self._closing:
            self._animate_out()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    # ── log tail / heartbeat ─────────────────────────────────
    def _initial_load_log(self) -> None:
        self._loaded_log = True
        text = read_log_tail(self._log_path, LOG_INITIAL_TAIL_BYTES)
        self._tail.seek_end(self._log_path)
        if text:
            self._log_edit.setPlainText(text)
            sb = self._log_edit.verticalScrollBar()
            sb.setValue(sb.maximum())
        self._log_hint.setVisible(not bool(text))
        self._log_edit.setVisible(True)

    def _append_log(self, chunk: str) -> None:
        if not chunk:
            return
        sb = self._log_edit.verticalScrollBar()
        at_bottom = sb.value() >= sb.maximum() - 4
        cursor = self._log_edit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(chunk)
        self._log_edit.setTextCursor(cursor)
        if at_bottom:
            sb.setValue(sb.maximum())
        self._log_hint.setVisible(False)

    def _refresh_status(self) -> None:
        alive = heartbeat_fresh(self._heartbeat_path)
        if alive == self._alive:
            return
        self._alive = alive
        self._status.setText("● 主程序运行中" if alive else "○ 主程序未启动")
        self._status.setProperty("alive", "true" if alive else "false")
        style = self._status.style()
        if style is not None:
            style.unpolish(self._status)
            style.polish(self._status)

    def _poll(self) -> None:
        self._refresh_status()
        if not self.isVisible():
            return
        if not self._loaded_log:
            self._initial_load_log()
            return
        chunk = self._tail.read_new(self._log_path)
        if chunk:
            self._append_log(chunk)

    # ── input ────────────────────────────────────────────────
    def _submit(self) -> None:
        raw = self._input.text().strip()
        line = format_command_line(raw)
        if line is None:
            return
        try:
            self._command_path.parent.mkdir(parents=True, exist_ok=True)
            with self._command_path.open("a", encoding="utf-8") as fp:
                fp.write(line + "\n")
        except OSError as exc:
            self._log_hint.setText(f"无法写入命令文件：{exc}")
            self._log_hint.setVisible(True)
            self._tabs.setCurrentIndex(1)
            return
        self._input.remember(raw)
        self._input.clear()
        if not self._loaded_log:
            self._initial_load_log()
        self._tabs.setCurrentIndex(1)
        self._input.setFocus()
        # Surface anything the app wrote meanwhile (e.g. a fast reply line).
        QTimer.singleShot(120, self._poll)
