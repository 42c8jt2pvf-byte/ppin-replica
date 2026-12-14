"""配置读写：%APPDATA%/<app>/config.json，缺字段按默认补齐。"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path


def app_dir(app: str) -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / app
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class ApiConfig:
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "auto/deepseek-v4.1-flash"
    vision_model: str = "auto/deepseek-v4.1-flash"
    insecure: bool = False      # 自签/IP 证书网关时设 true
    timeout: int = 60


@dataclass
class Config:
    app: str = "PPin"
    skin: str = "neutral"           # neutral | pixpin
    hotkey_capture: str = "ctrl+alt+a"
    hotkey_pin: str = "ctrl+alt+p"
    hotkey_ocr: str = "ctrl+alt+o"
    hotkey_through: str = "ctrl+alt+t"
    ocr_lang: str = "zh-Hans"
    ocr_engine: str = "auto"        # windows | vlm | auto
    language: str = "zh"
    save_dir: str = ""
    pin_opacity: int = 100
    pin_shadow: bool = True
    auto_translate_ocr: bool = False
    translate_to: str = "zh"
    api: ApiConfig = field(default_factory=ApiConfig)
    ffmpeg: str = r"C:\DDDD\app\MediaElch\vendor\ffmpeg.exe"
    record_fps: int = 30

    # ---- 存取 ----
    @classmethod
    def load(cls, app: str) -> "Config":
        p = app_dir(app) / "config.json"
        cfg = cls(app=app)
        if p.exists():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = {}
            for k, v in raw.items():
                if k == "api" and isinstance(v, dict):
                    for ak, av in v.items():
                        if hasattr(cfg.api, ak):
                            setattr(cfg.api, ak, av)
                elif hasattr(cfg, k):
                    setattr(cfg, k, v)
        if not cfg.save_dir:
            pics = Path.home() / "Pictures" / app
            pics.mkdir(parents=True, exist_ok=True)
            cfg.save_dir = str(pics)
        return cfg

    def save(self) -> Path:
        p = app_dir(self.app) / "config.json"
        p.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        return p
