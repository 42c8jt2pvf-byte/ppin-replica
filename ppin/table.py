"""表格识别：把截图里的词框按 y 聚类成行、按 x 空隙切列，还原成 CSV / Markdown。

只用 Windows 自带 OCR（winsdk 投影），不引入外部模型；坐标一律是传入图像的像素坐标。
Windows OCR 常把同一行的若干个词各自报成一条 line，所以行归属不能信 line 字段，
必须自己按词框中心 y 聚类 —— 这也是下面 _cluster_rows 存在的原因。
"""
from __future__ import annotations

import csv
import io
import re
import statistics
import time
from dataclasses import dataclass
from typing import Any, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter

try:  # winsdk 是运行时依赖：没装时本模块照样能 import，真正调用时才报错
    from winsdk.windows.globalization import Language
    from winsdk.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winsdk.windows.media.ocr import OcrEngine
    from winsdk.windows.security.cryptography import CryptographicBuffer

    _IMPORT_ERROR: str | None = None
except Exception as _exc:  # pragma: no cover - 取决于本机装没装 winsdk
    Language = None  # type: ignore[assignment]
    BitmapAlphaMode = BitmapPixelFormat = SoftwareBitmap = None  # type: ignore[assignment]
    OcrEngine = None  # type: ignore[assignment]
    CryptographicBuffer = None  # type: ignore[assignment]
    _IMPORT_ERROR = f"{type(_exc).__name__}: {_exc}"

DEFAULT_LANG = "zh-Hans"
ROW_TOL = 0.6  # 行聚类阈值 = 行高中位数 * ROW_TOL
COL_TOL = 1.0  # 列切分阈值 = 行高中位数 * COL_TOL
_UPSCALE_MAX_DIM = 1500  # 小图先放大 2 倍再喂 OCR：实测孤立小字召回 6/9 -> 9/9
_OCR_TIMEOUT_S = 20.0

_CJK_RE = re.compile(r"[\u3000-\u9fff\uff00-\uffef\u3040-\u30ff\uac00-\ud7af]")


@dataclass(frozen=True, slots=True)
class Word:
    """一个 OCR 词框。x/y 是左上角像素坐标，w/h 是宽高，line 是 OCR 自带的行号。"""

    text: str
    x: float
    y: float
    w: float
    h: float
    line: int

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    @property
    def right(self) -> float:
        return self.x + self.w


# --------------------------------------------------------------------------- OCR


def _match_language(lang: str) -> Any:
    """把 'zh-Hans' 这类短标签匹配到系统已装的识别语言（本机是 zh-Hans-CN）。"""
    wanted = lang.strip().lower()
    try:
        available = list(OcrEngine.available_recognizer_languages)
    except Exception:  # pragma: no cover - 系统 OCR 服务异常
        return None
    for item in available:
        tag = (item.language_tag or "").lower()
        if not tag:
            continue
        if tag == wanted or tag.startswith(wanted + "-") or wanted.startswith(tag.split("-")[0] + "-"):
            return item
    return None


def _create_engine(lang: str) -> Any:
    if OcrEngine is None:
        raise RuntimeError(f"winsdk 不可用（{_IMPORT_ERROR}），无法做表格识别")
    engine = None
    matched = _match_language(lang)
    if matched is not None:
        engine = OcrEngine.try_create_from_language(matched)
    if engine is None:
        try:
            engine = OcrEngine.try_create_from_language(Language(lang))
        except Exception:
            engine = None
    if engine is None:
        engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise RuntimeError(f"系统没有可用的 OCR 语言包（请求 {lang}）")
    return engine


