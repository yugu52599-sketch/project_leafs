"""Visual manager for conversation memory summaries."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src import ui_theme
from src.memory_manager import MemoryStore

_C = ui_theme.COLORS


class _MemoryDetailDialog(QDialog):
    """Popup dialog to view and edit the full content of a memory entry."""

    def __init__(self, entry, store: MemoryStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entry = entry
        self._store = store

        self.setWindowTitle(f"记忆详情 — {entry.date}")
        self.resize(600, 400)
        self.setStyleSheet(
            f"QDialog {{ background: {_C['paper']}; color: {_C['ink']}; }}"
            f"QLabel {{ color: {_C['muted']}; }}"
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # Header info
        header = QHBoxLayout()
        id_label = QLabel(f"ID: {entry.id}")
        id_label.setStyleSheet(f"color: {_C['accent']}; font-size: 11px;")
        header.addWidget(id_label)
        header.addStretch()
        date_label = QLabel(entry.date)
        date_label.setStyleSheet(f"color: {_C['accent']}; font-size: 11px;")
        header.addWidget(date_label)
        layout.addLayout(header)

        # Full content editor
        self._editor = QPlainTextEdit()
        self._editor.setPlainText(entry.summary)
        self._editor.setStyleSheet(
            f"QPlainTextEdit {{ background: {_C['paper_raised']}; color: {_C['ink']};"
            f" border: 1px solid {_C['line']}; border-radius: 4px;"
            " font-size: 13px; line-height: 1.6; padding: 8px; }"
            f"QPlainTextEdit:focus {{ border-color: {_C['accent']}; }}"
        )
        layout.addWidget(self._editor, 1)

        # Buttons
        btn_box = QDialogButtonBox()
        save_btn = QPushButton("保存并关闭")
        save_btn.clicked.connect(self._on_save)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_box.addButton(save_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        btn_box.addButton(cancel_btn, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(btn_box)

    def _on_save(self) -> None:
        new_text = self._editor.toPlainText().strip()
        if not new_text:
            return
        self._store.update_summary(self._entry.id, new_text)
        self.accept()


class MemoryPanel(QWidget):
    """Scrollable panel showing all memory entries with edit/delete/toggle."""

    def __init__(self, store: MemoryStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # Toolbar
        toolbar = QHBoxLayout()
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self._refresh)
        toolbar.addWidget(refresh_btn)
        toolbar.addStretch()
        count_label = QLabel("")
        toolbar.addWidget(count_label)
        self._count_label = count_label
        layout.addLayout(toolbar)

        # Entry list
        self._list = QListWidget()
        self._list.setAlternatingRowColors(True)
        self._list.setStyleSheet(
            f"QListWidget::item {{ padding: 8px 4px; border-bottom: 1px solid {_C['line']}; min-height: 48px; }}"
            f"QListWidget::item:alternate {{ background: {_C['hover']}; }}"
        )
        self._list.setSpacing(2)
        self._list.currentItemChanged.connect(self._on_selection_changed)
        self._list.itemDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self._list, 1)  # stretch factor 1 — list gets the space

        # Edit area — taller for comfortable reading/editing
        self._edit = QTextEdit()
        self._edit.setMinimumHeight(120)
        self._edit.setMaximumHeight(280)
        self._edit.setPlaceholderText("← 点击左侧条目查看完整内容，可在此直接编辑...")
        self._edit.setStyleSheet(
            f"QTextEdit {{ background: {_C['paper_raised']}; color: {_C['ink']}; border: 1px solid {_C['line']};"
            f" border-radius: 4px; font-size: 13px; padding: 6px; }}"
            f"QTextEdit:focus {{ border-color: {_C['accent']}; }}"
        )
        layout.addWidget(self._edit)

        # Action buttons
        btn_row = QHBoxLayout()
        save_btn = QPushButton("保存修改")
        save_btn.clicked.connect(self._on_save_edit)
        btn_row.addWidget(save_btn)
        detail_btn = QPushButton("查看详情")
        detail_btn.clicked.connect(self._on_view_detail)
        btn_row.addWidget(detail_btn)
        btn_row.addStretch()
        delete_btn = QPushButton("删除选中")
        delete_btn.setStyleSheet(f"QPushButton {{ color: {_C['warn']}; }}")
        delete_btn.clicked.connect(self._on_delete)
        btn_row.addWidget(delete_btn)
        layout.addLayout(btn_row)

        self._refresh()

    def _refresh(self) -> None:
        self._store.load()
        self._list.clear()
        self._edit.clear()
        entries = self._store.entries
        entries.reverse()  # newest first
        for e in entries:
            item = QListWidgetItem()
            widget = _MemoryItemWidget(e, self._store, self._list)
            item.setSizeHint(widget.sizeHint())
            self._list.addItem(item)
            self._list.setItemWidget(item, widget)
        active = len(self._store.enabled_entries())
        self._count_label.setText(f"共 {len(entries)} 条，启用 {active} 条")

    # ── selection → load full content ──────────────────────

    def _on_selection_changed(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        """When user clicks a list item, load its full summary into the edit area."""
        if current is None:
            self._edit.clear()
            return
        widget = self._list.itemWidget(current)
        if widget is None:
            return
        self._edit.setPlainText(widget._entry.summary)

    def _on_double_click(self, item: QListWidgetItem) -> None:
        """Double-click opens the detail dialog."""
        widget = self._list.itemWidget(item)
        if widget is None:
            return
        dlg = _MemoryDetailDialog(widget._entry, self._store, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh()
            # Re-select the same item if possible
            self._reselect_by_id(widget._entry.id)

    def _on_view_detail(self) -> None:
        """Open detail dialog for the currently selected item."""
        current = self._list.currentItem()
        if not current:
            return
        self._on_double_click(current)

    def _reselect_by_id(self, entry_id: str) -> None:
        """Try to re-select an item after refresh."""
        for i in range(self._list.count()):
            item = self._list.item(i)
            w = self._list.itemWidget(item)
            if w is not None and w._entry.id == entry_id:
                self._list.setCurrentItem(item)
                return

    # ── actions ────────────────────────────────────────────

    def _on_save_edit(self) -> None:
        current = self._list.currentItem()
        if not current:
            return
        widget = self._list.itemWidget(current)
        if not widget:
            return
        new_text = self._edit.toPlainText().strip()
        if not new_text:
            return
        self._store.update_summary(widget._entry.id, new_text)
        self._refresh()
        self._reselect_by_id(widget._entry.id)

    def _on_delete(self) -> None:
        current = self._list.currentItem()
        if not current:
            return
        widget = self._list.itemWidget(current)
        if not widget:
            return
        reply = QMessageBox.question(
            self, "确认", f"删除这条记忆？\n{widget._entry.preview()}",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._store.delete(widget._entry.id)
            self._refresh()
            self._edit.clear()


class _MemoryItemWidget(QWidget):
    """One row in the memory list: checkbox + date + preview."""

    def __init__(self, entry, store: MemoryStore, parent: QListWidget) -> None:
        super().__init__(parent)
        self._entry = entry
        self._store = store

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)
        self.setMinimumHeight(44)

        cb = QCheckBox()
        cb.setChecked(entry.enabled)
        cb.toggled.connect(lambda: store.toggle(entry.id))
        layout.addWidget(cb)

        date_label = QLabel(entry.date)
        date_label.setStyleSheet(f"color: {_C['accent']}; font-size: 11px; min-width: 120px;")
        layout.addWidget(date_label)

        group_name = getattr(entry, "group_name", "") or ""
        group_id = getattr(entry, "group_id", "") or ""
        if group_name or group_id:
            tag_label = QLabel(group_name or f"群{group_id}")
            tag_label.setStyleSheet(f"color: {_C['muted']}; font-size: 11px; min-width: 80px;")
            tag_label.setToolTip(f"group_id={group_id}" if group_id else "")
            layout.addWidget(tag_label)

        # Show a slightly longer preview; full content visible on click
        preview = entry.summary[:100] + "…" if len(entry.summary) > 100 else entry.summary
        full_label = QLabel(preview)
        full_label.setStyleSheet(f"color: {_C['ink']};")
        full_label.setWordWrap(True)
        full_label.setMinimumHeight(32)
        layout.addWidget(full_label, 1)
