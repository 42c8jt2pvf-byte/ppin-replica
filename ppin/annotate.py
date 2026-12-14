"""标注编辑器：无边框外壳 + 胶囊工具条 + 画布。"""
from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QAction, QColor, QFont, QGuiApplication, QImage, QKeySequence,
                           QPainter, QPainterPath, QPen, QPixmap, QShortcut, QUndoCommand,
                           QUndoStack)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QFrame, QGraphicsItem,
                               QGraphicsPathItem, QGraphicsPixmapItem, QGraphicsScene,
                               QGraphicsTextItem, QGraphicsView, QHBoxLayout, QLabel, QMenu,
                               QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from . import DEFAULT_SKIN, icons
from .theme import palette, stylesheet

SHAPE_COLOR = QColor("#ff4d4f")
MARKER_COLOR = QColor("#ffd166")
TEXT_FONT = QFont("Microsoft YaHei UI", 14)


def box_blur(image: QImage, radius: int) -> QImage:
    """可分离箱式模糊，走两遍近似高斯；不可逆，用于打码。"""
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
        p.setPen(QPen(QColor("#f5a524"), 1.5, Qt.DashLine))
        p.setBrush(QColor(245, 165, 36, 40))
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
    def __init__(self, editor: "Editor") -> None:
        super().__init__(editor.scene, editor)
        self._editor = editor
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setCursor(Qt.CrossCursor)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setBackgroundBrush(QColor(editor._c["bg"]))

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


