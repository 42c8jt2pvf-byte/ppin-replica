"""录屏界面：录制中置顶小窗（计时 / 暂停 / 停止）与录制结果窗口（裁剪 / GIF / 打开目录）。

所有图标都由 icons.icon() 现画，不引入外部资源；界面外壳用 theme.palette() 的颜色。
"""
from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import (QObject, QPoint, QRect, QRunnable, QSize, Qt, QThreadPool,
                            QTimer, Signal)
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QDialog, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QToolButton, QVBoxLayout, QWidget)

from .icons import icon
from .record import RecordError, extract_frame, probe_duration, to_gif, trim_video
from .theme import palette

__all__ = ["RecordHUD", "RecordResultDialog"]


def _fmt(seconds: float) -> str:
    s = max(0, int(seconds))
    if s >= 3600:
        return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"
    return f"{s // 60:02d}:{s % 60:02d}"


def _human_size(path: Path) -> str:
    try:
        n = path.stat().st_size
    except OSError:
        return "?"
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} MB"
    return f"{n / 1024:.0f} KB"


class _JobSignals(QObject):
    done = Signal(object)
    fail = Signal(str)


class _Job(QRunnable):
    """把一个阻塞的 ffmpeg 调用丢到线程池，避免 UI 冻结。"""

    def __init__(self, fn: Callable[[], object]) -> None:
        super().__init__()
        self.fn = fn
        self.signals = _JobSignals()

    def run(self) -> None:  # noqa: D401
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001 - 消息要原样给用户看
            try:
                self.signals.fail.emit(str(exc) or exc.__class__.__name__)
            except RuntimeError:      # 窗口已关，没人接了
                pass
            return
        try:
            self.signals.done.emit(result)
        except RuntimeError:
            pass


