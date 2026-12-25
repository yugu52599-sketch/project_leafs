"""启动配置界面 — 在启动语音助手前可视化编辑 .env 配置。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time as _time_module
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

# ── dark theme ──────────────────────────────────────────────

_DARK_STYLE = """
QMainWindow, QWidget {
    background-color: #1e1e2e;
    color: #cdd6f4;
    font-size: 13px;
}
QTabWidget::pane {
    border: 1px solid #45475a;
    background: #1e1e2e;
}
QTabBar::tab {
    background: #313244;
    color: #a6adc8;
    padding: 8px 18px;
    border: 1px solid #45475a;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background: #1e1e2e;
    color: #cdd6f4;
    border-bottom: 2px solid #89b4fa;
}
QTabBar::tab:hover:!selected {
    background: #45475a;
}
QLineEdit, QComboBox, QPlainTextEdit {
    background: #313244;
    color: #cdd6f4;
    border: 1px solid #45475a;
    border-radius: 4px;
    padding: 4px 8px;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border-color: #89b4fa;
}
QComboBox::drop-down {
    border: none;
}
QComboBox QAbstractItemView {
    background: #313244;
    color: #cdd6f4;
    selection-background-color: #45475a;
}
QCheckBox {
    color: #cdd6f4;
    spacing: 6px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #45475a;
    border-radius: 3px;
    background: #313244;
}
QCheckBox::indicator:checked {
    background: #89b4fa;
    border-color: #89b4fa;
}
QPushButton {
    background: #45475a;
    color: #cdd6f4;
    border: 1px solid #585b70;
    border-radius: 4px;
    padding: 6px 16px;
}
QPushButton:hover {
    background: #585b70;
}
QPushButton:pressed {
    background: #313244;
}
QPushButton#launchBtn {
    background: #a6e3a1;
    color: #1e1e2e;
    font-weight: bold;
    border: 1px solid #94e2d5;
}
QPushButton#launchBtn:hover {
    background: #94e2d5;
}
QScrollArea {
    border: none;
}
QLabel {
    color: #a6adc8;
}
QStatusBar {
    background: #181825;
    color: #a6adc8;
}
"""

_BROWSE_BTN_STYLE = """
QPushButton {
    background: #585b70;
    padding: 4px 12px;
}
"""


# ── .env file handler ───────────────────────────────────────

class _EnvFile:
    """Read/write .env while preserving comments and blank lines."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lines: list[str] = []
        self._key_index: dict[str, int] = {}  # key → line index

    def load(self) -> dict[str, str]:
        """Parse .env and return key→value dict."""
        raw: dict[str, str] = {}
        self._lines = []
        self._key_index = {}

        if not self._path.exists():
            return raw

        text = self._path.read_text(encoding="utf-8-sig")
        for i, line in enumerate(text.splitlines(keepends=True)):
            self._lines.append(line)
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", stripped)
            if not m:
                # multi-line value or malformed — skip for now
                continue
            key = m.group(1)
            val = m.group(2).strip()
            # strip surrounding quotes
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            raw[key] = val
            self._key_index[key] = i
        return raw

    def save(self, updates: dict[str, str]) -> None:
        """Write key=value updates back, preserving existing structure."""
        for key, value in updates.items():
            new_line = f"{key}={value}\n"
            if key in self._key_index:
                idx = self._key_index[key]
                # keep original trailing newline style
                self._lines[idx] = new_line
            else:
                # append new key
                if self._lines and not self._lines[-1].endswith("\n"):
                    self._lines.append("\n")
                self._lines.append(new_line)
                self._key_index[key] = len(self._lines) - 1

        content = "".join(self._lines)
        self._path.write_text(content, encoding="utf-8")


# ── form helpers ────────────────────────────────────────────

def _make_line_edit(text: str = "", password: bool = False) -> QLineEdit:
    w = QLineEdit(text)
    if password:
        w.setEchoMode(QLineEdit.EchoMode.Password)
    return w


def _make_combo(items: list[str], current: str = "") -> QComboBox:
    w = QComboBox()
    w.addItems(items)
    if current in items:
        w.setCurrentText(current)
    return w


def _make_checkbox(checked: bool = False) -> QCheckBox:
    w = QCheckBox()
    w.setChecked(checked)
    return w


def _make_browse_row(initial_text: str = "", caption: str = "选择文件", *, directory: bool = False) -> tuple[QLineEdit, QWidget]:
    """Returns (line_edit, row_widget). Store row_widget in fields so hide/show works."""
    line = QLineEdit(initial_text)
    btn = QPushButton("浏览")
    btn.setStyleSheet(_BROWSE_BTN_STYLE)

    def _browse() -> None:
        start_dir = line.text().strip() or os.getcwd()
        if directory:
            chosen = QFileDialog.getExistingDirectory(caption=caption, dir=start_dir)
        else:
            chosen, _ = QFileDialog.getOpenFileName(caption=caption, dir=start_dir)
        if chosen:
            line.setText(os.path.normpath(chosen))

    btn.clicked.connect(_browse)
    container = QWidget()
    container._browse_line = line  # for _widget_value extraction
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(line, 1)
    layout.addWidget(btn)
    return line, container


def _add_form_row(form: QFormLayout, label: str, widget: QWidget) -> None:
    form.addRow(label, widget)


