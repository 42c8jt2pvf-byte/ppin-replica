"""滚动截图：SendInput 滚轮推进 + numpy 纵向重叠拼接。

一轮的流程：抓一帧 → 光标压到区域中心 → 发滚轮（WHEEL_DELTA=-120 向下）→
等重绘稳定 → 再抓一帧 → 用「上一帧底部 / 新帧顶部」的重叠行数算出实际滚了多少像素，
切掉重复的行接上去。相邻两帧完全相同或重叠行数接近整帧，判定到底。
"""
from __future__ import annotations

import ctypes
import sys
import time
from typing import Final, Sequence

import numpy as np
from PySide6.QtCore import QCoreApplication, QRect, QThread, Qt
from PySide6.QtGui import QGuiApplication, QImage

from .capture import grab_region

WHEEL_DELTA: Final[int] = 120

_INPUT_MOUSE: Final[int] = 0
_MOUSEEVENTF_WHEEL: Final[int] = 0x0800

_OVERLAP_MIN: Final[int] = 40          # 重叠行搜索下限（标称带宽见 docstring）
_OVERLAP_MAX: Final[int] = 240         # 标称上限；实际按帧高自适应放宽，见 _find_overlap
_OVERLAP_TOL: Final[float] = 8.0       # 重叠区平均绝对差上限（0~255）
_PIXEL_CHANGE: Final[int] = 24         # 单像素判为"变了"的通道差阈值
_OVERLAP_CHANGED_MAX: Final[float] = 0.15   # 重叠区允许的变化像素比（光标闪烁等）
_SCROLLABLE_RATIO: Final[float] = 0.005     # 可滚动判定：差异像素比 > 0.5%
_MATCH_MARGIN_RATIO: Final[float] = 0.04    # 匹配时忽略右侧 4% 宽（滚动条每帧都在变）

_IS_WINDOWS: Final[bool] = sys.platform == "win32"


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _MOUSEINPUT(ctypes.Structure):
    """MOUSEINPUT：dx, dy, mouseData, dwFlags, time, dwExtraInfo。x64 下 sizeof=32。"""

    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT)]


class _INPUT(ctypes.Structure):
    """INPUT：type + 联合体。x64 下总长 40 字节，Win32 下 28 字节。"""

    _fields_ = [("type", ctypes.c_ulong), ("u", _INPUTUNION)]


_PTR_SIZE: Final[int] = ctypes.sizeof(ctypes.c_void_p)
_INPUT_SIZE: Final[int] = ctypes.sizeof(_INPUT)
_EXPECTED_INPUT_SIZE: Final[int] = 40 if _PTR_SIZE == 8 else 28

if _IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.SendInput.argtypes = (ctypes.c_uint, ctypes.POINTER(_INPUT), ctypes.c_int)
    _user32.SendInput.restype = ctypes.c_uint
    _user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
    _user32.SetCursorPos.restype = ctypes.c_int
    _user32.GetCursorPos.argtypes = (ctypes.POINTER(_POINT),)
    _user32.GetCursorPos.restype = ctypes.c_int
else:  # 非 Windows 只保证可 import，调用时才抛
    _user32 = None  # type: ignore[assignment]

# 最近一次 capture_scrolled / detect_scrollable 的诊断信息，给自检和状态栏用。
LAST_RUN: dict[str, object] = {}


def _require_win() -> None:
    if _user32 is None:
        raise RuntimeError("滚动截图依赖 Windows SendInput，当前平台不支持")


def _cursor_pos() -> tuple[int, int] | None:
    """当前光标物理坐标；取不到返回 None（此时不回写光标）。"""
    if _user32 is None:
        return None
    pt = _POINT()
    if not _user32.GetCursorPos(ctypes.byref(pt)):
        return None
    return int(pt.x), int(pt.y)


def _set_cursor(point: tuple[int, int]) -> None:
    if _user32 is None:
        return
    _user32.SetCursorPos(int(point[0]), int(point[1]))


