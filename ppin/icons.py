"""图标全部用 QPainter 现画，不依赖任何外部资源文件。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _canvas(size: int = 24) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    return pm, p


def icon(name: str, color: str = "#e8e8ea", size: int = 24) -> QIcon:
    pm, p = _canvas(size)
    c = QColor(color)
    pen = QPen(c, 1.8)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    s = size
    if name == "rect":
        p.drawRoundedRect(QRectF(4, 6, s - 8, s - 12), 2, 2)
    elif name == "ellipse":
        p.drawEllipse(QRectF(4, 6, s - 8, s - 12))
    elif name == "arrow":
        p.drawLine(QPointF(5, s - 6), QPointF(s - 6, 6))
        p.drawLine(QPointF(s - 6, 6), QPointF(s - 11, 6))
        p.drawLine(QPointF(s - 6, 6), QPointF(s - 6, 11))
    elif name == "pen":
        path = QPainterPath(QPointF(5, s - 6))
        path.cubicTo(9, 4, 13, s - 2, s - 5, 8)
        p.drawPath(path)
    elif name == "marker":
        p.setPen(QPen(QColor(c.red(), c.green(), c.blue(), 140), 5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(5, s - 8), QPointF(s - 5, 8))
    elif name == "text":
        p.drawLine(QPointF(6, 6), QPointF(s - 6, 6))
        p.drawLine(QPointF(s / 2, 6), QPointF(s / 2, s - 6))
    elif name == "mosaic":
        p.drawRect(QRectF(4, 6, s - 8, s - 12))
        p.drawLine(QPointF(4, 12), QPointF(s - 4, 12))
        p.drawLine(QPointF(4, s - 12 + 6), QPointF(s - 4, s - 12 + 6))
        p.drawLine(QPointF(12, 6), QPointF(12, s - 6))
    elif name == "undo":
        path = QPainterPath(QPointF(s - 6, s - 7))
        path.cubicTo(s - 6, 8, 8, 6, 6, 12)
        p.drawPath(path)
        p.drawLine(QPointF(6, 12), QPointF(6, 7))
        p.drawLine(QPointF(6, 12), QPointF(11, 12))
    elif name == "redo":
        path = QPainterPath(QPointF(6, s - 7))
        path.cubicTo(6, 8, s - 8, 6, s - 6, 12)
        p.drawPath(path)
        p.drawLine(QPointF(s - 6, 12), QPointF(s - 6, 7))
        p.drawLine(QPointF(s - 6, 12), QPointF(s - 11, 12))
    elif name == "copy":
        p.drawRoundedRect(QRectF(8, 8, s - 12, s - 12), 2, 2)
        p.drawRoundedRect(QRectF(4, 4, s - 12, s - 12), 2, 2)
    elif name == "save":
        p.drawRoundedRect(QRectF(5, 4, s - 10, s - 8), 2, 2)
        p.drawLine(QPointF(9, s - 4), QPointF(9, s - 9))
        p.drawLine(QPointF(9, s - 9), QPointF(s - 6, s - 9))
    elif name == "pin":
        p.drawEllipse(QRectF(9, 4, 6, 6))
        p.drawLine(QPointF(12, 10), QPointF(12, s - 4))
    elif name == "close":
        p.drawLine(QPointF(6, 6), QPointF(s - 6, s - 6))
        p.drawLine(QPointF(s - 6, 6), QPointF(6, s - 6))
    elif name == "ocr":
        p.drawRect(QRectF(4, 5, s - 8, s - 10))
        p.drawLine(QPointF(7, 9), QPointF(s - 7, 9))
        p.drawLine(QPointF(7, 13), QPointF(s - 7, 13))
        p.drawLine(QPointF(7, 17), QPointF(s - 10, 17))
    elif name == "translate":
        p.drawLine(QPointF(4, 7), QPointF(12, 7))
        p.drawLine(QPointF(8, 5), QPointF(8, 7))
        p.drawArc(QRectF(4, 7, 8, 8), 180 * 16, 180 * 16)
        p.drawLine(QPointF(13, 18), QPointF(17, 10))
        p.drawLine(QPointF(17, 10), QPointF(21, 18))
        p.drawLine(QPointF(15, 15), QPointF(19, 15))
    elif name == "record":
        p.setBrush(QColor("#e5484d"))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(7, 7, s - 14, s - 14))
    elif name == "settings":
        p.drawEllipse(QRectF(9, 9, 6, 6))
        for a in range(0, 360, 45):
            import math
            r1, r2 = 7, 10
            x1 = 12 + r1 * math.cos(math.radians(a))
            y1 = 12 + r1 * math.sin(math.radians(a))
            x2 = 12 + r2 * math.cos(math.radians(a))
            y2 = 12 + r2 * math.sin(math.radians(a))
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    elif name == "number":
        p.drawEllipse(QRectF(4, 4, s - 8, s - 8))
        f = p.font()
        f.setPixelSize(int(s * 0.55))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(4, 4, s - 8, s - 8), Qt.AlignCenter, "1")
    elif name == "blur":
        p.drawRoundedRect(QRectF(4, 6, s - 8, s - 12), 3, 3)
        for i, alpha in enumerate((90, 150, 210)):
            c2 = QColor(c)
            c2.setAlpha(alpha)
            p.setPen(QPen(c2, 2))
            p.drawLine(QPointF(7 + i * 3, 9), QPointF(7 + i * 3, s - 9))
    elif name == "check":
        path = QPainterPath(QPointF(5, s * 0.55))
        path.lineTo(s * 0.42, s - 6)
        path.lineTo(s - 5, 6)
        p.drawPath(path)
    elif name == "minimize":
        p.drawLine(QPointF(6, s / 2), QPointF(s - 6, s / 2))
    elif name == "capture":
        for sx, sy in ((6, 6), (s - 6, 6), (6, s - 6), (s - 6, s - 6)):
            p.drawLine(QPointF(sx, sy), QPointF(sx + (6 if sx < s / 2 else -6), sy))
            p.drawLine(QPointF(sx, sy), QPointF(sx, sy + (6 if sy < s / 2 else -6)))
    elif name == "scroll":
        p.drawLine(QPointF(s / 2, 5), QPointF(s / 2, s - 8))
        p.drawLine(QPointF(s / 2, s - 8), QPointF(s / 2 - 5, s - 13))
        p.drawLine(QPointF(s / 2, s - 8), QPointF(s / 2 + 5, s - 13))
    elif name == "layers":
        p.drawRect(6, 7, s - 12, 8)
        p.drawRect(9, 13, s - 12, 8)
    elif name == "table":
        p.drawRect(5, 7, s - 10, s - 14)
        p.drawLine(QPointF(5, s / 2), QPointF(s - 5, s / 2))
        p.drawLine(QPointF(s / 2, 7), QPointF(s / 2, s - 7))
    elif name == "formula":
        p.drawLine(QPointF(8, 7), QPointF(6, 7))
        p.drawLine(QPointF(6, 7), QPointF(11, s - 7))
        p.drawLine(QPointF(8, s - 7), QPointF(6, s - 7))
        p.drawText(QRectF(s * 0.5, s * 0.35, s * 0.5, s * 0.5), Qt.AlignCenter, "x")
    elif name == "stop":
        p.drawRoundedRect(QRectF(8, 8, s - 16, s - 16), 2, 2)
    elif name == "quit":
        p.drawArc(QRectF(7, 7, s - 14, s - 14), 60 * 16, 240 * 16)
        p.drawLine(QPointF(s / 2, 5), QPointF(s / 2, s / 2))
    else:
        p.drawRect(QRectF(5, 5, s - 10, s - 10))
    p.end()
    return QIcon(pm)
