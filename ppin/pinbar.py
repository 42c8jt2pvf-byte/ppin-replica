"""贴图栏：横向缩略图条。

缩略图宽 120，点击把对应贴图提到最前并发出 ``pin_activated``，
右键缩略图直接关闭该贴图；没有贴图时整条自动隐藏。
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QMouseEvent, QPainter,
                           QPaintEvent, QPen, QPixmap)
from PySide6.QtWidgets import QHBoxLayout, QLayout, QWidget

from .pin import PinWindow

try:  # shiboken 判定 C++ 对象是否还活着
    from shiboken6 import isValid as _is_valid
except ImportError:  # pragma: no cover
    def _is_valid(obj: object) -> bool:
        return True

THUMB_W = 120          # 缩略图宽
THUMB_MAX_H = 90       # 超长图居中裁剪到这个高度
THUMB_MIN_H = 28       # 超扁图补到最小高度，保证可点

_BG = QColor("#232529")
_BORDER = QColor("#3a3c42")
_ACCENT = QColor("#4c8dff")
_THUMB_BG = QColor("#1b1c1f")


def _thumbnail(image: QImage, width: int = THUMB_W, dpr: float = 1.0) -> QPixmap:
    """按宽 120 逻辑像素生成缩略图，过高居中裁剪，过矮补边。

    高 DPI 下按 ``dpr`` 生成物理像素图并写回 devicePixelRatio，
    绘制时仍是 120 逻辑像素宽，但不会糊。
    """
    px_w = max(1, round(width * dpr))
    max_h = max(1, round(THUMB_MAX_H * dpr))
    min_h = max(1, round(THUMB_MIN_H * dpr))
    if image.isNull():
        pm = QPixmap(px_w, min_h)
        pm.fill(_THUMB_BG)
        pm.setDevicePixelRatio(dpr)
        return pm

    scaled = image.scaledToWidth(px_w, Qt.SmoothTransformation)
    if scaled.height() > max_h:
        top = (scaled.height() - max_h) // 2
        scaled = scaled.copy(0, top, scaled.width(), max_h)
    if scaled.height() < min_h:
        canvas = QImage(px_w, min_h, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(_THUMB_BG)
        p = QPainter(canvas)
        p.drawImage(0, (min_h - scaled.height()) // 2, scaled)
        p.end()
        scaled = canvas
    pm = QPixmap.fromImage(scaled)
    pm.setDevicePixelRatio(dpr)
    return pm


class _Thumb(QWidget):
    """单张缩略图：左键激活，右键关闭。"""

    def __init__(self, bar: "PinBar", win: PinWindow) -> None:
        super().__init__(bar)
        self._bar = bar
        self.win = win
        self._active = False
        dpr = self.devicePixelRatioF()
        self._pm = _thumbnail(win.image(), THUMB_W, dpr)
        # QPixmap.size() 是物理像素，缩略图按逻辑像素 120 定宽
        self.setFixedSize(round(self._pm.width() / dpr) + 4,
                          round(self._pm.height() / dpr) + 4)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"{win.image().width()} × {win.image().height()}")
        self.setAttribute(Qt.WA_Hover, True)

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(_THUMB_BG)
        p.drawRoundedRect(self.rect(), 4, 4)
        p.drawPixmap(2, 2, self._pm)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(_ACCENT if self._active else _BORDER, 2))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 3, 3)
        p.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._bar.activate_pin(self.win)
            event.accept()
        elif event.button() == Qt.RightButton:
            self._bar.close_pin(self.win)
            event.accept()


class PinBar(QWidget):
    """横向贴图栏，随贴图数量自动显示 / 隐藏。"""

    pin_activated = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowTitle("贴图栏")
        self.setMouseTracking(True)

        self._pins: list[PinWindow] = []
        self._thumbs: list[_Thumb] = []
        self._active: PinWindow | None = None
        self._placed = False
        self._user_moved = False
        self._drag: QPoint | None = None

        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(8, 8, 8, 8)
        self._lay.setSpacing(6)
        self._lay.setSizeConstraint(QLayout.SetFixedSize)
        self.hide()

    # ---- 绘制 ----
    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(_BORDER, 1))
        p.setBrush(_BG)
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)
        p.end()

    # ---- 增删 ----
    def add_pin(self, win: PinWindow) -> None:
        if win is None or not _is_valid(win) or win in self._pins:
            return
        self._pins.append(win)
        win.installEventFilter(self)
        win.destroyed.connect(lambda *_: self.remove_pin(win))
        self.refresh()

    def remove_pin(self, win: PinWindow) -> None:
        """移出贴图栏；缩略图重建延后一拍，避免删掉正在处理鼠标事件的孩子。"""
        if win not in self._pins:
            return
        self._pins.remove(win)
        if _is_valid(win):
            win.removeEventFilter(self)
        if self._active is win:
            self._active = None
        if not self._pins:
            self.hide()
        QTimer.singleShot(0, self.refresh)

    def refresh(self) -> None:
        """按当前贴图列表重建缩略图，并同步显示状态。"""
        self._pins = [w for w in self._pins if _is_valid(w)]
        if self._active is not None and self._active not in self._pins:
            self._active = None

        for thumb in self._thumbs:
            self._lay.removeWidget(thumb)
            thumb.setParent(None)
            thumb.deleteLater()
        self._thumbs.clear()

        for win in self._pins:
            thumb = _Thumb(self, win)
            self._lay.addWidget(thumb)
            self._thumbs.append(thumb)

        if not self._pins:
            self.hide()
            return

        self._lay.activate()
        self.adjustSize()
        self._ensure_placed()
        self._sync_active()
        self.show()
        self.raise_()

    # ---- 激活 / 关闭 ----
    def activate_pin(self, win: PinWindow) -> None:
        """点缩略图：贴图置前，发信号。"""
        if not _is_valid(win):
            self.remove_pin(win)
            return
        if win not in self._pins:
            return
        self._active = win
        if _is_valid(win):
            win.show()
            win.raise_()
            win.activateWindow()
        self.pin_activated.emit(win)
        self._sync_active()

    def close_pin(self, win: PinWindow) -> None:
        """关掉一张贴图；Close 事件会走 eventFilter 把它移出列表。"""
        if win not in self._pins:
            return
        if _is_valid(win):
            win.close()
        self.remove_pin(win)

    def _sync_active(self) -> None:
        for thumb in self._thumbs:
            thumb.set_active(thumb.win is self._active)

    # ---- 查询 ----
    def count(self) -> int:
        return len(self._pins)

    def pins(self) -> list[PinWindow]:
        return list(self._pins)

    def thumbnails(self) -> list[QWidget]:
        return list(self._thumbs)

    # ---- 事件 ----
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Close and isinstance(watched, PinWindow):
            self.remove_pin(watched)
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)
            self._user_moved = True

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag = None

    # ---- 定位 ----
    def _ensure_placed(self) -> None:
        """首次显示放屏幕底部居中；用户拖过之后不再自动挪。"""
        if self._placed and self._user_moved:
            return
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)
        x = avail.center().x() - self.width() // 2
        y = avail.bottom() - self.height() - 48
        self.move(x, y)
        self._placed = True
