"""屏幕抓取：mss 抓虚拟桌面（多屏拼成一张，物理像素），Qt 退路。

坐标约定：
  - Qt 的窗口/鼠标坐标是**逻辑像素**（受系统缩放影响）
  - mss 出来的位图是**物理像素**
  - Shot.dpr 保存两者比例；crop() 收逻辑矩形，内部换算成物理像素再裁
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtGui import QGuiApplication, QImage, QPainter


@dataclass
class Shot:
    image: QImage                 # 物理像素位图
    origin: QPoint                # 虚拟桌面左上角（逻辑坐标）
    dpr: float = 1.0              # 物理 / 逻辑
    origin_phys: QPoint = None    # 虚拟桌面左上角（物理坐标，gdigrab 用）

    @property
    def rect(self) -> QRect:      # 逻辑尺寸
        size = QSize(round(self.image.width() / self.dpr), round(self.image.height() / self.dpr))
        return QRect(self.origin, size)

    def to_physical(self, rect: QRect) -> QRect:
        local = rect.translated(-self.origin)
        return QRect(round(local.x() * self.dpr), round(local.y() * self.dpr),
                     round(local.width() * self.dpr), round(local.height() * self.dpr))

    def crop(self, rect: QRect) -> QImage:
        """rect 是逻辑坐标，返回物理像素图。"""
        phys = self.to_physical(rect).intersected(QRect(0, 0, self.image.width(), self.image.height()))
        return self.image.copy(phys)

    def physical_global(self, rect: QRect) -> QRect:
        """逻辑矩形 -> 物理屏幕坐标（给 ffmpeg gdigrab 的 offset_x/offset_y）。"""
        phys = self.to_physical(rect)
        base = self.origin_phys or QPoint(0, 0)
        return QRect(phys.topLeft() + base, phys.size())


def virtual_rect() -> QRect:
    r = QRect()
    for s in QGuiApplication.screens():
        r = r.united(s.geometry())
    return r


def grab_screen() -> Shot:
    vr = virtual_rect()
    try:
        import mss  # type: ignore

        with mss.mss() as s:
            mon = s.monitors[0]
            raw = s.grab(mon)
            img = QImage(raw.rgb, raw.width, raw.height, raw.width * 3,
                         QImage.Format_RGB888).convertToFormat(QImage.Format_RGB32)
            dpr = img.width() / max(1, vr.width())
            return Shot(img.copy(), QPoint(mon["left"], mon["top"]), dpr,
                        QPoint(mon["left"], mon["top"]))
    except Exception:
        img = QImage(vr.size(), QImage.Format_RGB32)
        img.fill(0)
        p = QPainter(img)
        for screen in QGuiApplication.screens():
            pm = screen.grabWindow(0)
            p.drawImage(screen.geometry().topLeft() - vr.topLeft(), pm.toImage())
        p.end()
        return Shot(img, vr.topLeft(), 1.0, vr.topLeft())


def grab_region(rect: QRect, shot: Shot | None = None) -> QImage:
    """rect 逻辑坐标。"""
    return (shot or grab_screen()).crop(rect)