class RecordHUD(QWidget):
    """录制中悬浮条：红点 + 计时 + 暂停/继续 + 停止。

    stop_clicked / pause_clicked 只报告点击；暂停的视觉状态由调用方通过
    set_paused() 同步（点击时先本地翻转，调用方失败可再纠正）。
    """

    stop_clicked = Signal()
    pause_clicked = Signal()

    def __init__(self, skin: str = "pixpin", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._c = palette(skin)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFixedSize(260, 46)
        # 应用级 stylesheet 会给 QWidget 上背景色，这里显式透明化子控件
        self.setStyleSheet(
            f"QLabel {{ background: transparent; color: {self._c['fg']}; }}"
            f"QLabel#Hint {{ color: {self._c['muted']}; }}"
            f"QToolButton {{ background: transparent; border: none;"
            f" border-radius: 6px; color: {self._c['fg']}; padding: 2px 4px; }}"
            f"QToolButton:hover {{ background: rgba(255, 255, 255, 28); }}"
            f"QToolButton:disabled {{ color: {self._c['muted']}; }}")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 8, 8)
        lay.setSpacing(8)

        self._dot = QLabel(self)
        self._dot.setFixedSize(14, 14)
        lay.addWidget(self._dot)

        self._time = QLabel("00:00", self)
        self._time.setFont(QFont("Consolas", 12, QFont.Bold))
        self._time.setFixedWidth(56)
        lay.addWidget(self._time)

        self._status = QLabel("", self)
        self._status.setObjectName("Hint")
        self._status.setFixedWidth(44)
        lay.addWidget(self._status)
        lay.addStretch(1)

        self._pause_btn = QToolButton(self)
        self._pause_btn.setText("暂停")
        self._pause_btn.setToolTip("暂停 / 继续录制")
        self._pause_btn.setCursor(Qt.PointingHandCursor)
        self._pause_btn.setFixedSize(48, 28)
        self._pause_btn.clicked.connect(self._on_pause)
        lay.addWidget(self._pause_btn)

        self._stop_btn = QToolButton(self)
        self._stop_btn.setIcon(icon("stop", self._c["fg"], 16))
        self._stop_btn.setIconSize(QSize(16, 16))
        self._stop_btn.setToolTip("停止并保存")
        self._stop_btn.setCursor(Qt.PointingHandCursor)
        self._stop_btn.setFixedSize(30, 28)
        self._stop_btn.clicked.connect(self._on_stop)
        lay.addWidget(self._stop_btn)

        self._t0 = 0.0
        self._accum = 0.0
        self._paused = False
        self._drag_from: QPoint | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._tick)
        self._render_paused()

    # ---- 状态 ----
    def begin(self) -> None:
        """开始计时（调用方 show() 之后调用）。"""
        self._t0 = time.monotonic()
        self._accum = 0.0
        self._paused = False
        self._pause_btn.setEnabled(True)
        self._stop_btn.setEnabled(True)
        self._pause_btn.setText("暂停")
        self._status.setText("")
        self._render_paused()
        self._tick()
        self._timer.start()

    def finish(self) -> None:
        """停止计时，保留最终读数。"""
        self._accrue()
        self._timer.stop()
        self._tick()

    def set_paused(self, paused: bool) -> None:
        if paused == self._paused:
            return
        if paused:
            self._accrue()
        else:
            self._t0 = time.monotonic()
        self._paused = paused
        self._pause_btn.setText("继续" if paused else "暂停")
        self._status.setText("已暂停" if paused else "")
        self._render_paused()
        self._tick()

    def elapsed_seconds(self) -> float:
        if self._paused or not self._timer.isActive():
            return self._accum
        return self._accum + max(0.0, time.monotonic() - self._t0)

    def move_to_corner(self, screen: QRect | None = None) -> None:
        """默认贴屏幕右下角，离边 24 px。"""
        scr = self.screen() or QGuiApplication.primaryScreen()
        area = screen or (scr.availableGeometry() if scr is not None else QRect(0, 0, 1920, 1080))
        self.move(area.right() - self.width() - 24, area.bottom() - self.height() - 24)

    # ---- 内部 ----
    def _accrue(self) -> None:
        if not self._paused and self._timer.isActive():
            self._accum += max(0.0, time.monotonic() - self._t0)

    def _tick(self) -> None:
        self._time.setText(_fmt(self.elapsed_seconds()))

    def _render_paused(self) -> None:
        color = self._c["muted"] if self._paused else "#e5484d"
        self._dot.setPixmap(icon("record", color, 12).pixmap(12, 12))

    def _on_pause(self) -> None:
        self.set_paused(not self._paused)
        self.pause_clicked.emit()

    def _on_stop(self) -> None:
        self._pause_btn.setEnabled(False)
        self._stop_btn.setEnabled(False)
        self._status.setText("保存中")
        self.stop_clicked.emit()

    # ---- 外观 / 拖动 ----
    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        bg = QColor(self._c["panel"])
        bg.setAlpha(238)
        p.setBrush(bg)
        p.setPen(QPen(QColor(self._c["border"]), 1))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1),
                          self._c["radius"], self._c["radius"])

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self._drag_from = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if self._drag_from is not None and ev.buttons() & Qt.LeftButton:
            self.move(ev.globalPosition().toPoint() - self._drag_from)

    def mouseReleaseEvent(self, _ev) -> None:  # noqa: N802
        self._drag_from = None


