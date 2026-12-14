"""ppin - 截图 / 标注 / 贴图 / 取字 / 翻译 引擎。

两个发行版共用这个包：
  - pixpin-clone-oss（GPL-3.0-or-later）：中性皮肤，固定提供方
  - pixpin-clone-pro（闭源）：PixPin 风格皮肤，自定义 API、自动翻译、贴图历史

差异只放在 branding.py 与 pro_extras.py，其余代码逐字一致。
"""
__version__ = "0.1.0"

try:  # 闭源版用同名文件覆盖
    from .branding import APP_NAME, DEFAULT_SKIN, HOMEPAGE, PRO, VENDOR
except ImportError:  # pragma: no cover
    APP_NAME, PRO, DEFAULT_SKIN, VENDOR, HOMEPAGE = "PPin", False, "neutral", "PPin", ""
