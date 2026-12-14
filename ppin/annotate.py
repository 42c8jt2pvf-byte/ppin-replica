"""标注编辑器：矩形 / 椭圆 / 箭头 / 画笔 / 荧光笔 / 文字 / 马赛克 + 撤销重做。"""
from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QAction, QActionGroup, QColor, QFont, QImage, QPainter, QPainterPath,
                           QPen, QPixmap, QUndoCommand, QUndoStack)
from PySide6.QtWidgets import (QApplication, QFileDialog, QGraphicsItem, QGraphicsPathItem,
                               QGraphicsPixmapItem, QGraphicsScene, QGraphicsTextItem,
                               QGraphicsView, QMainWindow, QMenu, QSizePolicy, QToolBar,
                               QToolButton, QWidget)

from . import DEFAULT_SKIN, icons

SHAPE_COLOR = QColor("#ff4d4f")
MARKER_COLOR = QColor("#ffd166")
TEXT_FONT = QFont("Microsoft YaHei UI", 14)


def box_blur(image: QImage, radius: int) -> QImage:
    """可分离箱式模糊，走两遍近似高斯；不可逆，用于「打码」。"""
    r = max(1, int(radius))
    img = image.convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    arr = np.frombuffer(img.constBits(), np.uint8).reshape(h, w, 4).astype(np.uint16)

    def blur_axis(a: np.ndarray, rad: int, axis: int) -> np.ndarray:
        pad = [(0, 0)] * a.ndim
        pad[axis] = (rad + 1, rad)
        ap = np.pad(a, pad, mode="edge")
        cs = np.cumsum(ap, axis=axis, dtype=np.uint32)
        hi = [slice(None)] * a.ndim
        lo = [slice(None)] * a.ndim
        hi[axis] = slice(2 * rad + 1, None)
        lo[axis] = slice(0, -(2 * rad + 1))
        return ((cs[tuple(hi)] - cs[tuple(lo)]) // (2 * rad + 1)).astype(np.uint16)

    for _ in range(2):
        arr = blur_axis(arr, r, 1)
        arr = blur_axis(arr, r, 0)
    out = np.ascontiguousarray(arr.astype(np.uint8))
    return QImage(out.data, w, h, w * 4, QImage.Format_RGBA8888).copy()


class NumberItem(QGraphicsItem):
    """步骤序号：圆泡 + 数字 + 左下小尾巴。"""

    def __init__(self, pos: QPointF, index: int, color: QColor, radius: float = 18.0) -> None:
        super().__init__()
        self._pos = pos
        self._index = index
        self._color = QColor(color)
        self._radius = radius

    def boundingRect(self) -> QRectF:  # noqa: N802
        r = self._radius
        return QRectF(self._pos.x() - r - 2, self._pos.y() - r - 2, 2 * r + 20, 2 * r + 20)

    def paint(self, p: QPainter, *_a) -> None:
        r = self._radius
        c = self._pos
        p.setPen(Qt.NoPen)
        p.setBrush(self._color)
        p.drawEllipse(c, r, r)
        p.drawPolygon([QPointF(c.x() - r * 0.45, c.y() + r * 0.95),
                       QPointF(c.x() - r * 0.05, c.y() + r * 0.95),
                       QPointF(c.x() - r * 0.55, c.y() + r * 1.55)])
        p.setPen(QColor("#ffffff"))
        f = QFont("Segoe UI", max(7, int(r * 0.95)))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), Qt.AlignCenter, str(self._index))


