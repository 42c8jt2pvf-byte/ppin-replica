"""大模型接入：OpenAI 兼容 /chat/completions，文本与视觉共用一套配置。"""
from __future__ import annotations

import base64

import requests
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QImage

from .config import ApiConfig

OCR_PROMPT = (
    "你是 OCR 引擎。只输出图片中的文字，按原行顺序，保留换行；"
    "表格用制表符分列。不要解释、不要加代码块。"
)
TABLE_PROMPT = (
    "把图片里的表格转成 CSV：第一行不加表头，逗号分隔，单元格里有逗号就加引号。"
    "只输出 CSV，不要解释。"
)
FORMULA_PROMPT = (
    "把图片里的公式转成 LaTeX。只输出 LaTeX 代码，不要 $$、不要解释。"
)
DESCRIBE_PROMPT = "用中文简要说明这张图的内容，三句以内。"


def image_to_data_url(image: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    image.save(buf, "PNG")
    buf.close()
    b64 = base64.b64encode(bytes(ba)).decode("ascii")
    return f"data:image/png;base64,{b64}"


def chat(cfg: ApiConfig, messages: list[dict], model: str | None = None,
         timeout: int | None = None) -> str:
    if not cfg.base_url or not cfg.api_key:
        raise RuntimeError("未配置 API：设置里填 base_url / api_key / model")
    url = cfg.base_url.rstrip("/") + "/chat/completions"
    body = {"model": model or cfg.model, "temperature": 0.1, "messages": messages}
    r = requests.post(url, json=body, timeout=timeout or cfg.timeout,
                      verify=not getattr(cfg, "insecure", False),
                      headers={"Authorization": f"Bearer {cfg.api_key}"})
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    data = r.json()
    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError):
        raise RuntimeError(f"响应格式不认识: {str(data)[:200]}")


def vision_prompt(cfg: ApiConfig, image: QImage, prompt: str,
                  model: str | None = None) -> str:
    """把图片和指令一起发给视觉模型。"""
    model = model or cfg.vision_model or cfg.model
    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": image_to_data_url(image)}},
        ],
    }]
    return chat(cfg, messages, model=model)


def vision_ocr(cfg: ApiConfig, image: QImage, model: str | None = None) -> str:
    return vision_prompt(cfg, image, OCR_PROMPT, model)


def vision_table(cfg: ApiConfig, image: QImage) -> str:
    return vision_prompt(cfg, image, TABLE_PROMPT)


def vision_formula(cfg: ApiConfig, image: QImage) -> str:
    return vision_prompt(cfg, image, FORMULA_PROMPT)


def describe(cfg: ApiConfig, image: QImage) -> str:
    return vision_prompt(cfg, image, DESCRIBE_PROMPT)
