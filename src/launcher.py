"""启动配置界面 — 纸与庭院风格，schema 驱动的 8 页启动器。"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src import ui_theme
from src.characters import load_characters, memory_path, voice_configs
from src.config_schema import SCHEMA, FieldSpec
from src.env_file import EnvFile, write_private
from src.memory_manager import MemoryStore
from src.memory_ui import MemoryPanel
from src.providers import (
    PURPOSES,
    TEMPLATES,
    ProviderProfile,
    ProviderStore,
    new_profile_id,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ── pure helpers (unit-tested) ──────────────────────────────


def collect_updates(
    current_values: dict[str, str],
    widget_values: dict[str, str],
    hidden_keys: set[str] | None = None,
) -> dict[str, str]:
    """Return only keys that are visible, not internal ('_' prefix) and changed."""
    hidden = set(hidden_keys or ())
    updates: dict[str, str] = {}
    for key, value in widget_values.items():
        if key.startswith("_") or key in hidden:
            continue
        if str(value) != str(current_values.get(key, "")):
            updates[key] = str(value)
    return updates


def _to_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _port_open(host: str, port: int, timeout: float = 0.2) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def tts_provider_summary(env: dict) -> tuple[str, str]:
    """Return (provider, service_url) for the launcher overview TTS row."""
    provider = (env.get("TTS_PROVIDER") or "rvc").strip().lower()
    if provider == "rvc":
        return "rvc", (env.get("RVC_URL") or "http://127.0.0.1:9890").strip()
    if provider == "gpt_sovits":
        return "gpt_sovits", (env.get("GPT_SOVITS_URL") or "http://127.0.0.1:9880").strip()
    return "pyttsx3", ""


# ── schema-driven field rows ────────────────────────────────


class _FieldRow:
    def __init__(self, spec: FieldSpec, value: str) -> None:
        self.spec = spec
        self.key = spec.key
        if spec.kind == "bool":
            w = QCheckBox()
            w.setChecked(_to_bool(value if value != "" else spec.default))
            self.getter = lambda: "true" if w.isChecked() else "false"
        elif spec.kind == "choice":
            w = QComboBox()
            items = list(spec.choices) or [spec.default]
            w.addItems(items)
            if value in items:
                w.setCurrentText(value)
            self.getter = lambda: w.currentText()
        elif spec.kind == "text":
            w = QPlainTextEdit()
            w.setPlainText(value)
            w.setFixedHeight(78)
            self.getter = lambda: w.toPlainText().strip()
        else:
            w = QLineEdit(value)
            if spec.kind == "secret":
                w.setEchoMode(QLineEdit.EchoMode.Password)
            self.getter = lambda: w.text().strip()
        self.widget = w


def _wrap_scroll(inner: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setWidget(inner)
    return scroll


def _group_rows(group: str, env: dict[str, str]) -> dict[str, _FieldRow]:
    rows: dict[str, _FieldRow] = {}
    for spec in SCHEMA:
        if spec.group == group:
            rows[spec.key] = _FieldRow(spec, env.get(spec.key, spec.default))
    return rows


def _build_form(rows: dict[str, _FieldRow]) -> QWidget:
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 8)
    layout.setSpacing(0)
    for spec_key, row in rows.items():
        spec = row.spec
        line = QWidget()
        h = QHBoxLayout(line)
        h.setContentsMargins(14, 9, 14, 9)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(QLabel(spec.label))
        if spec.help:
            hint = QLabel(spec.help)
            hint.setProperty("role", "muted")
            hint.setWordWrap(True)
            col.addWidget(hint)
        h.addLayout(col, 1)
        if spec.kind in ("int", "float", "str", "path", "secret"):
            row.widget.setMinimumWidth(230)
            row.widget.setMaximumWidth(300)
        h.addWidget(row.widget)
        line.setObjectName("fieldRow")
        line.setStyleSheet(f"QWidget#fieldRow {{ border-bottom: 1px solid {ui_theme.COLORS['line2']}; }}")
        layout.addWidget(line)
    layout.addStretch(1)
    return _wrap_scroll(container)


# ── provider editing dialog ─────────────────────────────────


class _ProfileDialog(QDialog):
    def __init__(self, profile: ProviderProfile | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("供应商配置")
        self.resize(460, 420)
        layout = QFormLayout(self)
        self._id = profile.id if profile else new_profile_id()
        self._orig = profile
        models = profile.models if profile else {}

        self.name = QLineEdit(profile.name if profile else "")
        self.protocol = QComboBox()
        self.protocol.addItems(["openai_chat", "anthropic_messages"])
        if profile and profile.protocol in ("openai_chat", "anthropic_messages"):
            self.protocol.setCurrentText(profile.protocol)
        self.base_url = QLineEdit(profile.base_url if profile else "")
        self.api_key = QLineEdit(profile.api_key if profile else "")
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.chat_model = QLineEdit(models.get("chat", ""))
        self.agent_model = QLineEdit(models.get("agent", ""))
        self.vision_model = QLineEdit(models.get("vision", ""))
        self.fast_model = QLineEdit(models.get("fast", ""))

        layout.addRow("名称", self.name)
        layout.addRow("协议", self.protocol)
        layout.addRow("Base URL", self.base_url)
        layout.addRow("API Key", self.api_key)
        layout.addRow("对话模型", self.chat_model)
        layout.addRow("Agent 模型", self.agent_model)
        layout.addRow("视觉模型", self.vision_model)
        layout.addRow("快速/摘要模型", self.fast_model)
        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addRow(box)

    def result_profile(self) -> ProviderProfile:
        orig = getattr(self, "_orig", None)
        return ProviderProfile(
            id=self._id,
            name=self.name.text().strip() or self._id,
            protocol=self.protocol.currentText(),
            base_url=self.base_url.text().strip().rstrip("/"),
            api_key=self.api_key.text().strip(),
            models={
                "chat": self.chat_model.text().strip(),
                "agent": self.agent_model.text().strip(),
                "vision": self.vision_model.text().strip(),
                "fast": self.fast_model.text().strip(),
            },
            capabilities=dict(orig.capabilities) if orig is not None else {},
            extra=dict(orig.extra) if orig is not None else {},
        )


# ── main window ─────────────────────────────────────────────


class Launcher(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Project Leaf")
        self.resize(980, 660)
        self.setStyleSheet(ui_theme.qss())

        self._env_path = PROJECT_ROOT / ".env"
        self._env_file = EnvFile(self._env_path)
        self._env = self._env_file.load()
        self._providers = ProviderStore(PROJECT_ROOT / "runtime" / "providers.json")
        self._providers.load()

        self._rows: dict[str, _FieldRow] = {}
        self._pages: dict[str, QWidget] = {}
        self._nav_buttons: dict[str, QPushButton] = {}
        self._active_ids: list[str] = self._load_active_ids()
        self._dirty_label = QLabel("配置已保存")
        self._dirty_label.setProperty("role", "muted")
        self._profile_combo = QComboBox()
        self._profile_info = QLabel("")
        self._profile_info.setProperty("role", "muted")
        self._profile_info.setWordWrap(True)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── top bar: brand + horizontal text nav + save state ──
        top = QWidget()
        top.setObjectName("topBar")
        top.setStyleSheet(
            f"QWidget#topBar {{ background: {ui_theme.COLORS['paper']};"
            f" border-bottom: 1px solid {ui_theme.COLORS['line']}; }}"
        )
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(20, 10, 20, 8)
        top_layout.setSpacing(18)
        brand = QLabel("Project Leaf")
        brand.setProperty("role", "brand")
        top_layout.addWidget(brand)
        nav_names = [
            ("overview", "总览"), ("characters", "角色"), ("voice", "语音"), ("brain", "大脑"),
            ("desktop", "桌面"), ("memory", "记忆"), ("bot", "Bot"), ("system", "系统"),
        ]
        for key, label in nav_names:
            btn = QPushButton(label)
            btn.setProperty("nav", "true")
            btn.setFlat(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self._show_page(k))
            top_layout.addWidget(btn)
            self._nav_buttons[key] = btn
        top_layout.addStretch(1)
        top_layout.addWidget(self._dirty_label)
        root.addWidget(top)

        # ── stacked pages ──
        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)
        self._build_pages()

        # ── bottom action bar ──
        bottom = QWidget()
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(20, 10, 20, 10)
        self._status_label = QLabel("")
        self._status_label.setProperty("role", "muted")
        bl.addWidget(self._status_label, 1)
        save_btn = QPushButton("保存")
        save_btn.clicked.connect(self._on_save)
        bl.addWidget(save_btn)
        bot_btn = QPushButton("保存并启动 QQ Bot")
        bot_btn.clicked.connect(self._on_save_and_launch_bot)
        bl.addWidget(bot_btn)
        self._launch_btn = QPushButton("启动桌面版")
        self._launch_btn.setObjectName("launchBtn")
        self._launch_btn.clicked.connect(self._on_save_and_launch)
        bl.addWidget(self._launch_btn)
        root.addWidget(bottom)

        self._show_page("overview")
        self._refresh_profiles()

    # ── nav ────────────────────────────────────────────────
    def _show_page(self, key: str) -> None:
        page = self._pages.get(key)
        if page is None:
            return
        self._stack.setCurrentWidget(page)
        for k, btn in self._nav_buttons.items():
            btn.setProperty("active", "true" if k == key else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    # ── page builders ──────────────────────────────────────
    def _build_pages(self) -> None:
        self._pages["overview"] = self._build_overview()
        self._pages["characters"] = self._build_characters()
        self._pages["voice"] = self._build_group_page("voice", "语音", "语音合成（TTS）设置；语音输入已移除。")
        self._pages["brain"] = self._build_brain()
        self._pages["desktop"] = self._build_group_page("ui", "桌面", "桌宠窗口与外观。")
        self._pages["memory"] = self._build_memory()
        self._pages["bot"] = self._build_bot()
        self._pages["system"] = self._build_group_page("system", "系统", "默认提示词、记忆与自动话题。")
        for page in self._pages.values():
            self._stack.addWidget(page)

    def _page_shell(self, title: str, subtitle: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("page")
        page.setStyleSheet(f"QWidget#page {{ background: {ui_theme.COLORS['paper']}; }}")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 18, 24, 12)
        layout.setSpacing(4)
        t = QLabel(title)
        t.setProperty("role", "title")
        layout.addWidget(t)
        sub = QLabel(subtitle)
        sub.setProperty("role", "muted")
        layout.addWidget(sub)
        layout.addSpacing(8)
        return page, layout

    def _build_group_page(self, group: str, title: str, subtitle: str) -> QWidget:
        page, layout = self._page_shell(title, subtitle)
        rows = _group_rows(group, self._env)
        self._rows.update(rows)
        layout.addWidget(_build_form(rows), 1)
        return page

    def _build_overview(self) -> QWidget:
        page, layout = self._page_shell("总览", "确认各项服务状态，然后启动。")
        env = self._env
        box = QWidget()
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(0, 0, 0, 0)
        box_layout.setSpacing(0)

        def status_row(name: str, detail: str, status: str, warn: bool) -> None:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(14, 10, 14, 10)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(QLabel(name))
            d = QLabel(detail)
            d.setProperty("role", "muted")
            col.addWidget(d)
            h.addLayout(col, 1)
            s = QLabel(status)
            if warn:
                s.setProperty("role", "warn")
            else:
                s.setProperty("role", "muted")
            h.addWidget(s)
            row.setObjectName("statusRow")
            row.setStyleSheet(f"QWidget#statusRow {{ border-bottom: 1px solid {ui_theme.COLORS['line2']}; }}")
            box_layout.addWidget(row)

        api_key = env.get("OPENAI_API_KEY", "")
        status_row("大模型", env.get("OPENAI_MODEL", "deepseek-flash"), "可用" if api_key else "未配置", not api_key)
        provider, tts_url = tts_provider_summary(env)
        if provider in ("rvc", "gpt_sovits"):
            host_port = tts_url.split("://")[-1].split(":")
            host = host_port[0] or "127.0.0.1"
            default_port = 9890 if provider == "rvc" else 9880
            port = int(host_port[1]) if len(host_port) > 1 and host_port[1].isdigit() else default_port
            running = _port_open(host, port)
            label = "RVC" if provider == "rvc" else "GPT-SoVITS"
            status_row("语音合成", f"{label} · {tts_url}", "运行中" if running else "服务未启动（用时按需启动）", not running)
        else:
            status_row("语音合成", "pyttsx3 系统朗读", "可用", False)
        awareness_on = _to_bool(env.get("SCREEN_AWARENESS_ENABLED", "true"))
        status_row(
            "屏幕感知",
            f"每 {env.get('SCREEN_AWARENESS_INTERVAL_SECONDS', '45')} 秒智能心跳",
            "已开启" if awareness_on else "已暂停",
            not awareness_on,
        )
        status_row("屏幕识图", "截图直传主模型", "就绪" if api_key else "未配置", not api_key)

        active = [c.strip() for c in env.get("ACTIVE_CHARACTERS", "mutsumi").split(",") if c.strip()]
        packs = load_characters(PROJECT_ROOT / "characters")
        names = "、".join(packs[c].name if c in packs else c for c in active) or "（无）"
        status_row("同屏角色", names, f"主角色：{packs[active[0]].name if active and active[0] in packs else '—'}", False)

        layout.addWidget(box)
        layout.addSpacing(10)
        actions = QHBoxLayout()
        start_btn = QPushButton("启动桌面版")
        start_btn.setProperty("role", "primary")
        start_btn.clicked.connect(self._on_save_and_launch)
        actions.addWidget(start_btn)
        bot_link = QPushButton("启动 QQ Bot →")
        bot_link.setProperty("role", "link")
        bot_link.clicked.connect(self._on_save_and_launch_bot)
        actions.addWidget(bot_link)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addStretch(1)
        return page

    def _load_active_ids(self) -> list[str]:
        raw = self._env.get("ACTIVE_CHARACTERS", "mutsumi")
        return [c.strip() for c in raw.split(",") if c.strip()]

    def _build_characters(self) -> QWidget:
        page, layout = self._page_shell("角色", "角色包在 characters/<id>/character.json；第一个同屏角色为主角色。")
        self._chars_list = QVBoxLayout()
        self._chars_list.setSpacing(6)
        holder = QWidget()
        holder.setLayout(self._chars_list)
        layout.addWidget(holder)
        self._refresh_characters()
        layout.addStretch(1)
        return page

    def _refresh_characters(self) -> None:
        while self._chars_list.count():
            item = self._chars_list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        packs = load_characters(PROJECT_ROOT / "characters")
        for cid, pack in packs.items():
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(10, 8, 10, 8)
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {pack.accent_color};")
            h.addWidget(dot)
            name = QLabel(pack.name)
            h.addWidget(name)
            if cid in self._active_ids:
                tag = QLabel("主角色" if self._active_ids[0] == cid else "同屏")
                tag.setProperty("role", "muted")
                h.addWidget(tag)
            voices = voice_configs(pack) if pack.desktop else []
            vlabel = QLabel(f"语音：{' / '.join(v.display_name for v in voices)}" if voices else "语音：无（不出声）")
            vlabel.setProperty("role", "muted")
            h.addWidget(vlabel)
            preview = QPushButton("试听")
            preview.setEnabled(bool(voices) and any(v.gpt_sovits or v.rvc for v in voices))
            if voices:
                v0 = next((v for v in voices if v.gpt_sovits or v.rvc), None)
                if v0 is not None:
                    preview.clicked.connect(lambda _=False, p=pack, v=v0: self._on_preview_voice(p, v))
            h.addWidget(preview)
            h.addStretch(1)
            if cid in self._active_ids:
                idx = self._active_ids.index(cid)
                up = QPushButton("上移")
                up.setEnabled(idx > 0)
                up.clicked.connect(lambda _=False, c=cid: self._move_active(c, -1))
                h.addWidget(up)
                remove = QPushButton("移出同屏")
                remove.clicked.connect(lambda _=False, c=cid: self._toggle_active(c))
                h.addWidget(remove)
            else:
                add = QPushButton("加入同屏")
                add.setEnabled(bool(pack.desktop))
                add.clicked.connect(lambda _=False, c=cid: self._toggle_active(c))
                h.addWidget(add)
            row.setObjectName("charRow")
            row.setStyleSheet(f"QWidget#charRow {{ border-bottom: 1px solid {ui_theme.COLORS['line2']}; }}")
            self._chars_list.addWidget(row)

    def _move_active(self, cid: str, delta: int) -> None:
        if cid not in self._active_ids:
            return
        i = self._active_ids.index(cid)
        j = i + delta
        if 0 <= j < len(self._active_ids):
            self._active_ids[i], self._active_ids[j] = self._active_ids[j], self._active_ids[i]
            self._mark_dirty()
            self._refresh_characters()

    def _toggle_active(self, cid: str) -> None:
        if cid in self._active_ids:
            if len(self._active_ids) > 1:
                self._active_ids.remove(cid)
        else:
            self._active_ids.append(cid)
        self._mark_dirty()
        self._refresh_characters()

    def _build_brain(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        page.setStyleSheet(f"QWidget#page {{ background: {ui_theme.COLORS['paper']}; }}")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(24, 18, 24, 12)
        v.setSpacing(8)
        for title, group in (("接口 · 大模型", "llm"), ("屏幕感知", "screen"), ("角色互聊", "group"), ("Agent", "agent")):
            t = QLabel(title)
            t.setProperty("role", "title")
            v.addWidget(t)
            rows = _group_rows(group, self._env)
            self._rows.update(rows)
            form = _build_form(rows)
            form.setMaximumHeight(250)
            v.addWidget(form)
        # providers panel
        t = QLabel("供应商（API profiles）")
        t.setProperty("role", "title")
        v.addWidget(t)
        pr = QHBoxLayout()
        pr.addWidget(self._profile_combo, 1)
        for label, cb in (
            ("测试连接", self._on_test_profile),
            ("新建", lambda: self._on_edit_profile(None)),
            ("编辑", self._on_edit_current_profile),
            ("删除", self._on_delete_profile),
            ("导出", self._on_export_profiles),
            ("导入", self._on_import_profiles),
        ):
            b = QPushButton(label)
            b.clicked.connect(cb)
            pr.addWidget(b)
        v.addLayout(pr)
        v.addWidget(self._profile_info)
        v.addStretch(1)
        outer.addWidget(_wrap_scroll(inner))
        return page

    def _refresh_profiles(self) -> None:
        self._profile_combo.clear()
        for p in self._providers.profiles():
            self._profile_combo.addItem(f"{p.name} ({p.protocol})", p.id)
        parts = []
        for purpose in PURPOSES:
            prof = self._providers.active(purpose)
            parts.append(f"{purpose}: {prof.name if prof else '—'}")
        self._profile_info.setText("   ".join(parts))

    def _current_profile(self) -> ProviderProfile | None:
        pid = self._profile_combo.currentData()
        return self._providers.get(pid) if pid else None

    def _on_edit_profile(self, _unused=None) -> None:
        dlg = _ProfileDialog(None, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._providers.upsert(dlg.result_profile())
            self._refresh_profiles()

    def _on_edit_current_profile(self) -> None:
        prof = self._current_profile()
        if prof is None:
            return
        dlg = _ProfileDialog(prof, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._providers.upsert(dlg.result_profile())
            self._refresh_profiles()

    def _on_delete_profile(self) -> None:
        prof = self._current_profile()
        if prof and self._providers.delete(prof.id):
            self._refresh_profiles()

    def _on_export_profiles(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出供应商配置", "leaf_providers.json", "JSON (*.json)")
        if not path:
            return
        try:
            Path(path).write_text(
                (PROJECT_ROOT / "runtime" / "providers.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            self._status_label.setText("已导出供应商配置（含 API key，请勿外传）。")
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def _on_import_profiles(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入供应商配置", "", "JSON (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("格式不正确")
            write_private(
                PROJECT_ROOT / "runtime" / "providers.json",
                json.dumps(data, ensure_ascii=False, indent=2),
            )
            self._providers.load()
            self._refresh_profiles()
            self._status_label.setText("已导入供应商配置。")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            QMessageBox.warning(self, "导入失败", str(exc))

    def _on_preview_voice(self, pack, voice) -> None:
        import threading
        import time as _time

        from PySide6.QtCore import QTimer

        def set_status(msg: str) -> None:
            try:
                QTimer.singleShot(0, self, lambda m=msg: self._status_label.setText(m))
            except Exception:  # noqa: BLE001
                pass

        def worker() -> None:
            try:
                import sounddevice as sd
                from src.tts_manager import TTSManager

                settings = self._tts_settings()
                manager = TTSManager(settings)
                set_status("试听：正在确认语音服务…")
                t0 = _time.monotonic()
                if not manager.ensure_running(timeout=120.0):
                    if settings.tts_provider == "rvc":
                        msg = (
                            "试听失败：RVC 服务未运行且无法自动启动。"
                            "请在「语音」页检查 RVC_DIR / RVC_RUNTIME_PYTHON，或先运行 scripts/setup_rvc.py。"
                        )
                    else:
                        msg = (
                            "试听失败：GPT-SoVITS 未运行且无法自动启动。"
                            "请在「语音」页检查 GPT_SOVITS_API_DIR / RUNTIME_PYTHON / MODEL_PTH / MODEL_CKPT 配置，或手动启动服务。"
                        )
                    print(f"[试听] {msg}")
                    set_status(msg)
                    return
                took = _time.monotonic() - t0
                if took > 2.0:
                    set_status(f"试听：语音服务已启动（{took:.0f}s），正在合成…")
                speaker = manager.speaker_for(voice)
                if speaker is None:
                    set_status("试听失败：当前合成引擎与角色语音配置不匹配（检查 TTS_PROVIDER 与角色 rvc/gpt_sovits 配置）")
                    return
                data, sr = speaker.synthesize(f"你好，我是{pack.name}。")
                set_status(f"试听：正在播放「{pack.name}」…")
                sd.play(data, sr)
                sd.wait()
                set_status(f"试听完成：「{pack.name}」")
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                if len(msg) > 140:
                    msg = msg[:140] + "…"
                print(f"[试听] 失败：{msg}")
                set_status(f"试听失败：{msg}")

        threading.Thread(target=worker, daemon=True).start()

    def _tts_settings(self):
        from types import SimpleNamespace

        from src.config import _to_bool, _to_float, _to_int

        env = self._env

        def g(key: str, default: str = "") -> str:
            return (env.get(key) or default).strip()

        return SimpleNamespace(
            tts_provider=g("TTS_PROVIDER", "rvc").lower(),
            rvc_url=g("RVC_URL", "http://127.0.0.1:9890"),
            rvc_dir=g("RVC_DIR", "RVC"),
            rvc_runtime_python=g("RVC_RUNTIME_PYTHON", "RVC/.venv/Scripts/python.exe"),
            rvc_device=g("RVC_DEVICE", "cuda:0"),
            rvc_timeout=max(10, _to_int(g("RVC_TIMEOUT", "120"), 120)),
            edge_tts_voice=g("EDGE_TTS_VOICE", "zh-CN-XiaoxiaoNeural"),
            edge_tts_rate=g("EDGE_TTS_RATE", "+0%"),
            edge_tts_pitch=g("EDGE_TTS_PITCH", "+0Hz"),
            edge_tts_volume=g("EDGE_TTS_VOLUME", "+0%"),
            gpt_sovits_url=g("GPT_SOVITS_URL", "http://127.0.0.1:9880"),
            gpt_sovits_text_lang=g("GPT_SOVITS_TEXT_LANG", "zh"),
            gpt_sovits_prompt_lang=g("GPT_SOVITS_PROMPT_LANG", "ja"),
            gpt_sovits_prompt_text=g("GPT_SOVITS_PROMPT_TEXT", ""),
            gpt_sovits_ref_wav=g("GPT_SOVITS_REF_WAV", ""),
            gpt_sovits_speed=_to_float(g("GPT_SOVITS_SPEED", "1.0"), 1.0),
            gpt_sovits_timeout=max(10, _to_int(g("GPT_SOVITS_TIMEOUT", "180"), 180)),
            gpt_sovits_split_text=_to_bool(g("GPT_SOVITS_SPLIT_TEXT", "false")),
            gpt_sovits_api_dir=g("GPT_SOVITS_API_DIR", ""),
            gpt_sovits_runtime_python=g("GPT_SOVITS_RUNTIME_PYTHON", ""),
            gpt_sovits_model_pth=g("GPT_SOVITS_MODEL_PTH", ""),
            gpt_sovits_model_ckpt=g("GPT_SOVITS_MODEL_CKPT", ""),
            tts_keep_alive=True,
            tts_idle_stop_seconds=0,
        )

    def _on_test_profile(self) -> None:
        prof = self._current_profile()
        if prof is None:
            return
        from src.llm_factory import probe_capabilities

        self._profile_info.setText("正在测试连接…")
        QApplication.processEvents()
        caps = probe_capabilities(prof)
        marks = {k: ("✓" if v else "✗") for k, v in caps.items()}
        self._profile_info.setText(
            f"能力：chat {marks['chat']}  stream {marks['stream']}  vision {marks['vision']}  tools {marks['tools']}"
        )
        prof.capabilities = caps
        self._providers.upsert(prof)

    def _build_memory(self) -> QWidget:
        page, layout = self._page_shell("记忆", "按角色分组的桌面记忆，以及 Bot 群聊记忆。")
        tabs = QTabWidget()
        packs = load_characters(PROJECT_ROOT / "characters")
        runtime_dir = PROJECT_ROOT / "runtime"
        for cid in self._active_ids or ["mutsumi"]:
            store = MemoryStore(memory_path(runtime_dir, cid))
            store.load()
            name = packs[cid].name if cid in packs else cid
            tabs.addTab(MemoryPanel(store), f"{name} 记忆")
        bot_store = MemoryStore(runtime_dir / "bot_memory.json")
        bot_store.load()
        tabs.addTab(MemoryPanel(bot_store), "Bot 记忆")
        layout.addWidget(tabs, 1)
        return page

    def _build_bot(self) -> QWidget:
        page, layout = self._page_shell("Bot", "QQ 群聊机器人设置。")
        rows = _group_rows("bot", self._env)
        self._rows.update(rows)
        form = _build_form(rows)
        form.setMaximumHeight(260)
        layout.addWidget(form)
        # persona switch
        line = QHBoxLayout()
        line.addWidget(QLabel("当前 Bot 人设"))
        self._persona_combo = QComboBox()
        packs = load_characters(PROJECT_ROOT / "characters")
        manifest_path = PROJECT_ROOT / "characters" / "manifest.json"
        active = "mutsumi"
        try:
            active = json.loads(manifest_path.read_text(encoding="utf-8")).get("active", active)
        except (OSError, json.JSONDecodeError):
            pass
        for cid, pack in packs.items():
            if pack.bot:
                self._persona_combo.addItem(pack.name, cid)
                if cid == active:
                    self._persona_combo.setCurrentIndex(self._persona_combo.count() - 1)
        line.addWidget(self._persona_combo)
        switch_btn = QPushButton("设为激活人设")
        switch_btn.clicked.connect(self._on_switch_persona)
        line.addWidget(switch_btn)
        line.addStretch(1)
        layout.addLayout(line)
        layout.addStretch(1)
        return page

    def _on_switch_persona(self) -> None:
        pid = self._persona_combo.currentData()
        if not pid:
            return
        from src.bot.persona_manager import PersonaManager

        pm = PersonaManager(PROJECT_ROOT / "characters")
        pm.load()
        pm.switch(pid)
        cmd_file = PROJECT_ROOT / "runtime" / "bot_commands.jsonl"
        cmd_file.parent.mkdir(parents=True, exist_ok=True)
        with cmd_file.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps({"command": "switch_persona", "persona_id": pid}, ensure_ascii=False) + "\n")
        self._status_label.setText(f"已切换 Bot 人设为: {pm.active_name}")

    # ── collect / save / launch ────────────────────────────
    def _collect_widget_values(self) -> dict[str, str]:
        values = {key: row.getter() for key, row in self._rows.items()}
        values["ACTIVE_CHARACTERS"] = ",".join(self._active_ids)
        return values

    def _mark_dirty(self) -> None:
        self._dirty_label.setText("有未保存更改")

    def _collect(self) -> dict[str, str]:
        updates = collect_updates(self._env, self._collect_widget_values())
        updates.pop("ACTIVE_CHARACTERS", None)
        updates["ACTIVE_CHARACTERS"] = ",".join(self._active_ids)
        if updates.get("ACTIVE_CHARACTERS") == self._env.get("ACTIVE_CHARACTERS", ""):
            updates.pop("ACTIVE_CHARACTERS")
        return updates

    def _persist(self) -> None:
        updates = self._collect()
        if updates:
            self._env_file.load()
            self._env_file.save(updates)
            self._env.update(updates)
        self._dirty_label.setText("配置已保存")

    def _on_save(self) -> None:
        self._persist()
        self._status_label.setText("配置已保存。")

    def _on_save_and_launch(self) -> None:
        self._persist()
        try:
            subprocess.Popen([sys.executable, "-m", "src.app"], cwd=str(PROJECT_ROOT))
        except OSError as exc:
            QMessageBox.critical(self, "启动失败", f"无法启动语音助手:\n{exc}")
            return
        self._status_label.setText("语音助手已启动。")

    def _on_save_and_launch_bot(self) -> None:
        self._persist()
        try:
            subprocess.Popen([sys.executable, "run_bot.py"], cwd=str(PROJECT_ROOT))
        except OSError as exc:
            QMessageBox.critical(self, "启动失败", f"无法启动 QQ Bot:\n{exc}")
            return
        self._status_label.setText("QQ Bot 已启动（新窗口）。")


def main() -> None:
    app = QApplication([])
    win = Launcher()
    win.show()
    app.exec()


if __name__ == "__main__":
    main()
