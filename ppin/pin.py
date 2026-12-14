"""贴图窗口：置顶、拖动、边缘缩放、滚轮缩放、Ctrl+滚轮调透明度、右键菜单。

窗口四周留 ``_MARGIN`` 像素透明边距用来画轻投影，贴图区域固定在 (12, 12)。
贴图右边缘 / 下边缘内侧 8px 与右下角是缩放把手，其余区域按住即拖动。
"""
from __future__ import annotations

import ctypes
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QStandardPaths, Qt, Signal
from PySide6.QtGui import (QAction, QActionGroup, QColor, QGuiApplication, QIcon, QImage,
                           QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap,
                           QShowEvent, QWheelEvent)
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QWidget

from .icons import icon

_MARGIN = 12          # 投影留白，同时是窗口可点击的外圈
_HANDLE = 8           # 边缘 8px 内是缩放感应带
_MIN_ZOOM = 0.2
_MAX_ZOOM = 4.0
_MIN_OPACITY = 20
_MAX_OPACITY = 100
_ICON_COLOR = "#e8e8ea"
_MAX_CACHE_PIXELS = 16_000_000   # 单张贴图缓存上限（物理像素），防止 4x 放大吃爆内存

_GWL_EXSTYLE = -20
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_LAYERED = 0x00080000