def _physical_rect(rect: QRect) -> QRect:
    """Qt 逻辑坐标 → mss 物理像素坐标（按所在屏的 devicePixelRatio 缩放）。

    capture.grab_screen 走 mss，出来的是物理像素位图，Shot.dpr 恒为 1.0，
    所以进 grab_region 之前必须先把逻辑矩形换算过去；跨屏区域按中心点所在屏近似。
    """
    screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
    if screen is None:
        return QRect(rect)
    dpr = float(screen.devicePixelRatio())
    if abs(dpr - 1.0) < 1e-6:
        return QRect(rect)
    geo = screen.geometry()
    x = geo.x() + round((rect.x() - geo.x()) * dpr)
    y = geo.y() + round((rect.y() - geo.y()) * dpr)
    return QRect(x, y, max(1, round(rect.width() * dpr)), max(1, round(rect.height() * dpr)))


def _wheel_point(rect: QRect) -> tuple[int, int]:
    """滚轮落点：区域中心，换算成 SendInput 需要的物理像素坐标。"""
    phys = _physical_rect(rect)
    center = phys.center()
    return int(center.x()), int(center.y())


def _send_wheel(delta: int) -> None:
    """发一次滚轮事件；delta=-120 向下。"""
    _require_win()
    if _INPUT_SIZE != _EXPECTED_INPUT_SIZE:
        raise RuntimeError(f"INPUT 结构体长度 {_INPUT_SIZE} 与预期 {_EXPECTED_INPUT_SIZE} 不符，ABI 对不上")
    inp = _INPUT(
        type=_INPUT_MOUSE,
        u=_INPUTUNION(mi=_MOUSEINPUT(
            dx=0, dy=0,
            mouseData=ctypes.c_ulong(delta & 0xFFFFFFFF).value,
            dwFlags=_MOUSEEVENTF_WHEEL,
            time=0,
            dwExtraInfo=0,
        )),
    )
    sent = _user32.SendInput(1, ctypes.byref(inp), _INPUT_SIZE)  # type: ignore[union-attr]
    if sent != 1:
        raise RuntimeError(f"SendInput 失败，GetLastError={ctypes.get_last_error()}")


def _scroll(notches: int) -> None:
    """连发多格滚轮，逐格发而不是一次 -480，兼容只认单格的应用。"""
    for i in range(max(1, notches)):
        _send_wheel(-WHEEL_DELTA)
        if i + 1 < notches:
            _wait(15)


def _wait(ms: int) -> None:
    """等待期间顺手泵 Qt 事件：目标窗口在本进程里也能重绘，调用方 UI 不假死。

    只在主线程泵事件（Qt 规定 processEvents 只能在 GUI 线程调）。
    必须连用户输入一起派发：滚轮本身也是 user input，ExcludeUserInputEvents
    会把滚轮压进队列，目标控件在整段截屏里一步都不动。主线程调用时别让用户点中
    "再次截图" 之类的按钮，否则会重入。
    """
    app = QCoreApplication.instance()
    pump = app is not None and QThread.currentThread() == app.thread()
    deadline = time.perf_counter() + max(0, ms) / 1000.0
    while True:
        left = deadline - time.perf_counter()
        if left <= 0:
            return
        if pump:
            app.processEvents()
        time.sleep(min(0.01, left))


def _to_array(img: QImage) -> np.ndarray:
    """QImage → (h, w, 4) uint8（Format_RGB32，字节序 BGRA），强制拷出、脱离 QImage 内存。

    注意：ascontiguousarray 对已连续的切片不复制，返回的是 QImage 缓冲的视图，
    QImage 一被回收就是悬垂指针（实测表现为 access violation），所以这里必须 copy。
    """
    if img.isNull():
        raise RuntimeError("抓到的帧是空图")
    h, w = img.height(), img.width()
    stride = img.bytesPerLine()
    raw = np.frombuffer(img.constBits(), dtype=np.uint8, count=stride * h).reshape(h, stride)
    return np.array(raw[:, : w * 4], dtype=np.uint8, copy=True).reshape(h, w, 4)


