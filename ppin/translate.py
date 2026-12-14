"""翻译：OpenAI 兼容的 /chat/completions，任意网关都能接。"""
from __future__ import annotations

import requests

from .config import ApiConfig

PROMPT = (
    "你是翻译引擎。把用户给的文本翻译成{target}，只输出译文，保留换行与标点，"
    "不要解释、不要加引号。若原文已是目标语言，原样输出。"
)
LANG_NAMES = {"zh": "简体中文", "en": "English", "ja": "日本語", "ko": "한국어"}


def translate_text(text: str, cfg: ApiConfig, target: str = "zh") -> str:
    text = (text or "").strip()
    if not text:
        return ""
    if not cfg.base_url or not cfg.api_key:
        raise RuntimeError("未配置 API：设置里填 base_url / api_key / model")
    url = cfg.base_url.rstrip("/") + "/chat/completions"
    body = {
        "model": cfg.model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": PROMPT.format(target=LANG_NAMES.get(target, target))},
            {"role": "user", "content": text},
        ],
    }
    r = requests.post(url, json=body, timeout=cfg.timeout,
                      verify=not getattr(cfg, "insecure", False),
                      headers={"Authorization": f"Bearer {cfg.api_key}"})
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    data = r.json()
    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError):
        raise RuntimeError(f"响应格式不认识: {str(data)[:200]}")