def _to_bool_str(val: str) -> bool:
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _from_bool(val: bool) -> str:
    return "true" if val else "false"


# ── tab builders ────────────────────────────────────────────

def _hide_form_row(form: QFormLayout, widget: QWidget, hide: bool) -> None:
    """Show or hide both the label and field for a form row."""
    label = form.labelForField(widget)
    widget.setVisible(not hide)
    if label:
        label.setVisible(not hide)


class _TabBuilder:
    def __init__(self, env: dict[str, str]) -> None:
        self._env = env

    def _v(self, key: str, default: str = "") -> str:
        return self._env.get(key, default)

    def build_stt(self) -> tuple[QWidget, dict[str, object]]:
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        fields: dict[str, object] = {}

        cb = _make_combo(["openai", "faster_whisper"], self._v("STT_PROVIDER", "faster_whisper"))
        _add_form_row(form, "STT 引擎", cb)
        fields["STT_PROVIDER"] = cb

        # -- OpenAI --
        le = _make_line_edit(self._v("OPENAI_STT_API_KEY", ""), password=True)
        _add_form_row(form, "OpenAI Key", le)
        fields["OPENAI_STT_API_KEY"] = le

        le = _make_line_edit(self._v("OPENAI_STT_BASE_URL", "https://api.openai.com"))
        _add_form_row(form, "OpenAI URL", le)
        fields["OPENAI_STT_BASE_URL"] = le

        le = _make_line_edit(self._v("OPENAI_STT_MODEL", "gpt-4o-mini-transcribe"))
        _add_form_row(form, "OpenAI Model", le)
        fields["OPENAI_STT_MODEL"] = le

        # -- faster-whisper --
        cb2 = _make_combo(
            ["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"],
            self._v("FASTER_WHISPER_MODEL_SIZE", "medium"),
        )
        _add_form_row(form, "Whisper 大小", cb2)
        fields["FASTER_WHISPER_MODEL_SIZE"] = cb2

        le, row = _make_browse_row(self._v("FASTER_WHISPER_MODEL_PATH", ""), "选择本地模型目录", directory=True)
        _add_form_row(form, "Whisper 路径", row)
        fields["FASTER_WHISPER_MODEL_PATH"] = row

        cb2 = _make_combo(["cpu", "cuda"], self._v("FASTER_WHISPER_DEVICE", "cpu"))
        _add_form_row(form, "Whisper 设备", cb2)
        fields["FASTER_WHISPER_DEVICE"] = cb2

        cb2 = _make_combo(["int8", "float16", "int8_float16"], self._v("FASTER_WHISPER_COMPUTE_TYPE", "int8"))
        _add_form_row(form, "Whisper 精度", cb2)
        fields["FASTER_WHISPER_COMPUTE_TYPE"] = cb2

        # -- dynamic show/hide --
        groups = {
            "openai": ["OPENAI_STT_API_KEY", "OPENAI_STT_BASE_URL", "OPENAI_STT_MODEL"],
            "faster_whisper": ["FASTER_WHISPER_MODEL_SIZE", "FASTER_WHISPER_MODEL_PATH",
                              "FASTER_WHISPER_DEVICE", "FASTER_WHISPER_COMPUTE_TYPE"],
        }
        self._setup_dynamic_visibility(form, fields, cb, groups)

        # When local model path is set, disable model_size (it's ignored)
        fw_path_container = fields["FASTER_WHISPER_MODEL_PATH"]
        fw_path_line = fw_path_container._browse_line  # QLineEdit inside container
        fw_size = fields["FASTER_WHISPER_MODEL_SIZE"]  # QComboBox
        def _on_path_changed(text: str) -> None:
            has_local = bool(text.strip())
            fw_size.setEnabled(not has_local)
            fw_size.setToolTip("本地模型路径已设置，此选项被忽略" if has_local else "从 HuggingFace 下载模型")
        fw_path_line.textChanged.connect(_on_path_changed)
        _on_path_changed(fw_path_line.text())

        return self._wrap_scroll(w), fields

    def build_tts(self) -> tuple[QWidget, dict[str, object]]:
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        fields: dict[str, object] = {}

        cb = _make_combo(["pyttsx3", "gpt_sovits"], self._v("TTS_PROVIDER", "pyttsx3"))
        _add_form_row(form, "TTS 引擎", cb)
        fields["TTS_PROVIDER"] = cb

        # -- GPT-SoVITS --
        le = _make_line_edit(self._v("GPT_SOVITS_URL", "http://127.0.0.1:9880"))
        _add_form_row(form, "API 地址", le)
        fields["GPT_SOVITS_URL"] = le

        le = _make_line_edit(self._v("GPT_SOVITS_TEXT_LANG", "zh"))
        _add_form_row(form, "文本语言", le)
        fields["GPT_SOVITS_TEXT_LANG"] = le

        le = _make_line_edit(self._v("GPT_SOVITS_PROMPT_LANG", "ja"))
        _add_form_row(form, "参考语言", le)
        fields["GPT_SOVITS_PROMPT_LANG"] = le

        le = _make_line_edit(self._v("GPT_SOVITS_PROMPT_TEXT", ""))
        _add_form_row(form, "参考文本", le)
        fields["GPT_SOVITS_PROMPT_TEXT"] = le

        le, row = _make_browse_row(self._v("GPT_SOVITS_REF_WAV", ""), "选择参考音频")
        _add_form_row(form, "睦 参考音频", row)
        fields["GPT_SOVITS_REF_WAV"] = row

        le = _make_line_edit(self._v("GPT_SOVITS_SPEED", "1.0"))
        _add_form_row(form, "语速", le)
        fields["GPT_SOVITS_SPEED"] = le

        le, row = _make_browse_row(self._v("MORTIS_REF_WAV", ""), "选择 Mortis 参考音频")
        _add_form_row(form, "Mortis 音频", row)
        fields["MORTIS_REF_WAV"] = row

        le = _make_line_edit(self._v("MORTIS_PROMPT_TEXT", ""))
        _add_form_row(form, "Mortis 文本", le)
        fields["MORTIS_PROMPT_TEXT"] = le

        le = _make_line_edit(self._v("MORTIS_PROMPT_LANG", "ja"))
        _add_form_row(form, "Mortis 语言", le)
        fields["MORTIS_PROMPT_LANG"] = le

        chk = _make_checkbox(_to_bool_str(self._v("EMOTION_VOICE_ENABLED", "true")))
        _add_form_row(form, "感情语音切换", chk)
        fields["EMOTION_VOICE_ENABLED"] = chk

        # -- dynamic show/hide: gpt_sovits fields only visible when selected --
        gs_keys = ["GPT_SOVITS_URL", "GPT_SOVITS_TEXT_LANG", "GPT_SOVITS_PROMPT_LANG",
                    "GPT_SOVITS_PROMPT_TEXT", "GPT_SOVITS_REF_WAV", "GPT_SOVITS_SPEED",
                    "MORTIS_REF_WAV", "MORTIS_PROMPT_TEXT", "MORTIS_PROMPT_LANG",
                    "EMOTION_VOICE_ENABLED"]
        groups = {"gpt_sovits": gs_keys}
        self._setup_dynamic_visibility(form, fields, cb, groups)

        return self._wrap_scroll(w), fields

    @staticmethod
    def _setup_dynamic_visibility(
        form: QFormLayout,
        fields: dict[str, object],
        provider_combo: QComboBox,
        groups: dict[str, list[str]],
    ) -> None:
        """Show/hide form rows based on provider selection."""

        def _apply(provider: str) -> None:
            for group_name, keys in groups.items():
                hide = (provider != group_name)
                for key in keys:
                    if key in fields:
                        _hide_form_row(form, fields[key], hide)

        # Set initial state
        _apply(provider_combo.currentText())
        # React to changes
        provider_combo.currentTextChanged.connect(_apply)

    def build_llm(self) -> tuple[QWidget, dict[str, object]]:
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        fields: dict[str, object] = {}

        le = _make_line_edit(self._v("OPENAI_API_KEY", ""), password=True)
        _add_form_row(form, "API Key", le)
        fields["OPENAI_API_KEY"] = le

        le = _make_line_edit(self._v("OPENAI_BASE_URL", "https://api.openai.com"))
        _add_form_row(form, "API Base URL", le)
        fields["OPENAI_BASE_URL"] = le

        le = _make_line_edit(self._v("OPENAI_MODEL", "gpt-4.1-mini"))
        _add_form_row(form, "模型名称", le)
        fields["OPENAI_MODEL"] = le

        return self._wrap_scroll(w), fields

    def build_audio(self) -> tuple[QWidget, dict[str, object]]:
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        fields: dict[str, object] = {}

        le = _make_line_edit(self._v("SAMPLE_RATE", "16000"))
        _add_form_row(form, "采样率 (Hz)", le)
        fields["SAMPLE_RATE"] = le

        le = _make_line_edit(self._v("RECORD_SECONDS", "6"))
        _add_form_row(form, "录音时长上限 (秒)", le)
        fields["RECORD_SECONDS"] = le

        cb = _make_checkbox(_to_bool_str(self._v("AUTO_VOICE_TRIGGER", "false")))
        _add_form_row(form, "自动语音触发", cb)
        fields["AUTO_VOICE_TRIGGER"] = cb

        le = _make_line_edit(self._v("VOICE_TRIGGER_THRESHOLD", "0.015"))
        _add_form_row(form, "语音触发阈值", le)
        fields["VOICE_TRIGGER_THRESHOLD"] = le

        le = _make_line_edit(self._v("VOICE_SILENCE_THRESHOLD", "0.008"))
        _add_form_row(form, "静音阈值", le)
        fields["VOICE_SILENCE_THRESHOLD"] = le

        le = _make_line_edit(self._v("VOICE_SILENCE_SECONDS", "1.0"))
        _add_form_row(form, "静音判定时长 (秒)", le)
        fields["VOICE_SILENCE_SECONDS"] = le

        le = _make_line_edit(self._v("VOICE_LISTEN_TIMEOUT_SECONDS", "30"))
        _add_form_row(form, "监听超时 (秒)", le)
        fields["VOICE_LISTEN_TIMEOUT_SECONDS"] = le

        le = _make_line_edit(self._v("AUDIO_INPUT_DEVICE_INDEX", ""))
        _add_form_row(form, "麦克风设备索引", le)
        fields["AUDIO_INPUT_DEVICE_INDEX"] = le

        cb = _make_checkbox(_to_bool_str(self._v("VOICE_LEVEL_DEBUG", "true")))
        _add_form_row(form, "音量调试输出", cb)
        fields["VOICE_LEVEL_DEBUG"] = cb

        return self._wrap_scroll(w), fields

    def build_ui(self) -> tuple[QWidget, dict[str, object]]:
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        fields: dict[str, object] = {}

        cb = _make_checkbox(_to_bool_str(self._v("ENABLE_DESKTOP_UI", "true")))
        _add_form_row(form, "启用桌面宠物", cb)
        fields["ENABLE_DESKTOP_UI"] = cb

        le, row = _make_browse_row(self._v("L2D_MODEL_PATH", ""), "选择 Live2D model.json")
        _add_form_row(form, "Live2D 模型", row)
        fields["L2D_MODEL_PATH"] = row

        le = _make_line_edit(self._v("L2D_WINDOW_WIDTH", "420"))
        _add_form_row(form, "窗口宽度", le)
        fields["L2D_WINDOW_WIDTH"] = le

        le = _make_line_edit(self._v("L2D_WINDOW_HEIGHT", "680"))
        _add_form_row(form, "窗口高度", le)
        fields["L2D_WINDOW_HEIGHT"] = le

        le = _make_line_edit(self._v("L2D_WINDOW_X", "-1"))
        _add_form_row(form, "窗口 X 坐标", le)
        fields["L2D_WINDOW_X"] = le

        le = _make_line_edit(self._v("L2D_WINDOW_Y", "-1"))
        _add_form_row(form, "窗口 Y 坐标", le)
        fields["L2D_WINDOW_Y"] = le

        return self._wrap_scroll(w), fields

    def build_system(self) -> tuple[QWidget, dict[str, object]]:
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        fields: dict[str, object] = {}

        # multi-line system prompt
        prompt_font = QFont("Microsoft YaHei", 10)
        te = QPlainTextEdit()
        te.setFont(prompt_font)
        te.setPlainText(self._v("SYSTEM_PROMPT", "你是一个简洁、可靠的中文语音助手。"))
        te.setMinimumHeight(120)
        te.setMaximumHeight(200)
        _add_form_row(form, "System Prompt", te)
        fields["SYSTEM_PROMPT"] = te

        le, row = _make_browse_row(self._v("ROLE_CARD_PATH", ""), "选择角色卡 JSON")
        _add_form_row(form, "角色卡", row)
        fields["ROLE_CARD_PATH"] = row

        le, row = _make_browse_row(self._v("WORLD_BOOK_PATH", ""), "选择世界书 JSON")
        _add_form_row(form, "世界书", row)
        fields["WORLD_BOOK_PATH"] = row

        le = _make_line_edit(self._v("MEMORY_TURNS", "20"))
        _add_form_row(form, "记忆轮数", le)
        fields["MEMORY_TURNS"] = le

        # screen vision
        cb_sc = _make_checkbox(_to_bool_str(self._v("ENABLE_SCREEN_CONTEXT", "false")))
        _add_form_row(form, "启用屏幕理解", cb_sc)
        fields["ENABLE_SCREEN_CONTEXT"] = cb_sc

        le = _make_line_edit(self._v("SCREEN_VISION_API_KEY", ""), password=True)
        _add_form_row(form, "视觉模型 Key", le)
        fields["SCREEN_VISION_API_KEY"] = le

        le = _make_line_edit(self._v("SCREEN_VISION_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"))
        _add_form_row(form, "视觉 API URL", le)
        fields["SCREEN_VISION_BASE_URL"] = le

        le = _make_line_edit(self._v("SCREEN_VISION_MODEL", "qwen-vl-flash"))
        _add_form_row(form, "视觉模型名", le)
        fields["SCREEN_VISION_MODEL"] = le

        cb = _make_checkbox(_to_bool_str(self._v("AUTO_TOPIC_ENABLED", "false")))
        _add_form_row(form, "自动开启话题", cb)
        fields["AUTO_TOPIC_ENABLED"] = cb

        le = _make_line_edit(self._v("AUTO_TOPIC_INTERVAL_SECONDS", "300"))
        _add_form_row(form, "话题间隔 (秒)", le)
        fields["AUTO_TOPIC_INTERVAL_SECONDS"] = le

        return self._wrap_scroll(w), fields

    def build_bot(self) -> tuple[QWidget, dict[str, object]]:
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        fields: dict[str, object] = {}

        # ── Persona selector ──
        persona_label = QLabel("(未检测到)")
        persona_label.setStyleSheet("color: #a6e3a1; font-weight: bold;")
        _add_form_row(form, "当前激活人设", persona_label)
        fields["_bot_active_persona"] = persona_label

        # Load personas from manifest
        persona_ids, persona_names, active_id = self._scan_personas()

        persona_combo = QComboBox()
        persona_combo.addItems(persona_names)
        if active_id in persona_ids:
            idx = persona_ids.index(active_id)
            persona_combo.setCurrentIndex(idx)
        _add_form_row(form, "切换人设", persona_combo)
        fields["_bot_persona_combo"] = persona_combo

        # Persona ID map for lookup
        self._persona_ids = persona_ids
        self._persona_active_id = active_id

        # Switch button
        switch_btn = QPushButton("设为激活人设")
        switch_btn.setStyleSheet(
            "QPushButton { background: #a6e3a1; color: #1e1e2e;"
            " font-weight: bold; border-radius: 4px; padding: 6px 16px; }"
            "QPushButton:hover { background: #94e2d5; }"
        )
        switch_btn.clicked.connect(
            lambda: self._on_set_active_persona(persona_combo, persona_label)
        )
        _add_form_row(form, "", switch_btn)
        fields["_bot_switch_btn"] = switch_btn

        # Persona preview
        preview = QPlainTextEdit()
        preview.setReadOnly(True)
        preview.setMinimumHeight(80)
        preview.setMaximumHeight(150)
        preview.setPlaceholderText("选择人设后在此预览角色卡内容...")
        preview.setStyleSheet(
            "QPlainTextEdit { background: #313244; color: #a6adc8;"
            " border: 1px solid #45475a; border-radius: 4px;"
            " font-size: 11px; padding: 6px; }"
        )
        _add_form_row(form, "人设预览", preview)
        fields["_bot_persona_preview"] = preview

        # Update preview on selection
        persona_combo.currentIndexChanged.connect(
            lambda idx: self._on_persona_selected(idx, preview, persona_label)
        )

        # ── separator ──
        sep = QLabel("── WebSocket 连接 ──")
        sep.setStyleSheet("color: #89b4fa; font-weight: bold; margin-top: 8px;")
        _add_form_row(form, "", sep)

        le = _make_line_edit(self._v("QQ_BOT_WS_URL", "ws://127.0.0.1:3001"))
        _add_form_row(form, "WS URL", le)
        fields["QQ_BOT_WS_URL"] = le

        le = _make_line_edit(self._v("QQ_BOT_HTTP_URL", "http://127.0.0.1:3000"))
        _add_form_row(form, "HTTP URL", le)
        fields["QQ_BOT_HTTP_URL"] = le

        le = _make_line_edit(self._v("QQ_BOT_ACCESS_TOKEN", ""), password=True)
        _add_form_row(form, "Access Token", le)
        fields["QQ_BOT_ACCESS_TOKEN"] = le

        # ── separator ──
        sep = QLabel("── 触发设置 ──")
        sep.setStyleSheet("color: #89b4fa; font-weight: bold; margin-top: 8px;")
        _add_form_row(form, "", sep)

        cb = _make_checkbox(_to_bool_str(self._v("QQ_BOT_TRIGGER_MENTION", "true")))
        _add_form_row(form, "@提及触发", cb)
        fields["QQ_BOT_TRIGGER_MENTION"] = cb

        cb = _make_checkbox(_to_bool_str(self._v("QQ_BOT_TRIGGER_KEYWORD", "true")))
        _add_form_row(form, "关键词触发", cb)
        fields["QQ_BOT_TRIGGER_KEYWORD"] = cb

        cb = _make_checkbox(_to_bool_str(self._v("QQ_BOT_TRIGGER_REPLY", "true")))
        _add_form_row(form, "回复链触发", cb)
        fields["QQ_BOT_TRIGGER_REPLY"] = cb

        # ── separator ──
        sep = QLabel("── 群图片识别 ──")
        sep.setStyleSheet("color: #89b4fa; font-weight: bold; margin-top: 8px;")
        _add_form_row(form, "", sep)

        cb = _make_checkbox(_to_bool_str(self._v("QQ_BOT_IMAGE_ENABLED", "true")))
        _add_form_row(form, "识别群图片", cb)
        fields["QQ_BOT_IMAGE_ENABLED"] = cb

        le = _make_line_edit(self._v("QQ_BOT_IMAGE_MAX_COUNT", "2"))
        le.setToolTip("每条消息最多传给模型的图片数量（1-4）")
        _add_form_row(form, "最多图片数", le)
        fields["QQ_BOT_IMAGE_MAX_COUNT"] = le

        # ── separator ──
        sep = QLabel("── 速率与回复 ──")
        sep.setStyleSheet("color: #89b4fa; font-weight: bold; margin-top: 8px;")
        _add_form_row(form, "", sep)

        le = _make_line_edit(self._v("QQ_BOT_GROUP_COOLDOWN", "2.0"))
        _add_form_row(form, "群冷却 (秒)", le)
        fields["QQ_BOT_GROUP_COOLDOWN"] = le

        le = _make_line_edit(self._v("QQ_BOT_GLOBAL_RPM", "30"))
        _add_form_row(form, "全局 RPM", le)
        fields["QQ_BOT_GLOBAL_RPM"] = le

        le = _make_line_edit(self._v("QQ_BOT_MAX_REPLY_LENGTH", "2000"))
        _add_form_row(form, "最大回复长度", le)
        fields["QQ_BOT_MAX_REPLY_LENGTH"] = le

        # ── separator ──
        sep = QLabel("── 自动回话（无需 @）──")
        sep.setStyleSheet("color: #89b4fa; font-weight: bold; margin-top: 8px;")
        _add_form_row(form, "", sep)

        cb = _make_checkbox(_to_bool_str(self._v("QQ_BOT_AUTO_REPLY_ENABLED", "false")))
        cb.setToolTip("没人 @ 或叫名字时，Bot 也会根据群聊上下文自然接话")
        _add_form_row(form, "启用自动回话", cb)
        fields["QQ_BOT_AUTO_REPLY_ENABLED"] = cb

        mode_combo = QComboBox()
        mode_combo.addItem("概率接话（偶尔参与）", "chance")
        mode_combo.addItem("连续聊天（像真人一样一直聊）", "continuous")
        current_mode = self._v("QQ_BOT_AUTO_REPLY_MODE", "chance")
        mode_index = mode_combo.findData(current_mode)
        mode_combo.setCurrentIndex(mode_index if mode_index >= 0 else 0)
        mode_combo.setToolTip(
            "连续聊天：每条未触发消息只要过了群冷却就交给 LLM 判断是否接话；"
            "概率接话：再额外按概率筛选"
        )
        _add_form_row(form, "接话模式", mode_combo)
        fields["QQ_BOT_AUTO_REPLY_MODE"] = mode_combo

        le = _make_line_edit(self._v("QQ_BOT_AUTO_REPLY_PROBABILITY", "0.5"))
        le.setToolTip("每条未触发消息被拿来判断是否接话的概率（0-1）")
        _add_form_row(form, "接话概率", le)
        fields["QQ_BOT_AUTO_REPLY_PROBABILITY"] = le

        le = _make_line_edit(self._v("QQ_BOT_AUTO_REPLY_COOLDOWN", "25"))
        le.setToolTip("同一群两次自动接话之间的最小间隔（秒）")
        _add_form_row(form, "群内冷却 (秒)", le)
        fields["QQ_BOT_AUTO_REPLY_COOLDOWN"] = le

        # ── separator ──
        sep = QLabel("── 自动插话 ──")
        sep.setStyleSheet("color: #89b4fa; font-weight: bold; margin-top: 8px;")
        _add_form_row(form, "", sep)

        cb = _make_checkbox(_to_bool_str(self._v("QQ_BOT_AUTO_CHIME_ENABLED", "false")))
        _add_form_row(form, "启用自动插话", cb)
        fields["QQ_BOT_AUTO_CHIME_ENABLED"] = cb

        le = _make_line_edit(self._v("QQ_BOT_AUTO_CHIME_THRESHOLD", "8"))
        _add_form_row(form, "插话缓冲阈值", le)
        fields["QQ_BOT_AUTO_CHIME_THRESHOLD"] = le

        le = _make_line_edit(self._v("QQ_BOT_AUTO_CHIME_PROBABILITY", "0.1"))
        _add_form_row(form, "插话概率", le)
        fields["QQ_BOT_AUTO_CHIME_PROBABILITY"] = le

        # ── separator ──
        sep = QLabel("── 群聊上下文与记忆 ──")
        sep.setStyleSheet("color: #89b4fa; font-weight: bold; margin-top: 8px;")
        _add_form_row(form, "", sep)

        le = _make_line_edit(self._v("QQ_BOT_GROUP_LOG_SIZE", "40"))
        le.setToolTip("每个群在内存中保留的最近消息条数（包含没有触发 Bot 的消息）")
        _add_form_row(form, "每群消息日志", le)
        fields["QQ_BOT_GROUP_LOG_SIZE"] = le

        le = _make_line_edit(self._v("QQ_BOT_CONTEXT_MESSAGES", "15"))
        le.setToolTip("Bot 回复/插话时，额外带给 LLM 的最近群聊条数")
        _add_form_row(form, "上下文条数", le)
        fields["QQ_BOT_CONTEXT_MESSAGES"] = le

        le = _make_line_edit(self._v("QQ_BOT_MEMORY_SUMMARY_INTERVAL_SECONDS", "600"))
        le.setToolTip("每隔多少秒把群聊日志压缩成一条长期记忆")
        _add_form_row(form, "记忆摘要间隔 (秒)", le)
        fields["QQ_BOT_MEMORY_SUMMARY_INTERVAL_SECONDS"] = le

        le = _make_line_edit(self._v("QQ_BOT_MEMORY_SUMMARY_MIN_MESSAGES", "20"))
        le.setToolTip("群里至少积累多少条新消息才生成一次摘要")
        _add_form_row(form, "摘要最少消息数", le)
        fields["QQ_BOT_MEMORY_SUMMARY_MIN_MESSAGES"] = le

        # Initialize preview with current selection
        self._on_persona_selected(persona_combo.currentIndex(), preview, persona_label)

        return self._wrap_scroll(w), fields

    # ── persona helpers ──────────────────────────────────

    @staticmethod
    def _scan_personas() -> tuple[list[str], list[str], str]:
        """Read personas/manifest.json. Returns (ids, names, active_id)."""
        manifest_path = Path(__file__).resolve().parent.parent / "src" / "bot" / "personas" / "manifest.json"
        ids: list[str] = []
        names: list[str] = []
        active = ""
        try:
            if manifest_path.is_file():
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
                active = data.get("active", "")
                for entry in data.get("personas", []):
                    if isinstance(entry, dict):
                        ids.append(entry.get("id", ""))
                        names.append(entry.get("name", entry.get("id", "")))
        except (json.JSONDecodeError, OSError):
            pass
        return ids, names, active

    def _on_set_active_persona(self, combo: QComboBox, label: QLabel) -> None:
        """Write active persona to manifest + command file for hot-switch."""
        idx = combo.currentIndex()
        if idx < 0 or idx >= len(self._persona_ids):
            return
        chosen_id = self._persona_ids[idx]
        chosen_name = combo.currentText()

        manifest_path = Path(__file__).resolve().parent.parent / "src" / "bot" / "personas" / "manifest.json"
        try:
            if manifest_path.is_file():
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
            else:
                data = {}
            data["active"] = chosen_id
            manifest_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self._persona_active_id = chosen_id
            label.setText(f"✓ {chosen_name}")
            label.setStyleSheet("color: #a6e3a1; font-weight: bold;")

            # Also write command file for hot-switch if bot is running
            cmd_file = Path(__file__).resolve().parent.parent / "runtime" / "bot_commands.jsonl"
            cmd_file.parent.mkdir(parents=True, exist_ok=True)
            cmd = {
                "command": "switch_persona",
                "persona_id": chosen_id,
                "timestamp": int(_time_module.time() * 1000),
            }
            with cmd_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(cmd, ensure_ascii=False) + "\n")
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.warning(None, "保存失败", f"无法写入 manifest: {exc}")

    def _on_persona_selected(
        self, idx: int, preview: QPlainTextEdit, status_label: QLabel
    ) -> None:
        """Update preview when user selects a persona in the combo."""
        if idx < 0 or idx >= len(self._persona_ids):
            preview.setPlainText("")
            return
        pid = self._persona_ids[idx]
        # Load persona definition
        persona_path = (
            Path(__file__).resolve().parent.parent
            / "src" / "bot" / "personas"
            / f"{pid}.json"
        )
        try:
            if persona_path.is_file():
                data = json.loads(persona_path.read_text(encoding="utf-8"))
                lines = []
                lines.append(f"名称: {data.get('name', pid)}")
                desc = data.get("description", "")
                if desc:
                    lines.append(f"描述: {desc}")
                lines.append(f"触发词: {', '.join(data.get('trigger_keywords', []))}")
                notice = data.get("switch_notice", "")
                if notice:
                    lines.append(f"切换语: {notice}")
                lines.append(f"Mortis语音: {'允许' if data.get('supports_mortis_voice', True) else '锁定'}")
                fv = data.get("force_voice")
                if fv:
                    lines.append(f"语音锁定: {fv}")
                # Show role card preview
                rc_path = data.get("role_card_path", "")
                if rc_path:
                    lines.append(f"\n角色卡: {rc_path}")
                    # Load the actual role card for a snippet
                    rc_full = Path(__file__).resolve().parent.parent / rc_path
                    if rc_full.is_file():
                        rc_data = json.loads(rc_full.read_text(encoding="utf-8"))
                        if isinstance(rc_data, dict) and isinstance(rc_data.get("sections"), list):
                            first = rc_data["sections"][0]
                            if isinstance(first, dict):
                                snippet = first.get("content", "")[:200]
                                lines.append(f"  预览: {snippet}...")
                preview.setPlainText("\n".join(lines))
            else:
                preview.setPlainText("(人设定文件不存在)")
        except (json.JSONDecodeError, OSError) as exc:
            preview.setPlainText(f"(加载失败: {exc})")

        # Update status label
        if pid == self._persona_active_id:
            status_label.setText(f"✓ {self._persona_ids[idx]}")
            status_label.setStyleSheet("color: #a6e3a1; font-weight: bold;")
        else:
            status_label.setText(f"(未激活)")
            status_label.setStyleSheet("color: #a6adc8;")

    @staticmethod
    def _wrap_scroll(w: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(w)
        return scroll


# ── main launcher window ────────────────────────────────────

class Launcher(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Project Leaf — 启动配置")
        self.resize(720, 560)

        self._env_path = Path(__file__).resolve().parent.parent / ".env"
        self._env_file = _EnvFile(self._env_path)
        self._env_data = self._env_file.load()

        # Auto-detect local faster-whisper model directory
        if not self._env_data.get("FASTER_WHISPER_MODEL_PATH", "").strip():
            local_model = Path(__file__).resolve().parent.parent / "model"
            if (local_model / "model.bin").exists() and (local_model / "config.json").exists():
                self._env_data["FASTER_WHISPER_MODEL_PATH"] = str(local_model.resolve())

        self._all_fields: dict[str, dict[str, object]] = {} # tab_name → {env_key: widget}

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(12, 12, 12, 8)
        root_layout.setSpacing(12)

        # header
        header = QLabel("Project Leaf 启动配置")
        header.setStyleSheet("font-size: 18px; font-weight: bold; color: #cdd6f4;")
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root_layout.addWidget(header)

        # tabs
        self._tabs = QTabWidget()
        root_layout.addWidget(self._tabs, 1)

        builder = _TabBuilder(self._env_data)
        tabs_def = [
            ("语音识别 STT", builder.build_stt),
            ("语音合成 TTS", builder.build_tts),
            ("大模型 LLM", builder.build_llm),
            ("音频输入", builder.build_audio),
            ("桌面宠物", builder.build_ui),
            ("系统", builder.build_system),
            ("Bot 管理", builder.build_bot),
        ]
        for name, build_fn in tabs_def:
            scroll, fields = build_fn()
            self._tabs.addTab(scroll, name)
            self._all_fields[name] = fields

        # ── memory panel ──
        from src.memory_manager import MemoryStore as _MS
        from src.memory_ui import MemoryPanel as _MP

        _runtime_dir = Path(__file__).resolve().parent.parent / "runtime"
        _mem_store = _MS(_runtime_dir / "memory.json")
        _mem_store.load()
        _mem_panel = _MP(_mem_store)
        self._tabs.addTab(_mem_panel, "对话记忆")

        # ── bot memory panel (per-group summaries) ──
        _bot_mem_store = _MS(_runtime_dir / "bot_memory.json")
        _bot_mem_store.load()
        _bot_mem_panel = _MP(_bot_mem_store)
        self._tabs.addTab(_bot_mem_panel, "Bot 对话记忆")

        # bottom bar
        bottom = QHBoxLayout()
        bottom.setSpacing(12)

        self._status_label = QLabel("")
        self._status_label.setStyleSheet("color: #a6adc8;")
        bottom.addWidget(self._status_label, 1)

        save_btn = QPushButton("保存配置")
        save_btn.clicked.connect(self._on_save)
        bottom.addWidget(save_btn)

        bot_btn = QPushButton("保存并启动 QQ Bot")
        bot_btn.clicked.connect(self._on_save_and_launch_bot)
        bottom.addWidget(bot_btn)

        self._launch_btn = QPushButton("保存并启动")
        self._launch_btn.setObjectName("launchBtn")
        self._launch_btn.clicked.connect(self._on_save_and_launch)
        bottom.addWidget(self._launch_btn)

        root_layout.addLayout(bottom)

        # status bar
        self.statusBar().showMessage(f"配置文件: {self._env_path}")

    # ── collect form values ─────────────────────────────────

    def _collect(self) -> dict[str, str]:
        updates: dict[str, str] = {}
        for _name, fields in self._all_fields.items():
            for key, widget in fields.items():
                # Skip explicitly hidden fields (inactive providers), but not
                # fields on tabs that simply aren't the current page.
                if widget.isHidden():
                    continue
                # Skip internal fields (persona UI, etc.)
                if key.startswith("_"):
                    continue
                val = self._widget_value(widget)
                updates[key] = val
        return updates

    @staticmethod
    def _widget_value(widget: QWidget) -> str:
        if isinstance(widget, QLineEdit):
            return widget.text().strip()
        # Browse row container — extract text from the QLineEdit inside
        if hasattr(widget, "_browse_line"):
            return widget._browse_line.text().strip()
        if isinstance(widget, QComboBox):
            data = widget.currentData()
            return str(data) if data is not None else widget.currentText().strip()
        if isinstance(widget, QCheckBox):
            return _from_bool(widget.isChecked())
        if isinstance(widget, QPlainTextEdit):
            return widget.toPlainText().strip()
        return ""

    # ── actions ─────────────────────────────────────────────

    def _on_save(self) -> None:
        updates = self._collect()
        try:
            self._env_file.save(updates)
            self.statusBar().showMessage("配置已保存。")
        except OSError as exc:
            QMessageBox.critical(self, "保存失败", str(exc))

    def _on_save_and_launch(self) -> None:
        # save first
        updates = self._collect()
        try:
            self._env_file.save(updates)
        except OSError as exc:
            QMessageBox.critical(self, "保存失败", str(exc))
            return

        # check if already running
        runtime_dir = Path(__file__).resolve().parent.parent / "runtime"
        lock_file = runtime_dir / "desktop_ui_commands.jsonl"
        if lock_file.exists() and lock_file.stat().st_size > 0:
            reply = QMessageBox.question(
                self,
                "确认",
                "runtime 目录中有残留的会话数据，可能上次未正常退出。\n是否继续启动？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self.statusBar().showMessage("正在启动语音助手...")
        self._launch_btn.setEnabled(False)

        try:
            subprocess.Popen(
                [sys.executable, "-m", "src.app"],
                cwd=str(Path(__file__).resolve().parent.parent),
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        except OSError as exc:
            QMessageBox.critical(self, "启动失败", f"无法启动语音助手:\n{exc}")
            self._launch_btn.setEnabled(True)
            return

        # brief delay so user sees status, then close launcher
        self.statusBar().showMessage("语音助手已启动，配置界面即将关闭。")
        QApplication.processEvents()
        self.close()

    def _on_save_and_launch_bot(self) -> None:
        updates = self._collect()
        try:
            self._env_file.save(updates)
        except OSError as exc:
            QMessageBox.critical(self, "保存失败", str(exc))
            return

        project_root = Path(__file__).resolve().parent.parent
        try:
            subprocess.Popen(
                [sys.executable, "run_bot.py"],
                cwd=str(project_root),
                creationflags=(
                    subprocess.CREATE_NEW_CONSOLE
                    if sys.platform == "win32"
                    else 0
                ),
            )
        except OSError as exc:
            QMessageBox.critical(self, "启动失败", f"无法启动 QQ Bot:\n{exc}")
            return

        self.statusBar().showMessage("QQ Bot 已启动（新控制台窗口）。")


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyleSheet(_DARK_STYLE)

    # Larger default font for CJK readability
    font = QFont("Microsoft YaHei", 10)
    app.setFont(font)

    launcher = Launcher()
    launcher.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