def _to_qimage(arr: np.ndarray) -> QImage:
    """(h, w, 4) uint8 → QImage(Format_RGB32)，立即 copy 脱离 numpy 缓冲。"""
    if arr.ndim != 3 or arr.shape[2] != 4:
        raise RuntimeError(f"内部错误：拼接结果形状 {arr.shape} 不是 4 通道")
    arr = np.ascontiguousarray(arr)
    h, w = arr.shape[:2]
    return QImage(arr.tobytes(), w, h, w * 4, QImage.Format_RGB32).copy()


def _grab_frame(rect: QRect) -> tuple[np.ndarray, float]:
    """抓一帧，返回 (BGRA 数组, 图宽/rect 宽)。

    现在 capture.grab_screen 出的是 mss 物理像素位图、Shot.dpr 恒为 1.0，
    所以先 phys = _physical_rect(rect) 再进 grab_region，返回图尺寸 == phys 尺寸。
    若以后 capture 层补上 dpr、改按逻辑坐标返回，这里自动退回传 rect，比例变 1.0，
    最终缩放那一步自然变成空操作，本模块不用改。
    """
    phys = _physical_rect(rect)
    img = grab_region(phys)
    if img.isNull() or img.width() <= 0 or img.height() <= 0:
        raise RuntimeError(f"抓取失败：区域 {phys.x()},{phys.y()} {phys.width()}x{phys.height()} 不在屏幕内")
    if img.size() != phys.size():
        if img.size() == rect.size():
            phys = QRect(rect)          # capture 层已按逻辑坐标工作
        else:
            raise RuntimeError(
                f"抓取区域越界：期望 {phys.width()}x{phys.height()}，实得 {img.width()}x{img.height()}")
    img = img.convertToFormat(QImage.Format_RGB32)
    return _to_array(img), img.width() / max(1, rect.width())


def _changed_ratio(a: np.ndarray, b: np.ndarray, threshold: int = _PIXEL_CHANGE) -> float:
    """两帧变化像素比；尺寸不一致直接算全变。"""
    if a.shape != b.shape:
        return 1.0
    diff = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2)
    return float((diff > threshold).mean())


def _grab_stable(rect: QRect, settle_ms: int, retries: int = 4) -> tuple[np.ndarray, float]:
    """等 settle_ms 后连抓两帧，还在动（惯性滚动/动画）就再等，最多 retries 轮。"""
    _wait(settle_ms)
    prev, scale = _grab_frame(rect)
    for _ in range(retries):
        _wait(90)
        cur, scale = _grab_frame(rect)
        if _changed_ratio(prev, cur) < 0.02:
            return cur, scale
        prev = cur
    return prev, scale


def _pixel_diff(a: np.ndarray, b: np.ndarray, stride: int = 1) -> tuple[float, float]:
    """重叠区的（平均绝对差, 变化像素比）；stride>1 抽取采样，用于粗判。"""
    if stride > 1:
        a = a[::stride, ::stride]
        b = b[::stride, ::stride]
    # 右侧滚动条每帧都在动，参与比较会把"完全对齐"顶到 2~4，剪掉再比
    keep = max(8, a.shape[1] - max(6, int(a.shape[1] * _MATCH_MARGIN_RATIO)))
    diff = np.abs(a[:, :keep, :3].astype(np.int16) - b[:, :keep, :3].astype(np.int16))
    return float(diff.mean()), float((diff.max(axis=2) > _PIXEL_CHANGE).mean())


