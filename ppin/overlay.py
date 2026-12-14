"""全屏框选：冻结截图、拖动框选、放大镜、选区后的快捷动作条。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QToolButton,
                               QWidget)

from . import DEFAULT_SKIN, icons
from .capture import Shot, grab_screen, virtual_rect
from .theme import palette, quickbar_qss

ACTIONS = [
    ("edit", "rect", "标注"),
    ("copy", "copy", "复制"),
    ("pin", "pin", "贴图"),
    ("ocr", "ocr", "取字"),
    ("translate", "translate", "翻译"),
    ("save", "save", "保存"),
]


class QuickBar(QWidget):
    """选区下方的小动作条。"""

    def __init__(self, parent: QWidget, on_action, skin: str = DEFAULT_SKIN) -> None:
        super().__init__(parent, Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet(quickbar_qss(skin))
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QWidget(self)
        panel.setObjectName("QuickBar")
        panel.setAttribute(Qt.WA_StyledBackground, True)
        shadow = QGraphicsDropShadowEffect(panel)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 120))
        panel.setGraphicsEffect(shadow)
        outer.addWidget(panel)
        lay = QHBoxLayout(panel)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(1)
        for key, icon_name, tip in ACTIONS:
            btn = QToolButton(panel)
            btn.setIcon(icons.icon(icon_name, palette(skin)["fg"], 22))
            btn.setIconSize(QSize(22, 22))
            btn.setToolTip(tip)
            btn.setAutoRaise(True)
            btn.setFixedSize(34, 34)
            btn.clicked.connect(lambda _c=False, k=key: on_action(k))
            lay.addWidget(btn)
            if key in ("edit", "pin", "translate"):
                sep = QFrame(panel)
                sep.setObjectName("QSep")
                sep.setFixedSize(1, 20)
                lay.addWidget(sep)


class SelectionOverlay(QWidget):
    """done(rect, shot, action)；cancelled()。

    quick=True 时松手后先弹动作条，由用户选动作；quick=False 时松手即用默认动作结束。
    """

    done = Signal(QRect, object, str)
    cancelled = Signal()

    MIN_SIZE = 3

    def __init__(self, quick: bool = True, skin: str = DEFAULT_SKIN) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self._quick = quick
        self._skin = skin
        self._shot: Shot = grab_screen()
        self.setGeometry(virtual_rect())
        self._sel = QRect()
        self._bar: QuickBar | None = None
        self._drag_origin: QPoint | None = None
        self._moving = False
        self._move_delta = QPoint()
        self._cursor = QPoint()
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    # ---- 绘制 ----
    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.drawImage(self.rect(), self._shot.image)
        p.fillRect(self.rect(), QColor(0, 0, 0, 110))
        if not self._sel.isNull():
            p.drawImage(self._sel, self._shot.image, self._shot.to_physical(self._sel))
            p.setPen(QPen(QColor("#4c8dff"), 1.6))
            p.drawRect(self._sel.adjusted(0, 0, -1, -1))
            p.setBrush(QColor("#ffffff"))
            for pt in (self._sel.topLeft(), self._sel.topRight(),
                       self._sel.bottomLeft(), self._sel.bottomRight()):
                p.drawRect(QRect(pt - QPoint(3, 3), pt + QPoint(3, 3)))
            self._draw_size_badge(p)
        else:
            self._draw_hint(p)
        self._draw_magnifier(p)

    def _draw_hint(self, p: QPainter) -> None:
        text = "拖动框选 · Enter 标注 · Esc 取消"
        p.setFont(QFont("Microsoft YaHei UI", 11))
        w = p.fontMetrics().horizontalAdvance(text) + 28
        r = QRect((self.width() - w) // 2, 28, w, 34)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 22, 200))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor("#e8e8ea"))
        p.drawText(r, Qt.AlignCenter, text)

    def _draw_size_badge(self, p: QPainter) -> None:
        text = f"{self._sel.width()} × {self._sel.height()}"
        p.setFont(QFont("Consolas", 9))
        tw = p.fontMetrics().horizontalAdvance(text) + 14
        x, y = self._sel.left(), self._sel.top() - 26
        if y < 4:
            y = self._sel.top() + 6
        r = QRect(x, y, tw, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 22, 220))
        p.drawRoundedRect(r, 4, 4)
        p.setPen(QColor("#e8e8ea"))
        p.drawText(r, Qt.AlignCenter, text)

    def _draw_magnifier(self, p: QPainter) -> None:
        if self._cursor.isNull():
            return
        dpr = self._shot.dpr
        size, zoom = 108, 4
        half = size // (2 * zoom)
        src = QRect(int((self._cursor.x() - half) * dpr), int((self._cursor.y() - half) * dpr),
                    max(1, int(size / zoom * dpr)), max(1, int(size / zoom * dpr)))
        dst = QRect(self._cursor.x() + 18, self._cursor.y() + 18, size, size)
        if dst.right() > self.width():
            dst.moveLeft(self._cursor.x() - size - 18)
        if dst.bottom() > self.height():
            dst.moveTop(self._cursor.y() - size - 18)
        p.drawImage(dst, self._shot.image, src)
        p.setPen(QPen(QColor("#ffffff"), 1))
        p.drawRect(dst)
        p.setPen(QPen(QColor("#4c8dff"), 1))
        cx, cy = dst.center().x(), dst.center().y()
        p.drawLine(cx - 5, cy, cx + 5, cy)
        p.drawLine(cx, cy - 5, cx, cy + 5)
        px, py = int(self._cursor.x() * dpr), int(self._cursor.y() * dpr)
        if 0 <= px < self._shot.image.width() and 0 <= py < self._shot.image.height():
            col = self._shot.image.pixelColor(px, py)
            p.setPen(QColor("#e8e8ea"))
            p.setFont(QFont("Consolas", 8))
            p.drawText(dst.adjusted(4, 4, -4, -4), Qt.AlignBottom | Qt.AlignLeft,
                       f"#{col.red():02X}{col.green():02X}{col.blue():02X}")

    # ---- 交互 ----
    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.RightButton:
            self._cancel()
            return
        self._hide_bar()
        self._cursor = ev.position().toPoint()
        if self._sel.isNull():
            self._drag_origin = self._cursor
            self._sel = QRect(self._cursor, self._cursor)
        elif self._sel.contains(self._cursor):
            self._moving = True
            self._move_delta = self._cursor - self._sel.topLeft()
        else:
            self._drag_origin = self._cursor
            self._sel = QRect(self._cursor, self._cursor)
        self.update()

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        pos = ev.position().toPoint()
        self._cursor = pos
        if self._drag_origin is not None:
            self._sel = QRect(self._drag_origin, pos).normalized()
        elif self._moving:
            self._sel.moveTopLeft(pos - self._move_delta)
            self._sel = self._sel.intersected(self.rect())
        self.update()

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if self._moving:
            self._moving = False
            self._show_bar()
            return
        self._drag_origin = None
        if self._sel.width() < self.MIN_SIZE or self._sel.height() < self.MIN_SIZE:
            self._sel = QRect()
            self.update()
            return
        if self._quick:
            self._show_bar()
        else:
            self._finish("edit")

    def mouseDoubleClickEvent(self, ev) -> None:  # noqa: N802
        if self._sel.isNull():
            self._sel = self.rect().adjusted(1, 1, -1, -1)
        self._finish("edit")

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        k = ev.key()
        step = 10 if ev.modifiers() & Qt.ShiftModifier else 1
        if k == Qt.Key_Escape:
            self._cancel()
        elif k in (Qt.Key_Return, Qt.Key_Enter):
            self._finish("edit")
        elif k == Qt.Key_C and ev.modifiers() & Qt.ControlModifier:
            self._finish("copy")
        elif k == Qt.Key_A and ev.modifiers() & Qt.ControlModifier:
            self._sel = self.rect().adjusted(1, 1, -1, -1)
            self._show_bar()
        elif k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and not self._sel.isNull():
            dx = -step if k == Qt.Key_Left else step if k == Qt.Key_Right else 0
            dy = -step if k == Qt.Key_Up else step if k == Qt.Key_Down else 0
            if ev.modifiers() & Qt.AltModifier:
                self._sel.setWidth(max(self.MIN_SIZE, self._sel.width() + dx))
                self._sel.setHeight(max(self.MIN_SIZE, self._sel.height() + dy))
            else:
                self._sel.translate(dx, dy)
            self._hide_bar()
            self.update()
        else:
            super().keyPressEvent(ev)

    # ---- 动作条 ----
    def _show_bar(self) -> None:
        if self._sel.isNull():
            return
        self._hide_bar()
        bar = QuickBar(self, self._finish, self._skin)
        bar.adjustSize()
        size = bar.size()
        x = self._sel.left()
        y = self._sel.bottom() + 8
        if y + size.height() > self.height():
            y = self._sel.top() - size.height() - 8
        if y < 0:
            y = self._sel.bottom() - size.height() - 8
        x = max(0, min(x, self.width() - size.width()))
        bar.move(x, max(0, y))
        bar.show()
        bar.raise_()
        self._bar = bar
        self.update()

    def _hide_bar(self) -> None:
        if self._bar is not None:
            self._bar.hide()
            self._bar.deleteLater()
            self._bar = None

    # ---- 结束 ----
    def _cancel(self) -> None:
        self._hide_bar()
        self.cancelled.emit()
        self.close()

    def _finish(self, action: str) -> None:
        if self._sel.width() < self.MIN_SIZE or self._sel.height() < self.MIN_SIZE:
            return
        rect = QRect(self._sel)
        self._hide_bar()
        self.hide()
        self.done.emit(rect, self._shot, action)
        self.close()


def select_region(quick: bool = False) -> tuple[QRect, Shot, str] | None:
    """同步版本，给命令行/测试用。"""
    from PySide6.QtCore import QEventLoop

    loop = QEventLoop()
    out: dict = {}

    def on_done(rect, shot, action):
        out.update(rect=rect, shot=shot, action=action)
        loop.quit()

    ov = SelectionOverlay(quick=quick)
    ov.done.connect(on_done)
    ov.cancelled.connect(loop.quit)
    loop.exec()
    if "rect" in out:
        return out["rect"], out["shot"], out["action"]
    return None
