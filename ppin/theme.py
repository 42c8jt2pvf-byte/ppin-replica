"""皮肤：neutral（开源版）与 pixpin（闭源版，深色 + 橙色主色）。"""
from __future__ import annotations

NEUTRAL = {
    "bg": "#1b1c1f",
    "panel": "#232529",
    "border": "#33363c",
    "fg": "#e8e8ea",
    "muted": "#9aa0a6",
    "accent": "#4c8dff",
    "accent_fg": "#ffffff",
    "radius": 8,
}

PIXPIN = {
    "bg": "#202124",
    "panel": "#2a2b2f",
    "border": "#3a3c42",
    "fg": "#f1f1f3",
    "muted": "#a0a4ab",
    "accent": "#f59e0b",
    "accent_fg": "#201400",
    "radius": 10,
}


def palette(skin: str) -> dict:
    return PIXPIN if skin == "pixpin" else NEUTRAL


def stylesheet(skin: str) -> str:
    c = palette(skin)
    return f"""
    QWidget {{ background: {c['bg']}; color: {c['fg']};
               font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 12px; }}
    QToolBar, QFrame#Panel {{ background: {c['panel']}; border: 1px solid {c['border']};
                              border-radius: {c['radius']}px; }}
    QToolBar {{ spacing: 3px; padding: 4px 6px; border: none;
                border-top: 1px solid {c['border']}; }}
    QToolButton {{ background: transparent; border: none; border-radius: 6px; padding: 4px; }}
    QToolButton:hover {{ background: {c['border']}; }}
    QToolButton:checked {{ background: {c['accent']}; }}
    QPushButton {{ background: {c['panel']}; border: 1px solid {c['border']};
                   border-radius: 6px; padding: 6px 14px; }}
    QPushButton:hover {{ border-color: {c['accent']}; }}
    QPushButton#Primary {{ background: {c['accent']}; color: {c['accent_fg']}; border: none; }}
    QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{
        background: {c['panel']}; border: 1px solid {c['border']};
        border-radius: 6px; padding: 5px 8px; selection-background-color: {c['accent']}; }}
    QLabel#Hint {{ color: {c['muted']}; }}
    QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; padding: 4px; }}
    QMenu::item {{ padding: 6px 22px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {c['accent']}; color: {c['accent_fg']}; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; }}
    QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 4px; }}
    """