def _to_software_bitmap(image: QImage) -> tuple[Any, float]:
    """QImage -> SoftwareBitmap，返回 (位图, 缩放系数)。词框坐标要除以缩放系数。"""
    if image.isNull():
        raise ValueError("输入图像为空")
    src = image
    if src.hasAlphaChannel():  # 透明底先压到白底，否则 OCR 会把全透明当黑
        canvas = QImage(src.size(), QImage.Format.Format_RGB32)
        canvas.fill(Qt.GlobalColor.white)
        painter = QPainter(canvas)
        painter.drawImage(0, 0, src)
        painter.end()
        src = canvas

    max_dim = int(getattr(OcrEngine, "max_image_dimension", 10000) or 10000)
    width, height = src.width(), src.height()
    scale = 1.0
    if max(width, height) > max_dim:  # 超大图必须缩，否则引擎直接拒绝
        scale = max_dim / max(width, height)
    elif max(width, height) <= _UPSCALE_MAX_DIM:
        scale = 2.0
    if scale != 1.0:
        src = src.scaled(
            max(1, round(width * scale)),
            max(1, round(height * scale)),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    flat = src.convertToFormat(QImage.Format.Format_RGB32)
    raw = bytes(flat.constBits())
    stride = flat.bytesPerLine()
    row_bytes = flat.width() * 4
    if stride != row_bytes:  # 防御：某些平台扫描线有填充
        raw = b"".join(raw[y * stride : y * stride + row_bytes] for y in range(flat.height()))
    buffer = CryptographicBuffer.create_from_byte_array(raw)
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        buffer,
        BitmapPixelFormat.BGRA8,
        flat.width(),
        flat.height(),
        BitmapAlphaMode.IGNORE,
    )
    return bitmap, scale


def _recognize(engine: Any, bitmap: Any) -> Any:
    """轮询 IAsyncOperation 的状态，避免在 Qt 线程里再起 asyncio 事件循环。"""
    op = engine.recognize_async(bitmap)
    deadline = time.monotonic() + _OCR_TIMEOUT_S
    while int(op.status) == 0:  # AsyncStatus.Started
        if time.monotonic() > deadline:
            raise TimeoutError(f"OCR 超过 {_OCR_TIMEOUT_S:.0f}s 未返回")
        time.sleep(0.005)
    if int(op.status) != 1:  # AsyncStatus.Completed
        raise RuntimeError(f"OCR 失败：status={int(op.status)} error={int(op.error_code)}")
    return op.get_results()


def ocr_words(image: QImage, lang: str = DEFAULT_LANG) -> list[Word]:
    """识别整张图，返回带像素包围盒的词列表（按 OCR 给的顺序）。"""
    engine = _create_engine(lang)
    bitmap, scale = _to_software_bitmap(image)
    result = _recognize(engine, bitmap)
    inv = 1.0 / scale
    words: list[Word] = []
    for line_idx, line in enumerate(result.lines):
        for word in line.words:
            text = (word.text or "").strip()
            if not text:
                continue
            rect = word.bounding_rect
            words.append(
                Word(
                    text=text,
                    x=rect.x * inv,
                    y=rect.y * inv,
                    w=rect.width * inv,
                    h=rect.height * inv,
                    line=line_idx,
                )
            )
    return words


# ---------------------------------------------------------------------- 版面还原


def _median_height(words: Sequence[Word]) -> float:
    heights = sorted(w.h for w in words if w.h > 0)
    if not heights:
        return 12.0
    return float(statistics.median(heights))


def _cluster_rows(words: Sequence[Word], row_tol: float) -> list[list[Word]]:
    """按词框中心 y 聚类成行，阈值 = 行高中位数 * row_tol；均值跟着行走，避免逐行漂移。"""
    threshold = max(2.0, _median_height(words) * max(row_tol, 0.05))
    rows: list[list[Word]] = []
    center = 0.0
    for word in sorted(words, key=lambda w: (w.cy, w.x)):
        if rows and abs(word.cy - center) <= threshold:
            rows[-1].append(word)
            center = sum(item.cy for item in rows[-1]) / len(rows[-1])
        else:
            rows.append([word])
            center = word.cy
    return rows


def _join_text(parts: Sequence[str]) -> str:
    """汉字之间不加空格（OCR 本来就爱在汉字间塞空格），其余按空格拼。"""
    out = ""
    for part in parts:
        if not out:
            out = part
        elif _CJK_RE.match(out[-1]) and _CJK_RE.match(part[0]):
            out += part
        else:
            out += " " + part
    return out


def _row_cells(row: Sequence[Word], sep: float) -> list[tuple[float, float, str]]:
    """行内按 x 排序，词间距 >= sep 就切新列，返回 (x0, x1, 文本)。"""
    ordered = sorted(row, key=lambda w: w.x)
    groups: list[list[Word]] = [[ordered[0]]]
    for prev, cur in zip(ordered, ordered[1:]):
        if cur.x - prev.right >= sep:
            groups.append([cur])
        else:
            groups[-1].append(cur)
    return [
        (min(w.x for w in g), max(w.right for w in g), _join_text([w.text for w in g]))
        for g in groups
    ]


