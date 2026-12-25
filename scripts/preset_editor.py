"""梦鲸思客预设管理器 — 可视化开关内置 prompt 条目。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

PRESET_PATH = Path(__file__).resolve().parent.parent / "梦鲸思客V3-0605.json"

DARK_STYLE = """
QMainWindow, QWidget {
    background-color: #1e1e2e; color: #cdd6f4; font-size: 13px;
}
QListWidget {
    background: #313244; border: 1px solid #45475a; border-radius: 4px;
}
QListWidget::item {
    padding: 8px 12px; border-bottom: 1px solid #45475a; min-height: 42px;
}
QListWidget::item:selected {
    background: #45475a;
}
QPlainTextEdit {
    background: #313244; color: #cdd6f4; border: 1px solid #45475a;
    border-radius: 4px; font-size: 12px; padding: 6px;
}
QPushButton {
    background: #45475a; color: #cdd6f4; border: 1px solid #585b70;
    border-radius: 4px; padding: 5px 14px;
}
QPushButton:hover { background: #585b70; }
QCheckBox { color: #cdd6f4; spacing: 6px; }
QCheckBox::indicator {
    width: 18px; height: 18px; border: 1px solid #45475a;
    border-radius: 3px; background: #313244;
}
QCheckBox::indicator:checked { background: #a6e3a1; border-color: #a6e3a1; }
QLabel { color: #a6adc8; }
"""


class PresetEditor(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("梦鲸思客 — 预设管理器")
        self.resize(900, 600)

        self._data: dict = {}
        self._prompts: list[dict] = []
        self._load()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 8)
        root.setSpacing(10)

        # Header
        header = QLabel("梦鲸思客 预设条目管理")
        header.setStyleSheet("font-size: 16px; font-weight: bold; color: #cdd6f4;")
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(header)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        btn_all = QPushButton("全部")
        btn_all.clicked.connect(lambda: self._filter(""))
        toolbar.addWidget(btn_all)

        btn_styles = QPushButton("文风")
        btn_styles.clicked.connect(lambda: self._filter("styles"))
        toolbar.addWidget(btn_styles)

        toolbar.addStretch()

        self._status_label = QLabel("")
        toolbar.addWidget(self._status_label)

        root.addLayout(toolbar)

        # Main area: list + preview
        main = QHBoxLayout()
        main.setSpacing(10)

        # Left: list
        self._list = QListWidget()
        self._list.setMinimumWidth(400)
        self._list.currentItemChanged.connect(self._on_select)
        main.addWidget(self._list, 3)

        # Right: preview
        right = QVBoxLayout()
        right.setSpacing(8)

        info = QLabel("选中条目查看内容")
        info.setStyleSheet("color: #89b4fa;")
        right.addWidget(info)
        self._info_label = info

        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        self._preview.setMinimumWidth(300)
        right.addWidget(self._preview, 1)

        # Toggle button
        self._toggle_btn = QPushButton("开 / 关")
        self._toggle_btn.clicked.connect(self._toggle_current)
        self._toggle_btn.setEnabled(False)
        right.addWidget(self._toggle_btn)

        main.addLayout(right, 2)
        root.addLayout(main, 1)

        # Bottom bar
        bottom = QHBoxLayout()
        bottom.setSpacing(10)

        save_btn = QPushButton("保存")
        save_btn.clicked.connect(self._save)
        bottom.addWidget(save_btn)

        reload_btn = QPushButton("重新加载")
        reload_btn.clicked.connect(self._reload)
        bottom.addWidget(reload_btn)

        bottom.addStretch()

        count_label = QLabel("")
        bottom.addWidget(count_label)
        self._count_label = count_label

        root.addLayout(bottom)

        self._filter("")  # populate list

    # ── data ──

    def _load(self) -> None:
        with PRESET_PATH.open("r", encoding="utf-8") as f:
            self._data = json.load(f)
        self._prompts = self._data.get("prompts", [])

    def _save(self) -> None:
        self._data["prompts"] = self._prompts
        with PRESET_PATH.open("w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)
        self._status_label.setText("已保存")
        self._status_label.setStyleSheet("color: #a6e3a1;")
        self._update_counts()

    def _reload(self) -> None:
        self._load()
        self._filter(self._current_filter)
        self._status_label.setText("已重新加载")
        self._status_label.setStyleSheet("color: #89b4fa;")

    # ── filter ──

    _current_filter: str = ""

    def _filter(self, category: str) -> None:
        self._current_filter = category
        self._list.clear()
        self._preview.clear()
        self._toggle_btn.setEnabled(False)

        style_kw = ["文风", "轻小说", "萌", "写作", "叙述", "描写", "格式"]
        section = ""

        for i, p in enumerate(self._prompts):
            name = p.get("name", "")
            enabled = p.get("enabled", False)

            if name.startswith("====") or name.startswith("----"):
                section = name.strip("= -")
                if category != "styles":
                    self._add_header(section)
                continue

            if category == "styles":
                if not any(kw in name for kw in style_kw):
                    continue

            self._add_item(i, name, enabled)

        self._update_counts()

    def _add_header(self, text: str) -> None:
        item = QListWidgetItem(f"  -- {text} --")
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        item.setData(Qt.ItemDataRole.UserRole, -1)  # mark as header
        font = item.font()
        font.setBold(True)
        item.setFont(font)
        item.setForeground(Qt.GlobalColor.gray)
        self._list.addItem(item)

    def _add_item(self, idx: int, name: str, enabled: bool) -> None:
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, idx)

        widget = QWidget()
        widget.setMinimumHeight(36)
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(10)

        cb = QCheckBox()
        cb.setChecked(enabled)
        cb.toggled.connect(lambda checked, i=idx: self._on_toggle(i, checked))
        layout.addWidget(cb)

        label = QLabel(f"[{idx:02d}]  {name}")
        label.setMinimumHeight(28)
        label.setStyleSheet("font-size: 13px;")
        layout.addWidget(label, 1)

        item.setSizeHint(widget.sizeHint())
        self._list.addItem(item)
        self._list.setItemWidget(item, widget)

    # ── actions ──

    def _on_select(self, current: QListWidgetItem, _prev: QListWidgetItem) -> None:
        if current is None:
            return
        idx = current.data(Qt.ItemDataRole.UserRole)
        if idx is None or idx < 0:
            self._preview.clear()
            self._toggle_btn.setEnabled(False)
            return
        self._toggle_btn.setEnabled(True)
        p = self._prompts[idx]
        self._preview.setPlainText(p.get("content", ""))
        status = "ON" if p.get("enabled") else "OFF"
        self._info_label.setText(f"[{idx:02d}] {status}  {p.get('name', '')}")

    def _on_toggle(self, idx: int, checked: bool) -> None:
        self._prompts[idx]["enabled"] = checked
        self._update_counts()

    def _toggle_current(self) -> None:
        current = self._list.currentItem()
        if current is None:
            return
        idx = current.data(Qt.ItemDataRole.UserRole)
        if idx is None or idx < 0:
            return
        p = self._prompts[idx]
        p["enabled"] = not p.get("enabled", False)
        # Update checkbox in list
        widget = self._list.itemWidget(current)
        if widget:
            cb = widget.findChild(QCheckBox)
            if cb:
                cb.setChecked(p["enabled"])
        self._update_counts()

    def _update_counts(self) -> None:
        total = len([p for p in self._prompts if isinstance(p, dict) and p.get("name")])
        on = len([p for p in self._prompts if isinstance(p, dict) and p.get("enabled")])
        self._count_label.setText(f"已开启 {on} / {total}")


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyleSheet(DARK_STYLE)
    editor = PresetEditor()
    editor.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