class PinWindow(QWidget):
    """一张贴图。构造即显示，双击关闭。"""

    ocr_requested = Signal(QImage)
    translate_requested = Signal(QImage)

    def __init__(self, image: QImage, opacity: int = 100) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setWindowTitle("贴图")

        self._image = image
        self._zoom = 1.0
        self._dw = max(1, image.width())
        self._dh = max(1, image.height())
        self._pixmap: QPixmap | None = None
        self._pixmap_key: tuple[int, int, float] | None = None
        self._pinned = True
        self._click_through = False
        self._opacity = max(_MIN_OPACITY, min(_MAX_OPACITY, int(opacity)))

        # 拖动 / 缩放状态
        self._drag_offset: QPoint | None = None
        self._resize_zone = ""
        self._resize_origin = QPoint()
        self._resize_w = self._dw
        self._resize_h = self._dh

        self.setWindowOpacity(self._opacity / 100.0)
        self._fit_initial()
        self.show()
        self.raise_()

    # ---- 初始几何 ----
    def _fit_initial(self) -> None:
        """大图先缩到屏幕 80% 以内，小图保持 1:1。"""
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)
        iw = max(1, self._image.width())
        ih = max(1, self._image.height())
        fit = min(avail.width() * 0.8 / iw, avail.height() * 0.8 / ih)
        self._set_zoom(min(1.0, fit))
        self.move(avail.center() - QPoint(self.width() // 2, self.height() // 2))

    def _set_zoom(self, zoom: float) -> None:
        """设置显示比例，同步窗口尺寸与缓存。"""
        self._zoom = max(_MIN_ZOOM, min(_MAX_ZOOM, float(zoom)))
        self._dw = max(1, round(self._image.width() * self._zoom))
        self._dh = max(1, round(self._image.height() * self._zoom))
        self.resize(self._dw + 2 * _MARGIN, self._dh + 2 * _MARGIN)
        self.update()

    def _image_rect(self) -> QRect:
        return QRect(_MARGIN, _MARGIN, self._dw, self._dh)

    def _scaled_pixmap(self) -> QPixmap | None:
        """按当前显示尺寸平滑重采样，避免直接拉伸糊掉；高 DPI 下按物理像素生成。"""
        dpr = self.devicePixelRatioF()
        if round(self._dw * dpr) * round(self._dh * dpr) > _MAX_CACHE_PIXELS:
            return None  # 超大缩放不做缓存，直接交给 QPainter 平滑绘制
        key = (self._dw, self._dh, round(dpr, 3))
        if self._pixmap is None or self._pixmap_key != key:
            scaled = self._image.scaled(max(1, round(self._dw * dpr)),
                                        max(1, round(self._dh * dpr)),
                                        Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self._pixmap = QPixmap.fromImage(scaled)
            self._pixmap.setDevicePixelRatio(dpr)
            self._pixmap_key = key
        return self._pixmap

    # ---- 绘制 ----
    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        r = self._image_rect()

        # 轻投影：几层半透明圆角矩形叠出柔和边缘，比图形特效更可控
        p.setPen(Qt.NoPen)
        for i in range(6, 0, -1):
            p.setBrush(QColor(0, 0, 0, max(2, 16 - i * 2)))
            p.drawRoundedRect(r.adjusted(-i, -i + 2, i, i + 2), 4, 4)

        if not self._image.isNull():
            pm = self._scaled_pixmap()
            if pm is not None:
                p.drawPixmap(r.topLeft(), pm)
            else:
                p.drawImage(r, self._image)

        # 1px 边框
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 150), 1))
        p.drawRect(r.adjusted(0, 0, -1, -1))
        p.end()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        # 改 window flag 会重建原生窗口，透明度要重新贴上去
        self.setWindowOpacity(self._opacity / 100.0)

    # ---- 命中测试 ----
    def _zone_at(self, pos: QPoint) -> str:
        """返回 "" / "r" / "b" / "br"，判定点为窗口内坐标。"""
        r = self._image_rect()
        right = r.right() - _HANDLE + 1
        bottom = r.bottom() - _HANDLE + 1
        if pos.x() >= right and pos.y() >= bottom:
            return "br"
        if pos.x() >= right:
            return "r"
        if pos.y() >= bottom:
            return "b"
        return ""

    _CURSORS = {"br": Qt.SizeFDiagCursor, "r": Qt.SizeHorCursor, "b": Qt.SizeVerCursor}

    # ---- 鼠标 ----
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MiddleButton:
            # 中键复位：缩放回到贴合、透明度 100%
            self._fit_initial()
            self.set_opacity(100)
            event.accept()
            return
        if event.button() == Qt.RightButton:
            self._menu(event.globalPosition().toPoint())
            event.accept()
            return
        if event.button() != Qt.LeftButton:
            return
        zone = self._zone_at(event.position().toPoint())
        if zone:
            self._resize_zone = zone
            self._resize_origin = event.globalPosition().toPoint()
            self._resize_w = self._dw
            self._resize_h = self._dh
            self.setCursor(self._CURSORS[zone])
        else:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._resize_zone:
            self._resize_to(event.globalPosition().toPoint())
            return
        if self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            return
        zone = self._zone_at(event.position().toPoint())
        self.setCursor(self._CURSORS.get(zone, Qt.ArrowCursor))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        self._resize_zone = ""
        self.setCursor(self._CURSORS.get(self._zone_at(event.position().toPoint()), Qt.ArrowCursor))

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.close()
        event.accept()

    def _resize_to(self, gpos: QPoint) -> None:
        """按把手方向换算缩放比例，长宽比始终锁定。"""
        delta = gpos - self._resize_origin
        iw = max(1, self._image.width())
        ih = max(1, self._image.height())
        zx = (self._resize_w + delta.x()) / iw
        zy = (self._resize_h + delta.y()) / ih
        if self._resize_zone == "br":
            zoom = zx if abs(delta.x()) >= abs(delta.y()) else zy
        elif self._resize_zone == "r":
            zoom = zx
        else:
            zoom = zy
        self._set_zoom(zoom)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        if event.modifiers() & Qt.ControlModifier:
            self.set_opacity(self._opacity + (5 if delta > 0 else -5))
            event.accept()
            return

        old = self._zoom
        target = max(_MIN_ZOOM, min(_MAX_ZOOM, old * (1.1 if delta > 0 else 1 / 1.1)))
        if abs(target - old) < 1e-6:
            return
        local = event.position().toPoint()
        r = self._image_rect()
        inside = r.contains(local)
        anchor = local - r.topLeft()
        self._set_zoom(target)
        if inside:
            # 让光标下的图像点保持不动
            scaled = QPoint(round(anchor.x() * target / old), round(anchor.y() * target / old))
            self.move(event.globalPosition().toPoint() - QPoint(_MARGIN, _MARGIN) - scaled)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_Escape:
            self.close()
        elif event.key() == Qt.Key_C and event.modifiers() & Qt.ControlModifier:
            self._copy()
        else:
            super().keyPressEvent(event)

    # ---- 右键菜单 ----
    def _menu(self, global_pos: QPoint) -> None:
        m = QMenu(self)

        def _add(label: str, slot, name: str | None = None) -> QAction:
            act = QAction(icon(name, _ICON_COLOR) if name else QIcon(), label, m)
            act.triggered.connect(slot)
            m.addAction(act)
            return act

        _add("复制", self._copy, "copy")
        _add("保存…", self._save, "save")
        m.addSeparator()
        _add("取字", lambda: self.ocr_requested.emit(self._image), "ocr")
        _add("翻译", lambda: self.translate_requested.emit(self._image), "translate")
        m.addSeparator()

        pin_act = QAction(icon("pin", _ICON_COLOR), "置顶", m)
        pin_act.setCheckable(True)
        pin_act.setChecked(self._pinned)
        pin_act.toggled.connect(self.set_pinned)
        m.addAction(pin_act)

        through_act = QAction(icon("pin", _ICON_COLOR), "鼠标穿透", m)
        through_act.setCheckable(True)
        through_act.setChecked(self._click_through)
        through_act.toggled.connect(self.set_click_through)
        m.addAction(through_act)

        sub = m.addMenu("透明度")
        group = QActionGroup(sub)
        group.setExclusive(True)
        for pct in (20, 40, 60, 80, 100):
            act = QAction(f"{pct}%", sub)
            act.setCheckable(True)
            act.setChecked(pct == self._opacity)
            act.triggered.connect(lambda _checked=False, value=pct: self.set_opacity(value))
            group.addAction(act)
            sub.addAction(act)

        m.addSeparator()
        _add("关闭", self.close, "close")
        m.exec(global_pos)
        m.deleteLater()

    # ---- 菜单动作 ----
    def _copy(self) -> None:
        QApplication.clipboard().setImage(self._image)

    def _save(self) -> None:
        base = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation) or str(Path.home())
        default = str(Path(base) / time.strftime("ppin_%Y%m%d_%H%M%S.png"))
        path, _ = QFileDialog.getSaveFileName(self, "保存贴图", default,
                                              "PNG (*.png);;JPEG (*.jpg);;BMP (*.bmp)")
        if not path:
            return
        if not Path(path).suffix:
            path += ".png"
        self._image.save(path)

    # ---- 公开 API ----
    def set_pinned(self, pinned: bool) -> None:
        """置顶开关；切换 window flag 会重建原生窗口，可见时重新显示。"""
        self._pinned = bool(pinned)
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self._pinned)
        if visible:
            self.show()
            self.setWindowOpacity(self._opacity / 100.0)
            self.raise_()

    def is_pinned(self) -> bool:
        return self._pinned

    def set_click_through(self, enabled: bool) -> None:
        """鼠标穿透：开启后点击落到下层窗口。只能靠全局热键或托盘菜单恢复。"""
        enabled = bool(enabled)
        if enabled == self._click_through:
            return
        self._click_through = enabled
        hwnd = int(self.winId())
        user32 = ctypes.windll.user32
        try:
            get, setl = user32.GetWindowLongPtrW, user32.SetWindowLongPtrW
            get.restype = ctypes.c_ssize_t
            get.argtypes = [ctypes.c_void_p, ctypes.c_int]
            setl.restype = ctypes.c_ssize_t
            setl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        except AttributeError:      # 32 位解释器
            get, setl = user32.GetWindowLongW, user32.SetWindowLongW
        style = get(hwnd, _GWL_EXSTYLE)
        if enabled:
            style |= _WS_EX_TRANSPARENT | _WS_EX_LAYERED
        else:
            style &= ~_WS_EX_TRANSPARENT
        setl(hwnd, _GWL_EXSTYLE, style)

    def is_click_through(self) -> bool:
        return self._click_through

    def image(self) -> QImage:
        return self._image

    def set_opacity(self, percent: int) -> None:
        """20% ~ 100% 的窗口透明度。"""
        self._opacity = max(_MIN_OPACITY, min(_MAX_OPACITY, int(percent)))
        self.setWindowOpacity(self._opacity / 100.0)