def _column_bands(spans: Sequence[tuple[float, float]], slack: float) -> list[tuple[float, float]]:
    """把所有单元格的 x 区间并成列带：跨行同一列的框会重叠或挨得很近。"""
    bands: list[list[float]] = []
    for x0, x1 in sorted(spans):
        if bands and x0 <= bands[-1][1] + slack:
            bands[-1][1] = max(bands[-1][1], x1)
        else:
            bands.append([x0, x1])
    return [(a, b) for a, b in bands]


def _band_index(bands: Sequence[tuple[float, float]], x0: float, x1: float) -> int:
    """优先按重叠面积归列；完全不重叠时按中心距离取最近。"""
    best, best_overlap = 0, -1.0
    for idx, (a, b) in enumerate(bands):
        overlap = min(b, x1) - max(a, x0)
        if overlap > best_overlap:
            best, best_overlap = idx, overlap
    if best_overlap <= 0.0:
        center = (x0 + x1) / 2.0
        best = min(range(len(bands)), key=lambda i: abs((bands[i][0] + bands[i][1]) / 2.0 - center))
    return best


def table_grid(
    image: QImage,
    lang: str = DEFAULT_LANG,
    row_tol: float = ROW_TOL,
    col_tol: float = COL_TOL,
) -> list[list[str]]:
    """把图还原成二维字符串表；识别不到任何文字时返回 []。"""
    words = ocr_words(image, lang)
    if not words:
        return []
    rows = _cluster_rows(words, row_tol)
    sep = max(4.0, _median_height(words) * max(col_tol, 0.05))
    cells: list[tuple[int, float, float, str]] = []
    for row_idx, row in enumerate(rows):
        for x0, x1, text in _row_cells(row, sep):
            cells.append((row_idx, x0, x1, text))
    bands = _column_bands([(x0, x1) for _, x0, x1, _ in cells], slack=max(2.0, sep * 0.35))
    grid = [["" for _ in bands] for _ in rows]
    for row_idx, x0, x1, text in cells:
        col = _band_index(bands, x0, x1)
        existing = grid[row_idx][col]
        grid[row_idx][col] = f"{existing} {text}".strip() if existing else text
    return grid


def _padded(grid: Sequence[Sequence[str]]) -> list[list[str]]:
    width = max((len(row) for row in grid), default=0)
    return [list(row) + [""] * (width - len(row)) for row in grid]


def table_to_csv(
    image: QImage,
    lang: str = DEFAULT_LANG,
    row_tol: float = ROW_TOL,
    col_tol: float = COL_TOL,
) -> str:
    """按 RFC4180 输出 CSV（CRLF、双引号转义），不带表头；识别不到时返回空串。"""
    grid = table_grid(image, lang, row_tol, col_tol)
    if not grid:
        return ""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerows(_padded(grid))
    return buffer.getvalue()


def table_to_markdown(
    image: QImage,
    lang: str = DEFAULT_LANG,
    row_tol: float = ROW_TOL,
    col_tol: float = COL_TOL,
) -> str:
    """同样的行列结构输出 Markdown 表格，首行当表头；识别不到时返回空串。"""
    grid = table_grid(image, lang, row_tol, col_tol)
    if not grid:
        return ""
    rows = _padded(grid)
    width = len(rows[0])
    if width == 0:
        return ""

    def cell(text: str) -> str:
        return text.replace("|", r"\|").replace("\n", "<br>")

    lines = [
        "| " + " | ".join(cell(c) for c in rows[0]) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]
    lines.extend("| " + " | ".join(cell(c) for c in row) + " |" for row in rows[1:])
    return "\n".join(lines)

def table_auto(image, cfg) -> str:
    """按 cfg.ocr_engine 选引擎：windows 走词框聚类，vlm 直接让模型出 CSV，auto 先本地再回退。"""
    engine = (getattr(cfg, "ocr_engine", "auto") or "auto").lower()
    if engine == "vlm":
        from .ai import vision_table
        return vision_table(cfg.api, image)
    try:
        return table_to_csv(image, getattr(cfg, "ocr_lang", DEFAULT_LANG))
    except Exception:
        if engine == "windows":
            raise
        from .ai import vision_table
        return vision_table(cfg.api, image)
