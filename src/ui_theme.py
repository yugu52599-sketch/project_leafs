"""Paper & Garden (纸与庭院) theme tokens and QSS for all Qt windows."""

from __future__ import annotations

COLORS: dict[str, str] = {
    "paper": "#F7F3EA",
    "paper_raised": "#FBF9F2",
    "paper_preview": "#EFEAD9",
    "hover": "#EDE7D7",
    "ink": "#2B2A26",
    "muted": "#8B8778",
    "weak": "#A9A595",
    "line": "#E3DCCB",
    "line2": "#E9E2D2",
    "border": "#DAD3C2",
    "menu_border": "#CFC8B6",
    "accent": "#5F7355",
    "accent_hover": "#4E6046",
    "warn": "#A0662F",
    "accent_mutsumi": "#5F7355",
    "accent_mortis": "#7C6A9B",
    "accent_sakiko": "#4C6FA8",
}

FONT_SANS = "Microsoft YaHei UI"
FONT_SERIF_CHAIN = "Noto Serif SC, Source Han Serif SC, Songti SC, SimSun"


def qss() -> str:
    c = COLORS
    return f"""
QMainWindow, QDialog {{
    background: {c['paper']};
    color: {c['ink']};
    font-family: "{FONT_SANS}";
    font-size: 13px;
}}
QWidget {{
    color: {c['ink']};
    font-family: "{FONT_SANS}";
    font-size: 13px;
}}
QLabel {{
    color: {c['ink']};
    background: transparent;
}}
QLabel[role="muted"] {{ color: {c['muted']}; font-size: 11px; }}
QLabel[role="brand"] {{
    font-family: {FONT_SERIF_CHAIN};
    font-size: 16px;
    color: {c['ink']};
}}
QLabel[role="title"] {{ font-size: 16px; font-weight: 600; }}
QLabel[role="warn"] {{ color: {c['warn']}; font-size: 12px; }}

QPushButton {{
    background: {c['paper_raised']};
    color: {c['ink']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 7px 16px;
}}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:disabled {{ color: {c['weak']}; border-color: {c['line']}; }}
QPushButton#launchBtn, QPushButton[role="primary"] {{
    background: {c['ink']};
    color: {c['paper']};
    border: 1px solid {c['ink']};
}}
QPushButton#launchBtn:hover, QPushButton[role="primary"]:hover {{
    background: {c['accent_hover']};
    border-color: {c['accent_hover']};
}}
QPushButton[role="link"] {{
    background: transparent;
    border: none;
    color: {c['muted']};
    padding: 4px 2px;
}}
QPushButton[role="link"]:hover {{ color: {c['ink']}; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {c['paper_raised']};
    color: {c['ink']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: {c['accent']};
    selection-color: {c['paper']};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{
    border-color: {c['accent']};
}}
QComboBox::drop-down {{ border: none; width: 18px; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 34px;
    height: 18px;
    border-radius: 9px;
    background: {c['line']};
    border: 1px solid {c['border']};
}}
QCheckBox::indicator:checked {{
    background: {c['accent']};
    border-color: {c['accent']};
}}

QScrollArea {{ background: {c['paper']}; border: none; }}
QListWidget {{
    background: {c['paper_raised']};
    color: {c['ink']};
    border: 1px solid {c['line']};
    border-radius: 6px;
    outline: none;
}}
QListWidget::item {{ padding: 6px 8px; border-bottom: 1px solid {c['line2']}; }}
QListWidget::item:selected {{ background: {c['hover']}; color: {c['ink']}; }}

QPushButton[nav="true"] {{
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    padding: 6px 4px;
    color: {c['muted']};
}}
QPushButton[nav="true"]:hover {{ color: {c['ink']}; }}
QPushButton[nav="true"][active="true"] {{
    color: {c['ink']};
    font-weight: 600;
    border-bottom: 2px solid {c['accent']};
}}

QMenu {{
    background: {c['paper_raised']};
    color: {c['ink']};
    border: 1px solid {c['menu_border']};
    border-radius: 4px;
    padding: 4px 0;
    font-family: "{FONT_SANS}";
    font-size: 13px;
}}
QMenu::item {{ padding: 6px 16px; background: transparent; }}
QMenu::item:selected {{ background: {c['hover']}; color: {c['ink']}; }}
QMenu::separator {{ height: 1px; background: {c['line']}; margin: 4px 0; }}

QStatusBar {{ background: {c['paper']}; color: {c['muted']}; }}
QToolTip {{
    background: {c['paper_raised']};
    color: {c['ink']};
    border: 1px solid {c['border']};
    padding: 4px 8px;
}}
"""