class RecordResultDialog(QDialog):
    """录制完成：预览首帧、填起止时间，裁剪 / 转 GIF / 打开目录。"""

    def __init__(self, video: str | Path, ffmpeg: str | None = None,
                 skin: str = "pixpin", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.video = Path(video)
        self.ffmpeg = ffmpeg or ""
        self.current_output: Path | None = None
        self._c = palette(skin)
        self._busy = False

        self.setWindowTitle("录制完成")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.resize(680, 340)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)

        body = QHBoxLayout()
        body.setSpacing(12)

        self.preview = QLabel("预览生成中…", self)
        self.preview.setFixedSize(340, 191)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet(
            f"border: 1px solid {self._c['border']}; border-radius: 6px;"
            f"color: {self._c['muted']};")
        body.addWidget(self.preview)

        info = QVBoxLayout()
        info.setSpacing(8)
        self._title = QLabel(self.video.name, self)
        f = QFont("Microsoft YaHei UI", 11, QFont.Bold)
        self._title.setFont(f)
        info.addWidget(self._title)
        self._meta = QLabel("", self)
        self._meta.setObjectName("Hint")
        info.addWidget(self._meta)

        path_row = QHBoxLayout()
        self.path_edit = QLineEdit(str(self.video), self)
        self.path_edit.setReadOnly(True)
        path_row.addWidget(self.path_edit, 1)
        btn_folder = QPushButton("打开目录", self)
        btn_folder.clicked.connect(self.open_folder)
        path_row.addWidget(btn_folder)
        info.addLayout(path_row)

        time_row = QHBoxLayout()
        time_row.addWidget(QLabel("开始", self))
        self.spin_start = QDoubleSpinBox(self)
        self.spin_start.setRange(0.0, 24 * 3600.0)
        self.spin_start.setDecimals(2)
        self.spin_start.setSingleStep(0.1)
        self.spin_start.setSuffix(" 秒")
        self.spin_start.setFixedWidth(96)
        time_row.addWidget(self.spin_start)
        time_row.addWidget(QLabel("结束", self))
        self.spin_end = QDoubleSpinBox(self)
        self.spin_end.setRange(0.0, 24 * 3600.0)
        self.spin_end.setDecimals(2)
        self.spin_end.setSingleStep(0.1)
        self.spin_end.setSuffix(" 秒")
        self.spin_end.setFixedWidth(96)
        time_row.addWidget(self.spin_end)
        time_row.addStretch(1)
        info.addLayout(time_row)
        info.addStretch(1)
        body.addLayout(info, 1)
        root.addLayout(body)

        self.status = QLabel("", self)
        self.status.setObjectName("Hint")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_gif = QPushButton("转 GIF", self)
        self.btn_gif.clicked.connect(self.make_gif)
        btns.addWidget(self.btn_gif)
        self.btn_trim = QPushButton("裁剪", self)
        self.btn_trim.setObjectName("Primary")
        self.btn_trim.clicked.connect(self.trim)
        btns.addWidget(self.btn_trim)
        btn_close = QPushButton("关闭", self)
        btn_close.clicked.connect(self.close)
        btns.addWidget(btn_close)
        root.addLayout(btns)

        try:
            self.duration = probe_duration(self.video, self.ffmpeg or None)
        except RecordError:
            self.duration = 0.0
        if self.duration > 0:
            self.spin_end.setRange(0.0, self.duration)
            self.spin_end.setValue(self.duration)
        size_text = _human_size(self.video)
        self._meta.setText(f"{size_text} · {self.duration:.2f} 秒"
                           if self.duration > 0 else size_text)
        QTimer.singleShot(0, self._load_preview)

    # ---- 动作 ----
    def trim(self) -> None:
        start, end = self.spin_start.value(), self.spin_end.value()
        if end <= start:
            self.status.setText("结束时间必须大于开始时间")
            return
        dst = self.video.with_name(f"{self.video.stem}_trim.mp4")
        self._start_job(lambda: trim_video(self.video, start, end, dst,
                                           ffmpeg=self.ffmpeg or None))

    def make_gif(self) -> None:
        dst = self.video.with_name(f"{self.video.stem}.gif")
        self._start_job(lambda: to_gif(self.video, dst, fps=12, width=640,
                                       ffmpeg=self.ffmpeg or None))

    def open_folder(self) -> None:
        target = self.current_output or self.video
        try:
            subprocess.Popen(f'explorer /select,"{target}"')
        except OSError:
            os.startfile(str(target.parent))  # noqa: S606 - Windows 桌面路径

    # ---- 内部 ----
    def _start_job(self, fn: Callable[[], object]) -> None:
        if self._busy:
            return
        self._set_busy(True, "处理中，请稍候…")
        job = _Job(fn)
        job.signals.done.connect(self._on_done)
        job.signals.fail.connect(self._on_fail)
        QThreadPool.globalInstance().start(job)

    def _on_done(self, out: object) -> None:
        p = Path(str(out))
        self.current_output = p
        self.status.setText(f"已生成 {p.name}（{_human_size(p)}）")
        self._set_busy(False)

    def _on_fail(self, msg: str) -> None:
        self.status.setText("失败：" + msg)
        self._set_busy(False)

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        self.btn_trim.setEnabled(not busy)
        self.btn_gif.setEnabled(not busy)
        if message:
            self.status.setText(message)

    def _load_preview(self) -> None:
        try:
            at = min(0.5, self.duration / 3) if self.duration > 0 else 0.0
            frame = extract_frame(self.video, at, 480, ffmpeg=self.ffmpeg or None)
            img = QImage(str(frame))
            if img.isNull():
                raise RecordError("首帧解码失败")
            pm = QPixmap.fromImage(img).scaled(self.preview.size(), Qt.KeepAspectRatio,
                                               Qt.SmoothTransformation)
            self.preview.setPixmap(pm)
        except (RecordError, OSError) as exc:
            self.preview.setText(f"（无预览：{exc}）")
