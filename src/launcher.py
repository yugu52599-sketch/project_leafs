"""启动配置界面 — 纸与庭院风格，schema 驱动的 8 页启动器。"""

from __future__ import annotations

import json
import socket
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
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
    QSpinBox,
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
from src.win_launch import spawn_python
from src.providers import (
    PURPOSES,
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


def onscreen_cap_for(active_count: int, configured: str | int) -> int:
    """同屏上限至少覆盖当前选中的角色数，避免启动时静默截掉后面的角色。"""
    try:
        cap = max(1, int(configured))
    except (TypeError, ValueError):
        cap = 3
    return max(cap, max(1, int(active_count)))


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


# ── per-character voice model config (characters/<id>/character.json) ──

# (section, engine label, ((field, label, kind, suffix), ...)); field may be dotted
VOICE_MODEL_SPECS: tuple[tuple[str, str, tuple[tuple[str, str, str, str], ...]], ...] = (
    (
        "rvc",
        "RVC",
        (
            ("model_path", "模型文件 (.pth)", "path", ".pth"),
            ("index_path", "索引文件 (.index，可选)", "path", ".index"),
            ("f0_up_key", "变调 f0_up_key（半音）", "int", ""),
            ("base_tts.voice", "基础音色（可选，覆盖 EDGE_TTS_VOICE）", "str", ""),
        ),
    ),
    (
        "gpt_sovits",
        "GPT-SoVITS",
        (
            ("gpt_model_path", "GPT 权重 (.ckpt)", "path", ".ckpt"),
            ("sovits_model_path", "SoVITS 权重 (.pth)", "path", ".pth"),
            ("ref_wav", "参考音频 (.wav)", "path", ".wav"),
            ("prompt_text", "参考文本", "str", ""),
            ("prompt_lang", "参考语言", "str", ""),
        ),
    ),
)


def voice_field_value(voice: dict, section: str, field: str) -> str | int:
    """Read a (possibly dotted) field from a voice's rvc/gpt_sovits section."""
    cur = voice.get(section)
    for part in field.split("."):
        if not isinstance(cur, dict):
            return ""
        cur = cur.get(part)
    if cur is None:
        return ""
    if isinstance(cur, str) and not cur.strip():
        return ""
    return cur


def _set_nested(section: dict, dotted: str, value) -> None:
    parts = dotted.split(".")
    target = section
    for part in parts[:-1]:
        nxt = target.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            target[part] = nxt
        target = nxt
    target[parts[-1]] = value


def _remove_nested(section: dict, dotted: str) -> None:
    parts = dotted.split(".")
    target = section
    for part in parts[:-1]:
        nxt = target.get(part)
        if not isinstance(nxt, dict):
            return
        target = nxt
    target.pop(parts[-1], None)


def _prune_empty(section: dict) -> None:
    for key in list(section):
        if isinstance(section[key], dict):
            _prune_empty(section[key])
            if not section[key]:
                section.pop(key)


def apply_voice_edits(doc: dict, edits: dict[str, dict]) -> dict:
    """Apply {voice_id: {section: {dotted_field: value}}} edits into a character.json dict.

    Empty values remove the field; empty sub-dicts are pruned; everything else in the
    character pack (other voices, other rvc/gpt_sovits keys) is preserved.
    """
    desktop = doc.get("desktop")
    if not isinstance(desktop, dict):
        return doc
    voices = desktop.get("voices")
    if not isinstance(voices, list):
        return doc
    by_id = {str(v.get("id")): v for v in voices if isinstance(v, dict)}
    for voice_id, sections in (edits or {}).items():
        voice = by_id.get(str(voice_id))
        if voice is None:
            continue
        for section_name, fields in (sections or {}).items():
            if section_name not in ("rvc", "gpt_sovits"):
                continue
            cur = voice.get(section_name)
            if not isinstance(cur, dict):
                cur = {}
            for field, value in (fields or {}).items():
                if value is None or value == "":
                    _remove_nested(cur, field)
                else:
                    _set_nested(cur, field, value)
            _prune_empty(cur)
            if cur:
                voice[section_name] = cur
            else:
                voice.pop(section_name, None)
    return doc


def save_voice_edits(character_path: Path, edits: dict[str, dict]) -> bool:
    """Apply voice-model edits to one character.json on disk; True if the file changed."""
    try:
        doc = json.loads(character_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    orig = json.loads(json.dumps(doc))
    apply_voice_edits(doc, edits)
    if doc == orig:
        return False
    try:
        character_path.write_text(
            json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except OSError:
        return False
    return True


def project_relative_path(path: str | Path, root: Path | None = None) -> str:
    """Project-relative POSIX path when inside the project, else the original path."""
    base = (root or PROJECT_ROOT).resolve()
    p = Path(path).expanduser()
    try:
        return p.resolve().relative_to(base).as_posix()
    except (OSError, ValueError):
        return str(path)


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


def _build_form(rows: dict[str, _FieldRow], scroll: bool = True) -> QWidget:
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
    return _wrap_scroll(container) if scroll else container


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
        self._voice_fields: list[dict] = []
        self._pages: dict[str, QWidget] = {}
        self._nav_buttons: dict[str, QPushButton] = {}
        self._active_ids: list[str] = self._load_active_ids()
        self._cap_row: _FieldRow | None = None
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
        self._pages["voice"] = self._build_voice()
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

    def _build_voice(self) -> QWidget:
        page, layout = self._page_shell(
            "语音", "语音合成（TTS）设置；每个角色的语音模型写在各自的 characters/<id>/character.json。"
        )
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 0, 8)
        v.setSpacing(8)
        rows = _group_rows("voice", self._env)
        self._rows.update(rows)
        v.addWidget(_build_form(rows, scroll=False))

        title = QLabel("角色语音模型")
        title.setProperty("role", "title")
        v.addWidget(title)
        hint = QLabel(
            "按角色/语音配置模型文件与参数（保存时写回对应的 character.json）。"
            "RVC 填了「模型文件」该语音才会出声，清空即恢复只出文字；"
            "模型文件建议放在 characters/<id>/rvc/（ASCII 文件名）。"
        )
        hint.setProperty("role", "muted")
        hint.setWordWrap(True)
        v.addWidget(hint)
        packs = load_characters(PROJECT_ROOT / "characters")
        for cid, pack in packs.items():
            if not pack.desktop:
                continue
            raw_voices = pack.desktop.get("voices") or []
            if raw_voices:
                v.addWidget(self._build_voice_card(cid, pack, raw_voices))
        v.addStretch(1)
        layout.addWidget(_wrap_scroll(inner), 1)
        return page

    def _build_voice_card(self, cid: str, pack, raw_voices: list[dict]) -> QWidget:
        card = QWidget()
        box = QVBoxLayout(card)
        box.setContentsMargins(0, 4, 0, 6)
        box.setSpacing(0)
        header = QLabel(f"{pack.name}（{cid}）")
        header.setStyleSheet("font-weight: 600;")
        box.addWidget(header)
        char_path = PROJECT_ROOT / "characters" / cid / "character.json"
        for raw in raw_voices:
            if not isinstance(raw, dict):
                continue
            vid = str(raw.get("id") or "")
            if not vid:
                continue
            display = str(raw.get("display_name") or vid)
            default_tag = " · 默认" if raw.get("default") else ""
            vhead = QLabel(f"&nbsp;&nbsp;{display}（{vid}）{default_tag}")
            vhead.setProperty("role", "muted")
            box.addWidget(vhead)
            for section, engine, specs in VOICE_MODEL_SPECS:
                shead = QLabel(f"&nbsp;&nbsp;&nbsp;&nbsp;{engine}")
                shead.setProperty("role", "muted")
                box.addWidget(shead)
                for field, label, kind, suffix in specs:
                    box.addWidget(
                        self._voice_model_row(
                            char_path, vid, raw, section, field, label, kind, suffix
                        )
                    )
        return card

    def _voice_model_row(
        self,
        char_path: Path,
        voice_id: str,
        raw_voice: dict,
        section: str,
        field: str,
        label: str,
        kind: str,
        suffix: str,
    ) -> QWidget:
        line = QWidget()
        h = QHBoxLayout(line)
        h.setContentsMargins(36, 6, 14, 6)
        h.addWidget(QLabel(label), 1)
        current = voice_field_value(raw_voice, section, field)
        if kind == "int":
            w = QSpinBox()
            w.setRange(-24, 24)
            try:
                w.setValue(int(current))
            except (TypeError, ValueError):
                w.setValue(0)
            getter = lambda w=w: int(w.value())
            h.addWidget(w)
        else:
            w = QLineEdit(str(current or ""))
            w.setMinimumWidth(260)
            w.setMaximumWidth(360)
            getter = lambda w=w: w.text().strip()
            h.addWidget(w, 1)
            if kind == "path":
                browse = QPushButton("浏览…")
                browse.clicked.connect(
                    lambda _=False, w=w, sfx=suffix: self._browse_voice_file(w, sfx)
                )
                h.addWidget(browse)
        line.setObjectName("fieldRow")
        line.setStyleSheet(f"QWidget#fieldRow {{ border-bottom: 1px solid {ui_theme.COLORS['line2']}; }}")
        self._voice_fields.append(
            {
                "char_path": char_path,
                "voice_id": voice_id,
                "section": section,
                "field": field,
                "getter": getter,
            }
        )
        return line

    def _browse_voice_file(self, line_edit: QLineEdit, suffix: str) -> None:
        current = line_edit.text().strip()
        start_dir = str(PROJECT_ROOT)
        if current:
            candidate = Path(current).expanduser()
            if not candidate.is_absolute():
                candidate = PROJECT_ROOT / candidate
            if candidate.parent.is_dir():
                start_dir = str(candidate.parent)
        name_filter = f"模型/音频 (*{suffix});;所有文件 (*)" if suffix else "所有文件 (*)"
        path, _ = QFileDialog.getOpenFileName(self, "选择文件", start_dir, name_filter)
        if path:
            line_edit.setText(project_relative_path(path))

    def _collect_voice_edits(self) -> dict[Path, dict[str, dict]]:
        out: dict[Path, dict[str, dict]] = {}
        for item in self._voice_fields:
            edits = out.setdefault(item["char_path"], {})
            sections = edits.setdefault(item["voice_id"], {})
            fields = sections.setdefault(item["section"], {})
            fields[item["field"]] = item["getter"]()
        return out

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
        provider_store = ProviderStore(PROJECT_ROOT / "runtime" / "providers.json")
        provider_store.load()
        active_chat = provider_store.active("chat")
        has_key = bool(api_key) or bool(active_chat is not None and active_chat.api_key)
        status_row("大模型", env.get("OPENAI_MODEL", "deepseek-flash"), "可用" if has_key else "未配置", not has_key)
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
        status_row("屏幕识图", "截图直传主模型", "就绪" if has_key else "未配置", not has_key)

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
        spec = next(s for s in SCHEMA if s.key == "MAX_ONSCREEN_CHARACTERS")
        self._cap_row = _FieldRow(spec, self._env.get(spec.key, spec.default))
        self._rows[spec.key] = self._cap_row
        layout.addSpacing(8)
        layout.addWidget(_build_form({spec.key: self._cap_row}, scroll=False))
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

    def _sync_cap_to_active(self) -> None:
        """加入角色超过同屏上限时自动把上限调大（输入框同步显示）。"""
        row = self._cap_row
        if row is None:
            return
        need = len(self._active_ids)
        try:
            cur = int(row.getter())
        except (TypeError, ValueError):
            cur = 0
        if cur < need:
            row.widget.setText(str(need))

    def _toggle_active(self, cid: str) -> None:
        if cid in self._active_ids:
            if len(self._active_ids) > 1:
                self._active_ids.remove(cid)
        else:
            self._active_ids.append(cid)
            self._sync_cap_to_active()
        self._mark_dirty()
        self._refresh_characters()

    def _on_open_group_prompts(self) -> None:
        path = PROJECT_ROOT / "prompts" / "group_chat.json"
        if not path.is_file():
            self._status_label.setText(f"找不到提示词文件：{path}")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self._status_label.setText(f"无法用默认程序打开，请手动打开：{path}")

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
            if group == "group":
                hint_line = QHBoxLayout()
                prompt_hint = QLabel(
                    "群聊提示词（「她们聊聊」/接话的指令）在 prompts/group_chat.json，"
                    "可直接用文本编辑器修改，保存后重启桌面版生效。"
                )
                prompt_hint.setProperty("role", "muted")
                prompt_hint.setWordWrap(True)
                hint_line.addWidget(prompt_hint, 1)
                open_btn = QPushButton("打开提示词文件")
                open_btn.clicked.connect(self._on_open_group_prompts)
                hint_line.addWidget(open_btn)
                v.addLayout(hint_line)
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
            if prof is None:
                parts.append(f"{purpose}: —")
                continue
            model = prof.models.get(purpose) or prof.models.get("fast") or prof.models.get("chat") or ""
            parts.append(f"{purpose}: {prof.name}" + (f" · {model}" if model else ""))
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
            manager = None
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
            finally:
                # 试听临时拉起的语音服务用完就停，不留孤儿进程
                if manager is not None:
                    try:
                        manager.shutdown()
                    except Exception:  # noqa: BLE001
                        pass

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

        def worker() -> None:
            try:
                caps = probe_capabilities(prof)
            except Exception as exc:  # noqa: BLE001
                caps = {"chat": False, "stream": False, "vision": False, "tools": False}
                print(f"[供应商] 测试连接失败：{exc}")

            def apply() -> None:
                marks = {k: ("✓" if v else "✗") for k, v in caps.items()}
                self._profile_info.setText(
                    f"能力：chat {marks['chat']}  stream {marks['stream']}  vision {marks['vision']}  tools {marks['tools']}"
                )
                prof.capabilities = caps
                self._providers.upsert(prof)

            try:
                from PySide6.QtCore import QTimer

                QTimer.singleShot(0, self, apply)
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=worker, daemon=True).start()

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
        values = self._collect_widget_values()
        values["MAX_ONSCREEN_CHARACTERS"] = str(
            onscreen_cap_for(len(self._active_ids), values.get("MAX_ONSCREEN_CHARACTERS", "3"))
        )
        updates = collect_updates(self._env, values)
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
        changed_voices = False
        for char_path, edits in self._collect_voice_edits().items():
            if save_voice_edits(char_path, edits):
                changed_voices = True
        self._dirty_label.setText("配置已保存")
        if changed_voices:
            self._refresh_characters()

    def _on_save(self) -> None:
        self._persist()
        self._status_label.setText("配置已保存。")

    def _on_save_and_launch(self) -> None:
        self._persist()
        try:
            spawn_python(["-m", "src.app"], "app.log", cwd=PROJECT_ROOT)
        except OSError as exc:
            QMessageBox.critical(self, "启动失败", f"无法启动语音助手:\n{exc}")
            return
        self._status_label.setText("语音助手已启动（后台运行，日志见 runtime/logs/app.log）。")

    def _on_save_and_launch_bot(self) -> None:
        self._persist()
        try:
            spawn_python(["run_bot.py"], "bot.log", cwd=PROJECT_ROOT)
        except OSError as exc:
            QMessageBox.critical(self, "启动失败", f"无法启动 QQ Bot:\n{exc}")
            return
        self._status_label.setText("QQ Bot 已启动（后台运行，日志见 runtime/logs/bot.log）。")


def main() -> None:
    app = QApplication([])
    win = Launcher()
    win.show()
    app.exec()


if __name__ == "__main__":
    main()
