"""界面文案表：zh / en 两套词条，``tr(key, lang)`` 取词。

约定：
- 键名用 ``分组.名称``，与 ``settings_ui.py`` 的设置页、托盘菜单一一对应；
- 目标语言缺词时先回退默认语言（zh），再回退键名本身，界面上不会出现空串；
- 词条里可以带 ``{name}`` 占位，``tr("tray.hotkey_taken", "en", keys="Ctrl+A")`` 直接格式化，
  格式化失败时返回未格式化的原文，不抛异常。
"""
from __future__ import annotations

from typing import Final

DEFAULT_LANG: Final[str] = "zh"

#: 语言代码 -> 下拉框显示名（用各语言自己的写法，不翻译）
LANGS: Final[dict[str, str]] = {"zh": "简体中文", "en": "English"}

DICT: Final[dict[str, dict[str, str]]] = {
    "zh": {
        # ---- 设置页：外观 ----
        "settings.title": "设置",
        "settings.group_appearance": "外观",
        "settings.language": "界面语言",
        "settings.theme": "主题",
        "settings.theme_neutral": "中性（开源版）",
        "settings.theme_pixpin": "PixPin（深色橙）",
        "settings.autostart": "开机自启",
        "settings.autostart_hint": "写入 HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run 的 PPinReplica 值",
        "settings.autostart_fail": "开机自启写入失败：注册表被拒绝",
        # ---- 设置页：热键 ----
        "settings.group_hotkey": "热键",
        "settings.hotkey_capture": "截图",
        "settings.hotkey_pin": "贴图（剪贴板）",
        "settings.hotkey_ocr": "取字",
        "settings.hotkey_hint": "点击输入框后直接按组合键，Esc 或 Delete 清空",
        # ---- 设置页：常规 ----
        "settings.group_general": "常规",
        "settings.ocr_lang": "OCR 语言",
        "settings.save_dir": "保存目录",
        "settings.browse": "选择…",
        "settings.opacity": "贴图不透明度",
        "settings.auto_translate": "取字后自动翻译（专业版）",
        # ---- 设置页：API ----
        "settings.group_api": "API",
        "settings.base_url": "API 地址",
        "settings.api_key": "API Key",
        "settings.model": "模型",
        "settings.test": "测试",
        "settings.test_running": "测试中…",
        "settings.test_ok": "连通 {code}",
        "settings.test_fail": "HTTP {code}",
        "settings.test_timeout": "超时（2 秒）",
        "settings.test_error": "失败：{msg}",
        # ---- 底部按钮 ----
        "settings.save": "保存",
        "settings.cancel": "取消",
        # ---- 托盘菜单 ----
        "tray.capture": "截图",
        "tray.pin": "贴图（剪贴板）",
        "tray.ocr": "取字",
        "tray.record": "录屏",
        "tray.record_stop": "停止录屏",
        "tray.settings": "设置…",
        "tray.quit": "退出",
        "tray.hotkey_taken": "热键被占用：{keys}",
    },
    "en": {
        "settings.title": "Settings",
        "settings.group_appearance": "Appearance",
        "settings.language": "Language",
        "settings.theme": "Theme",
        "settings.theme_neutral": "Neutral (OSS)",
        "settings.theme_pixpin": "PixPin (dark orange)",
        "settings.autostart": "Launch at login",
        "settings.autostart_hint": "Writes the PPinReplica value under HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run",
        "settings.autostart_fail": "Autostart write failed: registry denied",
        "settings.group_hotkey": "Hotkeys",
        "settings.hotkey_capture": "Capture",
        "settings.hotkey_pin": "Pin clipboard",
        "settings.hotkey_ocr": "Grab text",
        "settings.hotkey_hint": "Click a box, then press the combo; Esc or Delete clears it",
        "settings.group_general": "General",
        "settings.ocr_lang": "OCR language",
        "settings.save_dir": "Save folder",
        "settings.browse": "Browse…",
        "settings.opacity": "Pin opacity",
        "settings.auto_translate": "Translate after OCR (Pro)",
        "settings.group_api": "API",
        "settings.base_url": "Base URL",
        "settings.api_key": "API key",
        "settings.model": "Model",
        "settings.test": "Test",
        "settings.test_running": "Testing…",
        "settings.test_ok": "Reachable {code}",
        "settings.test_fail": "HTTP {code}",
        "settings.test_timeout": "Timeout (2 s)",
        "settings.test_error": "Failed: {msg}",
        "settings.save": "Save",
        "settings.cancel": "Cancel",
        "tray.capture": "Capture",
        "tray.pin": "Pin clipboard",
        "tray.ocr": "Grab text",
        "tray.record": "Record screen",
        "tray.record_stop": "Stop recording",
        "tray.settings": "Settings…",
        "tray.quit": "Quit",
        "tray.hotkey_taken": "Hotkeys in use: {keys}",
    },
}

#: 旧代码里的写法（Config.ocr_lang 等）直接当语言参数传进来也能认
_ALIASES: Final[dict[str, str]] = {
    "zh-hans": "zh",
    "zh-hant": "zh",
    "zh-cn": "zh",
    "zh-tw": "zh",
    "chs": "zh",
    "chinese": "zh",
    "en-us": "en",
    "en-gb": "en",
    "eng": "en",
    "english": "en",
}


def normalize_lang(lang: str | None) -> str:
    """把 ``zh-Hans`` / ``zh_CN`` / ``en-US`` 之类归一化成 DICT 的键。"""
    if not lang:
        return DEFAULT_LANG
    low = lang.strip().lower().replace("_", "-")
    if low in DICT:
        return low
    if low in _ALIASES:
        return _ALIASES[low]
    head = low.split("-")[0]
    if head in DICT:
        return head
    return DEFAULT_LANG


def tr(key: str, lang: str = DEFAULT_LANG, **fmt: object) -> str:
    """取一条文案。目标语言缺词回退默认语言，再缺就返回键名本身。"""
    code = normalize_lang(lang)
    text = DICT.get(code, {}).get(key)
    if text is None:
        text = DICT[DEFAULT_LANG].get(key)
    if text is None:
        return key
    if not fmt:
        return text
    try:
        return text.format(**fmt)
    except (KeyError, IndexError, ValueError):
        return text


def keys() -> list[str]:
    """全部已知键（以 zh 为准，按字母序）。"""
    return sorted(DICT[DEFAULT_LANG])


def missing_keys(lang: str) -> list[str]:
    """该语言还没翻的键，方便对账；正常应为空。"""
    code = normalize_lang(lang)
    table = DICT.get(code, {})
    return [k for k in keys() if not table.get(k)]