def _find_overlap(prev: np.ndarray, cur: np.ndarray,
                  lo: int = _OVERLAP_MIN, hi: int | None = None) -> tuple[int, float]:
    """prev 底部与 cur 顶部的重叠行数，0 表示没找到。

    标称带宽 40~240 行，但滚一格往往只移动 200 多像素，重叠会超过 240；
   三级：8 抽 1 粗扫全部候选 → 前 20 名 2 抽 1 复核 → 前 6 名全分辨率确认。
    不能只按行均值/方差粗筛：文本行高是固定的，行统计量天然以行高为周期，
    真实重叠会被 28 行一档的周期别名挤掉（实测检出 217，真值 245）。
    """
    if prev.size == 0 or cur.size == 0:
        return 0, float("inf")
    hp, hc = prev.shape[0], cur.shape[0]
    # 上限要摸到整帧：滚不动时（只有光标在闪）重叠就等于帧高，那一档必须可测
    top = min(hp, hc) if hi is None else min(hi, hp, hc)
    bottom = max(8, min(lo, top))
    if top < bottom:
        return 0, float("inf")
    prev_rgb = prev[:, :, :3].astype(np.int16)
    cur_rgb = cur[:, :, :3].astype(np.int16)
    keep = max(8, cur_rgb.shape[1] - max(6, int(cur_rgb.shape[1] * _MATCH_MARGIN_RATIO)))

    coarse: list[tuple[float, int]] = []
    for overlap in range(bottom, top + 1):
        a = prev_rgb[hp - overlap::8, ::8, :keep]
        b = cur_rgb[0:overlap:8, ::8, :keep]
        rows = min(a.shape[0], b.shape[0])
        if rows < 2:
            continue
        coarse.append((float(np.abs(a[:rows] - b[:rows]).mean()), overlap))
    if not coarse:
        return 0, float("inf")
    coarse.sort(key=lambda item: item[0])

    fine = [(_pixel_diff(prev[hp - h:], cur[:h], 2)[0], h) for _, h in coarse[:20]]
    fine.sort(key=lambda item: item[0])
    best: tuple[float, int] | None = None
    for mean2, overlap in fine[:6]:
        if mean2 > _OVERLAP_TOL * 1.6:
            break
        mean, changed = _pixel_diff(prev[hp - overlap:], cur[:overlap])
        if mean > _OVERLAP_TOL or changed > _OVERLAP_CHANGED_MAX:
            continue
        # 平均差最小者胜；打平时取更大的重叠（版面重复时少拼错行）
        if best is None or mean < best[0] - 0.25 or (abs(mean - best[0]) <= 0.25 and overlap > best[1]):
            best = (mean, overlap)
    if best is None:
        return 0, coarse[0][0]
    return best[1], best[0]


def _append_frame(blocks: list[np.ndarray], prev: np.ndarray, cur: np.ndarray) -> int:
    """按重叠把 cur 接到 blocks 末尾，返回重叠行数；-1 表示画面没动（到底，不接）。"""
    overlap, _ = _find_overlap(prev, cur)
    if overlap and prev.shape[0] - overlap <= 2:
        return -1
    blocks.append(cur[overlap:] if overlap else cur)
    return overlap


def stitch_frames(images: Sequence[QImage]) -> QImage:
    """把同一区域逐屏截下的帧按重叠拼成一张长图（不发输入、不滚屏）。"""
    if not images:
        raise RuntimeError("没有可拼接的帧")
    arrays = [_to_array(img.convertToFormat(QImage.Format_RGB32)) for img in images]
    blocks: list[np.ndarray] = [arrays[0]]
    for prev, cur in zip(arrays, arrays[1:]):
        if prev.shape != cur.shape:
            raise RuntimeError("帧尺寸不一致，无法按重叠拼接")
        _append_frame(blocks, prev, cur)
    return _to_qimage(np.vstack(blocks) if len(blocks) > 1 else blocks[0])


