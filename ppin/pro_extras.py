"""闭源版专有功能：贴图历史、自动翻译开关、关于。

只在 pro 仓库存在；开源版 import 失败即跳过。
"""
from __future__ import annotations

from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def _fill_history(menu: QMenu, ctrl) -> None:
    menu.clear()
    live = [w for w in ctrl.pins if w.isVisible()]
    if not live:
        menu.addAction("（没有贴图）").setEnabled(False)
        return
    for i, w in enumerate(reversed(live), 1):
        label = f"{i}. {w.width()}×{w.height()}"
        act = menu.addAction(label)
        act.triggered.connect(lambda _c=False, win=w: (win.show(), win.raise_(), win.activateWindow()))
    menu.addSeparator()
    menu.addAction("全部关闭", lambda: [w.close() for w in list(live)])


def extend_menu(ctrl, menu: QMenu) -> None:
    menu.addSeparator()
    hist = menu.addMenu("贴图历史")
    hist.aboutToShow.connect(lambda: _fill_history(hist, ctrl))

    act = menu.addAction("取字后自动翻译")
    act.setCheckable(True)
    act.setChecked(bool(ctrl.cfg.auto_translate_ocr))
    act.toggled.connect(lambda v: (setattr(ctrl.cfg, "auto_translate_ocr", bool(v)), ctrl.cfg.save()))

    menu.addAction(
        "关于 PPin Pro",
        lambda: ctrl.tray.showMessage(
            "PPin Pro",
            "截图 / 标注 / 贴图 / 取字 / 翻译\n自定义 API · 自动翻译 · 贴图历史",
            QSystemTrayIcon.Information,
            4000,
        ),
    )
