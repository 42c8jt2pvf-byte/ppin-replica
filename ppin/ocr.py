"""Windows 自带 OCR（Windows.Media.Ocr）。无模型、无网络，中文 40-60 ms 量级。"""
from __future__ import annotations

import asyncio
import re
import tempfile
from pathlib import Path

from PySide6.QtGui import QImage

_CJK = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]")
_SPACE_BETWEEN_CJK = re.compile(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])")


def _clean(text: str) -> str:
    """Windows OCR 会在汉字之间塞空格，按行清理。"""
    lines = []
    for raw in text.splitlines():
        line = _SPACE_BETWEEN_CJK.sub("", raw).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _engine(lang: str):
    from winsdk.windows.globalization import Language
    from winsdk.windows.media.ocr import OcrEngine

    try:
        eng = OcrEngine.try_create_from_language(Language(lang))
    except Exception:
        eng = None
    return eng or OcrEngine.try_create_from_user_profile_languages()


async def _recognize(path: str, lang: str) -> str:
    from winsdk.windows.graphics.imaging import BitmapDecoder
    from winsdk.windows.storage import FileAccessMode, StorageFile

    eng = _engine(lang)
    if eng is None:
        raise RuntimeError("系统没有可用的 OCR 语言包")
    file = await StorageFile.get_file_from_path_async(path)
    stream = await file.open_async(FileAccessMode.READ)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await eng.recognize_async(bitmap)
    return _clean(result.text if not result.lines else "\n".join(l.text for l in result.lines))


def ocr_image(image: QImage, lang: str = "zh-Hans") -> str:
    tmp = Path(tempfile.gettempdir()) / "ppin_ocr.png"
    if not image.save(str(tmp), "PNG"):
        raise RuntimeError("截图写入临时文件失败")
    try:
        return asyncio.run(_recognize(str(tmp), lang))
    finally:
        tmp.unlink(missing_ok=True)


def windows_available() -> bool:
    try:
        import winsdk.windows.media.ocr  # noqa: F401
        return True
    except Exception:
        return False


def ocr_auto(image: QImage, cfg) -> tuple[str, str]:
    """按 cfg.ocr_engine 选择引擎，返回 (文本, 实际引擎)。auto 先本地后大模型。"""
    engine = (getattr(cfg, "ocr_engine", "auto") or "auto").lower()
    if engine == "windows":
        return ocr_image(image, cfg.ocr_lang), "windows"
    if engine == "vlm":
        from .ai import vision_ocr
        return vision_ocr(cfg.api, image), "vlm"
    try:
        return ocr_image(image, cfg.ocr_lang), "windows"
    except Exception as exc:  # noqa: BLE001
        from .ai import vision_ocr
        try:
            return vision_ocr(cfg.api, image), "vlm"
        except Exception as exc2:  # noqa: BLE001
            raise RuntimeError(f"Windows OCR 失败（{exc}）；大模型也失败（{exc2}）")
