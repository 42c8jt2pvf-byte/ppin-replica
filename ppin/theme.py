"""皮肤：pixpin（默认，深色 + 琥珀）与 neutral（浅灰蓝）。

设计口径：
- 三层表面：bg（窗口）→ surface（面板）→ raised（按钮/输入）
- 一个强调色，只给选中态与主按钮；描边一律 1px，不用重阴影
- 圆角 8/10/14 三档，控件高度统一 30/34
"""
from __future__ import annotations

PIXPIN = {
    "bg": "#1e1f22",
    "surface": "#26272b",
    "raised": "#2e3035",
    "hover": "#35383e",
    "border": "#3a3d44",
    "border_strong": "#4a4e57",
    "fg": "#edeef1",
    "muted": "#9aa1ab",
    "accent": "#f5a524",
    "accent_hover": "#ffb84d",
    "accent_fg": "#1c1305",
    "danger": "#ef4444",
    "radius": 10,
}

NEUTRAL = {
    "bg": "#f4f5f7",
    "surface": "#ffffff",
    "raised": "#ffffff",
    "hover": "#eef1f5",
    "border": "#d8dce3",
    "border_strong": "#c2c8d2",
    "fg": "#1f2328",
    "muted": "#6b7280",
    "accent": "#2563eb",
    "accent_hover": "#3b82f6",
    "accent_fg": "#ffffff",
    "danger": "#dc2626",
    "radius": 8,
}


def palette(skin: str) -> dict:
    return PIXPIN if skin == "pixpin" else NEUTRAL


def stylesheet(skin: str) -> str:
    c = palette(skin)
    return f"""
    QWidget {{
        background: {c['bg']};
        color: {c['fg']};
        font-family: "Microsoft YaHei UI", "Segoe UI";
        font-size: 12px;
    }}
    QMainWindow, QDialog {{ background: {c['bg']}; }}

    /* ---- 无边框头部 ---- */
    QWidget#Header {{
        background: {c['surface']};
        border-bottom: 1px solid {c['border']};
        border-top-left-radius: {c['radius']}px;
        border-top-right-radius: {c['radius']}px;
    }}
    QLabel#Title {{ font-size: 12px; color: {c['muted']}; padding-left: 2px; }}
    QLabel#Hint {{ color: {c['muted']}; }}
    QLabel {{ background: transparent; }}

    /* ---- 工具条容器 ---- */
    QWidget#ToolBar {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: {c['radius']}px;
    }}
    QWidget#ToolBar[floating="true"] {{
        border-radius: {c['radius']}px;
    }}
    QFrame#Sep {{ background: {c['border']}; max-width: 1px; min-width: 1px; }}

    /* ---- 工具按钮 ---- */
    QToolButton {{
        background: transparent;
        border: none;
        border-radius: 7px;
        padding: 5px;
    }}
    QToolButton:hover {{ background: {c['hover']}; }}
    QToolButton:pressed {{ background: {c['border']}; }}
    QToolButton:checked {{ background: {c['accent']}; }}
    QToolButton:checked:hover {{ background: {c['accent_hover']}; }}
    QToolButton::menu-indicator {{ image: none; width: 0; }}

    /* ---- 主/次按钮 ---- */
    QPushButton {{
        background: {c['raised']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 6px 14px;
        min-height: 18px;
    }}
    QPushButton:hover {{ border-color: {c['border_strong']}; background: {c['hover']}; }}
    QPushButton:pressed {{ background: {c['border']}; }}
    QPushButton#Primary {{
        background: {c['accent']};
        color: {c['accent_fg']};
        border: none;
        font-weight: 600;
    }}
    QPushButton#Primary:hover {{ background: {c['accent_hover']}; }}
    QPushButton#Ghost {{ background: transparent; border: 1px solid transparent; }}
    QPushButton#Ghost:hover {{ background: {c['hover']}; }}

    /* ---- 输入 ---- */
    QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{
        background: {c['raised']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 5px 9px;
        min-height: 20px;
        selection-background-color: {c['accent']};
        selection-color: {c['accent_fg']};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
        border-color: {c['accent']};
    }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QComboBox QAbstractItemView {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 4px;
        selection-background-color: {c['accent']};
        selection-color: {c['accent_fg']};
        outline: none;
    }}

    /* ---- 分组 ---- */
    QGroupBox {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: {c['radius']}px;
        margin-top: 14px;
        padding: 14px 12px 10px 12px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
        color: {c['muted']};
        font-weight: 500;
    }}

    /* ---- 菜单 ---- */
    QMenu {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 10px;
        padding: 6px;
    }}
    QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['accent']}; color: {c['accent_fg']}; }}
    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 5px 8px; }}
    QMenu::indicator {{ width: 14px; height: 14px; }}

    /* ---- 滚动条 ---- */
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{
        background: {c['border_strong']}; border-radius: 4px; min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {c['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:horizontal {{
        background: {c['border_strong']}; border-radius: 4px; min-width: 30px;
    }}

    QToolTip {{
        background: {c['raised']};
        color: {c['fg']};
        border: 1px solid {c['border']};
        border-radius: 6px;
        padding: 4px 8px;
    }}
    QCheckBox {{ spacing: 8px; background: transparent; }}
    QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
    QCheckBox::indicator {{
        width: 16px; height: 16px;
        border: 1px solid {c['border_strong']};
        border-radius: 5px;
        background: {c['raised']};
    }}
    QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; }}
    """


def quickbar_qss(skin: str) -> str:
    """选区动作条单独一份，避免被父窗口样式覆盖。"""
    c = palette(skin)
    return f"""
    QWidget#QuickBar {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 12px;
    }}
    QToolButton {{
        background: transparent; border: none; border-radius: 8px; padding: 6px;
    }}
    QToolButton:hover {{ background: {c['hover']}; }}
    QToolButton:pressed {{ background: {c['accent']}; }}
    QFrame#QSep {{ background: {c['border']}; max-width: 1px; min-width: 1px; }}
    """