class ArrowItem(QGraphicsItem):
    def __init__(self, start: QPointF, color: QColor, width: float) -> None:
        super().__init__()
        self._start, self._end = start, start
        self._color, self._width = color, width

    def set_end(self, p: QPointF) -> None:
        self.prepareGeometryChange()
        self._end = p

    def boundingRect(self) -> QRectF:  # noqa: N802
        return QRectF(self._start, self._end).normalized().adjusted(-24, -24, 24, 24)

    def paint(self, p: QPainter, *_a) -> None:
        p.setPen(QPen(self._color, self._width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(self._start, self._end)
        ang = math.atan2(self._end.y() - self._start.y(), self._end.x() - self._start.x())
        size = 12 + self._width * 2
        for delta in (math.radians(150), math.radians(-150)):
            p.drawLine(self._end, QPointF(self._end.x() + size * math.cos(ang + delta),
                                          self._end.y() + size * math.sin(ang + delta)))


class ShapeItem(QGraphicsItem):
    def __init__(self, start: QPointF, ellipse: bool, color: QColor, width: float) -> None:
        super().__init__()
        self._start, self._end = start, start
        self._ellipse, self._color, self._width = ellipse, color, width

    def set_end(self, p: QPointF) -> None:
        self.prepareGeometryChange()
        self._end = p

    def boundingRect(self) -> QRectF:  # noqa: N802
        return QRectF(self._start, self._end).normalized().adjusted(-4, -4, 4, 4)

    def paint(self, p: QPainter, *_a) -> None:
        p.setPen(QPen(self._color, self._width))
        r = QRectF(self._start, self._end).normalized()
        p.drawEllipse(r) if self._ellipse else p.drawRect(r)


class PenItem(QGraphicsPathItem):
    def __init__(self, start: QPointF, color: QColor, width: float, alpha: int = 255) -> None:
        super().__init__()
        c = QColor(color)
        c.setAlpha(alpha)
        self.setPen(QPen(c, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        path = QPainterPath(start)
        path.lineTo(start)
        self.setPath(path)

    def add_point(self, p: QPointF) -> None:
        path = self.path()
        path.lineTo(p)
        self.setPath(path)


class RubberBand(QGraphicsItem):
    """马赛克拖拽时的虚线框。"""

    def __init__(self, start: QPointF) -> None:
        super().__init__()
        self._start = self._end = start

    def set_end(self, p: QPointF) -> None:
        self.prepareGeometryChange()
        self._end = p

    def rect(self) -> QRectF:
        return QRectF(self._start, self._end).normalized()

    def boundingRect(self) -> QRectF:  # noqa: N802
        return self.rect().adjusted(-2, -2, 2, 2)

    def paint(self, p: QPainter, *_a) -> None:
        pen = QPen(QColor("#4c8dff"), 1.5, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(QColor(76, 141, 255, 40))
        p.drawRect(self.rect())


class AddCommand(QUndoCommand):
    def __init__(self, scene: QGraphicsScene, item: QGraphicsItem) -> None:
        super().__init__("添加")
        self._scene, self._item = scene, item

    def redo(self) -> None:
        if self._item.scene() is None:
            self._scene.addItem(self._item)

    def undo(self) -> None:
        if self._item.scene() is not None:
            self._scene.removeItem(self._item)


class Canvas(QGraphicsView):
    """把鼠标事件转给 Editor，避免 QGraphicsView 自己吃掉。"""

    def __init__(self, editor: "Editor") -> None:
        super().__init__(editor.scene, editor)
        self._editor = editor
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setCursor(Qt.CrossCursor)

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self._editor.begin_stroke(self.mapToScene(ev.position().toPoint()))
        else:
            super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        self._editor.extend_stroke(self.mapToScene(ev.position().toPoint()))

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self._editor.end_stroke(self.mapToScene(ev.position().toPoint()))
        else:
            super().mouseReleaseEvent(ev)


class Editor(QMainWindow):
    pin_requested = Signal(QImage)
    ocr_requested = Signal(QImage)
    translate_requested = Signal(QImage)
    saved = Signal(str)

    def __init__(self, image: QImage) -> None:
        super().__init__(None)
        self.setWindowTitle("标注")
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self._image = image
        self._tool = "rect"
        self._width = 3.0
        self._pending: QGraphicsItem | None = None
        self._rubber: RubberBand | None = None
        self._rubber_mode = "mosaic"
        self._counter = 0
        self._start: QPointF | None = None

        self.scene = QGraphicsScene(self)
        self.scene.setSceneRect(QRectF(0, 0, image.width(), image.height()))
        base = QGraphicsPixmapItem(QPixmap.fromImage(image))
        base.setZValue(-100)
        self.scene.addItem(base)

        self.view = Canvas(self)
        self.setCentralWidget(self.view)
        self.undo_stack = QUndoStack(self)
        self._build_toolbar()
        self._fit()

    # ---- 工具栏 ----
    def _build_toolbar(self) -> None:
        tb = QToolBar("tools", self)
        tb.setMovable(False)
        tb.setIconSize(QSize(20, 20))
        # PixPin 风格把工具条放在图片下沿；开源版放顶部
        self.addToolBar(Qt.BottomToolBarArea if DEFAULT_SKIN == "pixpin" else Qt.TopToolBarArea, tb)

        group = QActionGroup(self)
        group.setExclusive(True)
        for key, tip in (("rect", "矩形"), ("ellipse", "椭圆"), ("arrow", "箭头"),
                         ("pen", "画笔"), ("marker", "荧光笔"), ("text", "文字"),
                         ("mosaic", "马赛克"), ("blur", "模糊"), ("number", "序号")):
            act = QAction(icons.icon(key), tip, self)
            act.setCheckable(True)
            act.setToolTip(tip)
            act.setChecked(key == "rect")
            act.triggered.connect(lambda _c=False, k=key: self._set_tool(k))
            group.addAction(act)
            tb.addAction(act)

        tb.addSeparator()
        undo = QAction(icons.icon("undo"), "撤销", self)
        undo.setShortcut("Ctrl+Z")
        undo.triggered.connect(self.undo_stack.undo)
        redo = QAction(icons.icon("redo"), "重做", self)
        redo.setShortcut("Ctrl+Y")
        redo.triggered.connect(self.undo_stack.redo)
        tb.addAction(undo)
        tb.addAction(redo)

        tb.addSeparator()
        for key, tip, slot in (("copy", "复制 Ctrl+C", self.copy_to_clipboard),
                               ("save", "保存 Ctrl+S", self.save_as),
                               ("pin", "贴图", self.pin),
                               ("ocr", "取字", self.ocr),
                               ("translate", "翻译", self.translate)):
            act = QAction(icons.icon(key), tip, self)
            act.setToolTip(tip)
            act.triggered.connect(slot)
            tb.addAction(act)

        tb.addSeparator()
        self._color_btn = QToolButton(self)
        self._color_btn.setToolTip("颜色")
        self._color_btn.setPopupMode(QToolButton.InstantPopup)
        self._paint_color_menu()
        tb.addWidget(self._color_btn)

        self._width_btn = QToolButton(self)
        self._width_btn.setToolTip("线宽")
        self._width_btn.setPopupMode(QToolButton.InstantPopup)
        self._paint_width_menu()
        tb.addWidget(self._width_btn)

        spacer = QWidget(self)
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        close = QAction(icons.icon("close"), "关闭 Esc", self)
        close.setShortcut("Esc")
        close.triggered.connect(self.close)
        tb.addAction(close)

    def _set_tool(self, key: str) -> None:
        self._tool = key
        self.view.setCursor(Qt.IBeamCursor if key == "text" else Qt.CrossCursor)

    def _paint_color_menu(self) -> None:
        m = QMenu(self)
        for name, hexv in (("红", "#ff4d4f"), ("橙", "#f59e0b"), ("黄", "#ffd166"),
                           ("绿", "#22c55e"), ("蓝", "#4c8dff"), ("白", "#ffffff"), ("黑", "#111111")):
            m.addAction(icons.icon("rect", hexv), name, lambda _c=False, v=hexv: self._set_color(v))
        self._color_btn.setMenu(m)
        self._color_btn.setIcon(icons.icon("rect", SHAPE_COLOR.name()))

    def _set_color(self, hexv: str) -> None:
        global SHAPE_COLOR
        SHAPE_COLOR = QColor(hexv)
        self._color_btn.setIcon(icons.icon("rect", hexv))

    def _paint_width_menu(self) -> None:
        m = QMenu(self)
        for w in (2, 3, 5, 8, 12):
            m.addAction(f"{w} px", lambda _c=False, v=w: self._set_width(v))
        self._width_btn.setMenu(m)
        self._width_btn.setText("3")

    def _set_width(self, w: int) -> None:
        self._width = float(w)
        self._width_btn.setText(str(w))

    def _fit(self) -> None:
        v = self.view
        if self._image.width() > 1400 or self._image.height() > 850:
            v.fitInView(self.scene.sceneRect().adjusted(-8, -8, 8, 8), Qt.KeepAspectRatio)
        else:
            v.centerOn(self.scene.sceneRect().center())

    # ---- 笔画 ----
    def begin_stroke(self, pos: QPointF) -> None:
        self._start = pos
        t = self._tool
        if t == "text":
            item = QGraphicsTextItem("文字")
            item.setDefaultTextColor(SHAPE_COLOR)
            item.setFont(TEXT_FONT)
            item.setPos(pos)
            item.setTextInteractionFlags(Qt.TextEditorInteraction)
            item.setFocus()
            self.scene.addItem(item)
            self.undo_stack.push(AddCommand(self.scene, item))
            self._pending = None
            return
        if t == "rect":
            item = ShapeItem(pos, False, SHAPE_COLOR, self._width)
        elif t == "ellipse":
            item = ShapeItem(pos, True, SHAPE_COLOR, self._width)
        elif t == "arrow":
            item = ArrowItem(pos, SHAPE_COLOR, self._width)
        elif t == "pen":
            item = PenItem(pos, SHAPE_COLOR, self._width)
        elif t == "marker":
            item = PenItem(pos, MARKER_COLOR, 16, alpha=110)
        elif t == "mosaic":
            self._rubber_mode = "mosaic"
            self._rubber = RubberBand(pos)
            self.scene.addItem(self._rubber)
            self._pending = None
            return
        elif t == "blur":
            self._rubber_mode = "blur"
            self._rubber = RubberBand(pos)
            self.scene.addItem(self._rubber)
            self._pending = None
            return
        elif t == "number":
            item = NumberItem(pos, self._counter + 1, SHAPE_COLOR,
                              radius=max(12.0, self._width * 6))
            self.scene.addItem(item)
            self.undo_stack.push(AddCommand(self.scene, item))
            self._counter += 1
            self._pending = None
            return
        else:
            return
        self.scene.addItem(item)
        self._pending = item

    def extend_stroke(self, pos: QPointF) -> None:
        if self._rubber is not None:
            self._rubber.set_end(pos)
            return
        if self._pending is None:
            return
        if isinstance(self._pending, (ShapeItem, ArrowItem)):
            self._pending.set_end(pos)
        elif isinstance(self._pending, PenItem):
            self._pending.add_point(pos)

    def end_stroke(self, pos: QPointF) -> None:
        if self._rubber is not None:
            rect = self._rubber.rect().toRect()
            self.scene.removeItem(self._rubber)
            self._rubber = None
            if rect.width() >= 4 and rect.height() >= 4:
                if self._rubber_mode == "blur":
                    self._add_blur(rect)
                else:
                    self._add_mosaic(rect)
            return
        item = self._pending
        self._pending = None
        self._start = None
        if item is None:
            return
        if isinstance(item, (ShapeItem, ArrowItem)):
            r = item.boundingRect()
            if r.width() < 4 and r.height() < 4:
                self.scene.removeItem(item)
                return
        self.undo_stack.push(AddCommand(self.scene, item))

    def _add_mosaic(self, rect: QRect) -> None:
        rect = rect.intersected(QRect(0, 0, self._image.width(), self._image.height()))
        src = self._image.copy(rect)
        if src.isNull():
            return
        block = max(6, min(rect.width(), rect.height()) // 10)
        small = src.scaled(max(1, rect.width() // block), max(1, rect.height() // block),
                           Qt.IgnoreAspectRatio, Qt.FastTransformation)
        pix = QPixmap.fromImage(small.scaled(rect.width(), rect.height(),
                                             Qt.IgnoreAspectRatio, Qt.FastTransformation))
        item = QGraphicsPixmapItem(pix)
        item.setPos(rect.topLeft())
        item.setZValue(50)
        self.scene.addItem(item)
        self.undo_stack.push(AddCommand(self.scene, item))

    def _add_blur(self, rect: QRect) -> None:
        rect = rect.intersected(QRect(0, 0, self._image.width(), self._image.height()))
        if rect.width() < 2 or rect.height() < 2:
            return
        radius = max(4, min(rect.width(), rect.height()) // 10)
        pix = QPixmap.fromImage(box_blur(self._image.copy(rect), radius))
        item = QGraphicsPixmapItem(pix)
        item.setPos(rect.topLeft())
        item.setZValue(60)
        self.scene.addItem(item)
        self.undo_stack.push(AddCommand(self.scene, item))

    # ---- 输出 ----
    def render_image(self) -> QImage:
        self.scene.clearSelection()
        out = QImage(self._image.size(), QImage.Format_ARGB32)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.Antialiasing)
        self.scene.render(p, QRectF(out.rect()), self.scene.sceneRect())
        p.end()
        return out

    def copy_to_clipboard(self) -> None:
        QApplication.clipboard().setImage(self.render_image())
        self.close()

    def save_as(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "保存图片",
                                              str(Path.home() / f"ppin_{int(time.time())}.png"),
                                              "PNG (*.png);;JPEG (*.jpg)")
        if path:
            self.render_image().save(path)
            self.saved.emit(path)
            self.close()

    def pin(self) -> None:
        self.pin_requested.emit(self.render_image())
        self.close()

    def ocr(self) -> None:
        self.ocr_requested.emit(self._image)
        self.close()

    def translate(self) -> None:
        self.translate_requested.emit(self._image)
        self.close()