def capture_scrolled(rect: QRect, max_frames: int = 60, settle_ms: int = 220, *,
                     notches: int = 0, native: bool = False) -> QImage:
    """滚动截长图：滚轮逐屏向下，重叠拼接，返回 rect 宽的 QImage。

    rect       Qt 逻辑坐标区域；
    max_frames 最多抓多少帧（含首帧），到上限即停；
    settle_ms  每格滚轮后等重绘的时间；
    notches    每步滚几格，0=按首屏实际位移自动取 1~4；
    native     True 返回物理像素长图（高 DPI 下更清晰），宽度不再是 rect.width()。
    """
    if rect.width() < 8 or rect.height() < 8:
        raise RuntimeError(f"滚动区域太小：{rect.width()}x{rect.height()}")
    if max_frames < 2:
        raise RuntimeError("max_frames 至少 2 帧")
    _require_win()

    point = _wheel_point(rect)
    saved_cursor = _cursor_pos()
    blocks: list[np.ndarray] = []
    overlaps: list[int] = []
    stop = "max_frames"
    per_scroll = max(1, notches)
    auto_notch = notches <= 0
    scale = 1.0
    prev_raw = b""
    prev_frame: np.ndarray | None = None
    try:
        _set_cursor(point)
        _wait(30)
        # 首帧也走稳定抓取：窗口刚显示/刚选区时第一张常常是半张没画完的
        first, scale = _grab_stable(rect, settle_ms)
        blocks.append(first)
        prev_raw = first.tobytes()
        prev_frame = first

        for _ in range(max_frames - 1):
            _set_cursor(point)
            _scroll(per_scroll)
            cur, scale = _grab_stable(rect, settle_ms)
            if cur.shape != first.shape:
                stop = "size_changed"
                break
            if cur.tobytes() == prev_raw:
                stop = "identical"
                break
            moved = _append_frame(blocks, prev_frame, cur)
            overlaps.append(max(0, moved))
            if moved < 0:
                stop = "no_movement"
                break
            if moved > 0 and auto_notch:
                step = cur.shape[0] - moved
                # 带迟滞地加/减格数：直接按目标步长四舍五入会在 1 格/3 格之间来回跳
                if step < cur.shape[0] * 0.35 and per_scroll < 4:
                    per_scroll += 1
                elif step > cur.shape[0] * 0.85 and per_scroll > 1:
                    per_scroll -= 1
            prev_raw = cur.tobytes()
            prev_frame = cur
    finally:
        if saved_cursor is not None:
            _set_cursor(saved_cursor)

    if not blocks:
        raise RuntimeError("一帧都没抓到")
    merged = np.vstack(blocks) if len(blocks) > 1 else blocks[0]
    image = _to_qimage(merged)
    if not native and abs(scale - 1.0) > 1e-6:
        image = image.scaled(
            rect.width(),
            max(1, round(merged.shape[0] * rect.width() / merged.shape[1])),
            Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    LAST_RUN.update({
        "frames": len(blocks),
        "stop": stop,
        "overlaps": overlaps,
        "native_height": int(merged.shape[0]),
        "out_width": image.width(),
        "out_height": image.height(),
        "scale": scale,
        "notches": per_scroll,
    })
    return image


def detect_scrollable(rect: QRect, *, settle_ms: int = 220,
                      threshold: float = _SCROLLABLE_RATIO, restore: bool = True) -> bool:
    """连续两帧差异像素比 > 0.5% 视为可滚动；restore=True 测完把内容滚回原位。"""
    if rect.width() < 8 or rect.height() < 8:
        raise RuntimeError(f"区域太小：{rect.width()}x{rect.height()}")
    _require_win()
    point = _wheel_point(rect)
    saved_cursor = _cursor_pos()
    try:
        _set_cursor(point)
        _wait(30)
        before, _ = _grab_stable(rect, 0)
        _send_wheel(-WHEEL_DELTA)
        after, _ = _grab_stable(rect, settle_ms)
        if restore:
            _send_wheel(WHEEL_DELTA)
        ratio = _changed_ratio(before, after)
    finally:
        if saved_cursor is not None:
            _set_cursor(saved_cursor)
    LAST_RUN["detect_ratio"] = ratio
    return ratio > threshold


__all__ = ["capture_scrolled", "detect_scrollable", "stitch_frames", "LAST_RUN", "WHEEL_DELTA"]