class Editor(QWidget):
    """标注窗口。信号与旧版一致，外部接线不用改。"""

    pin_requested = Signal(QImage)
    ocr_requested = Signal(QImage)
    translate_requested = Signal(QImage)
    saved = Signal(str)

    TOOLS = [("rect", "矩形"), ("ellipse", "椭圆"), ("arrow", "箭头"), ("pen", "画笔"),
             ("marker", "荧光笔"), ("text", "文字"), ("mosaic", "马赛克"),
             ("blur", "模糊"), ("number", "序号")]

    def __init__(self, image: QImage, skin: str = DEFAULT_SKIN) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.setWindowTitle("标注")
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self._image = image
        self._tool = "rect"
        self._width = 3.0
        self._pending: QGraphicsItem | None = None
        self._rubber: RubberBand | None = None
        self._rubber_mode = "mosaic"
        self._counter = 0
        self._drag: QPoint | None = None
        self._c = palette(skin)
        self.setStyleSheet(stylesheet(skin))

        self.scene = QGraphicsScene(self)
        self.scene.setSceneRect(QRectF(0, 0, image.width(), image.height()))
        base = QGraphicsPixmapItem(QPixmap.fromImage(image))
        base.setZValue(-100)
        self.scene.addItem(base)
        self.view = Canvas(self)

        self.undo_stack = QUndoStack(self)
        self._build_ui()
        self._resize_for_image()
        QShortcut(QKeySequence.Copy, self, activated=self.copy_to_clipboard)
        QShortcut(QKeySequence.Save, self, activated=self.save_as)

    # ---- 外壳 ----
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget(self)
        header.setObjectName("Header")
        header.setFixedHeight(34)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(12, 0, 6, 0)
        hl.setSpacing(6)
        dot = QLabel("●", header)
        dot.setStyleSheet(f"color:{self._c['accent']}; font-size:10px; padding:0 2px 0 0;")
        hl.addWidget(dot)
        title = QLabel(f"标注 · {self._image.width()} × {self._image.height()}", header)
        title.setObjectName("Title")
        hl.addWidget(title)
        hl.addStretch(1)
        mini = QToolButton(header)
        mini.setIcon(icons.icon("minimize", self._c["muted"], 18))
        mini.setToolTip("最小化")
        mini.clicked.connect(self.showMinimized)
        hl.addWidget(mini)
        close = QToolButton(header)
        close.setIcon(icons.icon("close", self._c["muted"], 18))
        close.setToolTip("关闭 Esc")
        close.clicked.connect(self.close)
        hl.addWidget(close)
        header.installEventFilter(self)
        root.addWidget(header)
        self._header = header

        body = QWidget(self)
        bl = QVBoxLayout(body)
        bl.setContentsMargins(10, 10, 10, 10)
        bl.setSpacing(8)
        bl.addWidget(self.view, 1)
        bl.addWidget(self._build_toolbar(), 0, Qt.AlignHCenter)
        root.addWidget(body, 1)

    def _tool_btn(self, name: str, tip: str, checkable: bool = False) -> QToolButton:
        btn = QToolButton(self)
        btn.setIcon(icons.icon(name, self._c["fg"], 22))
        btn.setIconSize(QSize(22, 22))
        btn.setToolTip(tip)
        btn.setCheckable(checkable)
        btn.setFixedSize(34, 34)
        if checkable:
            btn.setProperty("accent_fg", True)
        return btn

    def _build_toolbar(self) -> QWidget:
        bar = QWidget(self)
        bar.setObjectName("ToolBar")
        bar.setFixedHeight(48)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for key, tip in self.TOOLS:
            btn = self._tool_btn(key, tip, checkable=True)
            btn.setChecked(key == "rect")
            btn.clicked.connect(lambda _c=False, k=key: self._set_tool(k))
            self._group.addButton(btn)
            lay.addWidget(btn)

        lay.addWidget(self._sep())
        undo = self._tool_btn("undo", "撤销 Ctrl+Z")
        undo.clicked.connect(self.undo_stack.undo)
        redo = self._tool_btn("redo", "重做 Ctrl+Y")
        redo.clicked.connect(self.undo_stack.redo)
        self._undo_btn, self._redo_btn = undo, redo
        self.undo_stack.canUndoChanged.connect(self._sync_history)
        self.undo_stack.canRedoChanged.connect(self._sync_history)
        lay.addWidget(undo)
        lay.addWidget(redo)

        lay.addWidget(self._sep())
        self._color_btn = QToolButton(bar)
        self._color_btn.setFixedSize(34, 34)
        self._color_btn.setPopupMode(QToolButton.InstantPopup)
        self._color_btn.setToolTip("颜色")
        self._fill_color_menu()
        lay.addWidget(self._color_btn)

        self._width_btn = QToolButton(bar)
        self._width_btn.setFixedSize(34, 34)
        self._width_btn.setPopupMode(QToolButton.InstantPopup)
        self._width_btn.setToolTip("线宽")
        self._fill_width_menu()
        lay.addWidget(self._width_btn)

        lay.addSpacing(6)
        lay.addWidget(self._sep())
        for name, tip, slot in (("copy", "复制 Ctrl+C", self.copy_to_clipboard),
                                ("save", "保存 Ctrl+S", self.save_as),
                                ("pin", "贴图", self.pin),
                                ("ocr", "取字", self.ocr),
                                ("translate", "翻译", self.translate)):
            btn = self._tool_btn(name, tip)
            btn.clicked.connect(slot)
            lay.addWidget(btn)

        lay.addWidget(self._sep())
        done = QPushButton("完成", bar)
        done.setObjectName("Primary")
        done.setFixedHeight(32)
        done.setCursor(Qt.PointingHandCursor)
        done.clicked.connect(self.copy_to_clipboard)
        lay.addWidget(done)
        self._sync_history()
        return bar

    def _sync_history(self, *_a) -> None:
        for btn, ok, name, tip in ((self._undo_btn, self.undo_stack.canUndo(), "undo", "撤销 Ctrl+Z"),
                                   (self._redo_btn, self.undo_stack.canRedo(), "redo", "重做 Ctrl+Y")):
            btn.setEnabled(ok)
            btn.setIcon(icons.icon(name, self._c["fg"] if ok else self._c["border_strong"], 22))
            btn.setToolTip(tip)

    def _sep(self) -> QFrame:
        line = QFrame(self)
        line.setObjectName("Sep")
        line.setFixedSize(1, 22)
        line.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        return line

    def _fill_color_menu(self) -> None:
        m = QMenu(self)
        for name, hexv in (("红", "#ff4d4f"), ("橙", "#f5a524"), ("黄", "#ffd166"),
                           ("绿", "#22c55e"), ("蓝", "#3b82f6"), ("白", "#ffffff"),
                           ("黑", "#111111")):
            m.addAction(icons.icon("rect", hexv), name,
                        lambda _c=False, v=hexv: self._set_color(v))
        self._color_btn.setMenu(m)
        self._color_btn.setIcon(icons.icon("rect", SHAPE_COLOR.name(), 18))

    def _set_color(self, hexv: str) -> None:
        global SHAPE_COLOR
        SHAPE_COLOR = QColor(hexv)
        self._color_btn.setIcon(icons.icon("rect", hexv, 18))

    def _fill_width_menu(self) -> None:
        m = QMenu(self)
        for w in (2, 3, 5, 8, 12):
            m.addAction(f"{w} px", lambda _c=False, v=w: self._set_width(v))
        self._width_btn.setMenu(m)
        self._width_btn.setText("3")

    def _set_width(self, w: int) -> None:
        self._width = float(w)
        self._width_btn.setText(str(w))

    def _set_tool(self, key: str) -> None:
        self._tool = key
        self.view.setCursor(Qt.IBeamCursor if key == "text" else Qt.CrossCursor)

    def _resize_for_image(self) -> None:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        max_w = int(screen.width() * 0.86)
        max_h = int(screen.height() * 0.82)
        w = min(self._image.width() + 20, max_w)
        h = min(self._image.height() + 34 + 48 + 20, max_h)
        self.resize(max(420, w), max(320, h))
        self._fit_scene()

    def _fit_scene(self) -> None:
        vw = self.view.viewport().width()
        vh = self.view.viewport().height()
        if vw < 20 or vh < 20:
            return
        scale = min(vw / self._image.width(), vh / self._image.height(), 1.0)
        self.view.resetTransform()
        self.view.scale(scale, scale)
        self.view.centerOn(self.scene.sceneRect().center())

    def resizeEvent(self, ev) -> None:  # noqa: N802
        super().resizeEvent(ev)
        self._fit_scene()

    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self._fit_scene)

    # ---- 拖动窗口 ----
    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self._header:
            if ev.type() == ev.Type.MouseButtonPress and ev.button() == Qt.LeftButton:
                self._drag = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()
                return True
            if ev.type() == ev.Type.MouseMove and self._drag is not None:
                self.move(ev.globalPosition().toPoint() - self._drag)
                return True
            if ev.type() == ev.Type.MouseButtonRelease:
                self._drag = None
                return True
        return super().eventFilter(obj, ev)

    # ---- 笔画 ----
    def begin_stroke(self, pos: QPointF) -> None:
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
        if t in ("mosaic", "blur"):
            self._rubber_mode = t
            self._rubber = RubberBand(pos)
            self.scene.addItem(self._rubber)
            self._pending = None
            return
        if t == "number":
            item = NumberItem(pos, self._counter + 1, SHAPE_COLOR,
                              radius=max(12.0, self._width * 6))
            self.scene.addItem(item)
            self.undo_stack.push(AddCommand(self.scene, item))
            self._counter += 1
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

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        if ev.key() == Qt.Key_Escape:
            self.close()
        elif ev.key() == Qt.Key_Z and ev.modifiers() & Qt.ControlModifier:
            self.undo_stack.undo()
        elif ev.key() == Qt.Key_Y and ev.modifiers() & Qt.ControlModifier:
            self.undo_stack.redo()
        else:
            super().keyPressEvent(ev)
