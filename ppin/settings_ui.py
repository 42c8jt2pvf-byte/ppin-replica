"""设置窗口：热键录入、界面语言、主题、开机自启、API 连通性测试。

构造签名 ``SettingsDialog(cfg, pro=False)`` 与 cfg 字段写回保持不变，新增项也全部落到
``Config``（``language`` 字段 Config 没声明，这里 ``setattr`` 动态补并在保存时补进 json），
开机自启不落在 Config，注册表才是唯一真相。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import requests
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QCloseEvent, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from . import APP_NAME
from .config import Config
from .i18n import DEFAULT_LANG, LANGS, normalize_lang, tr
from .startup import is_autostart, launch_command, set_autostart
from .theme import stylesheet

#: API 探测超时（秒），写死 2 秒：比这慢的网关当作不可用
API_PROBE_TIMEOUT: float = 2.0

#: 导入即把 language 注册到 Config 类上：cli.py 先 Config.load 后开设置窗，
#: 只在 __init__ 里补字段的话，第二次启动读配置时 hasattr 还是 False，语言会丢。
if not hasattr(Config, "language"):
    setattr(Config, "language", DEFAULT_LANG)

_MOD_ORDER: tuple[str, ...] = ("Ctrl", "Alt", "Shift", "Win")

_MOD_ALIASES: dict[str, str] = {
    "ctrl": "Ctrl", "control": "Ctrl", "ctl": "Ctrl",
    "alt": "Alt", "option": "Alt",
    "shift": "Shift",
    "win": "Win", "meta": "Win", "super": "Win", "cmd": "Win", "windows": "Win",
}

_KEY_ALIASES: dict[str, str] = {
    "esc": "Esc", "escape": "Esc",
    "enter": "Enter", "return": "Enter",
    "space": "Space", "spacebar": "Space",
    "tab": "Tab", "backspace": "Backspace", "delete": "Delete", "del": "Delete",
    "insert": "Insert", "ins": "Insert",
    "print": "Print", "printscreen": "Print", "prtsc": "Print",
    "pageup": "PageUp", "pgup": "PageUp", "pagedown": "PageDown", "pgdn": "PageDown",
    "home": "Home", "end": "End", "up": "Up", "down": "Down",
    "left": "Left", "right": "Right",
    "minus": "-", "equal": "=", "comma": ",", "period": ".", "slash": "/",
    "semicolon": ";", "quote": "'", "backslash": "\\", "grave": "`",
    "bracketleft": "[", "bracketright": "]", "backquote": "`",
}


# ---------------------------------------------------------------- 热键规范化
def _key_name(raw: str) -> str:
    """单个键名归一化：a -> A、f5 -> F5、escape -> Esc，认不出的原样（首字母大写）。"""
    text = raw.strip()
    if not text:
        return ""
    low = text.lower()
    if low in _KEY_ALIASES:
        return _KEY_ALIASES[low]
    if len(text) == 1:
        return text.upper()
    if low.startswith("f") and low[1:].isdigit():
        n = int(low[1:])
        if 1 <= n <= 24:
            return f"F{n}"
    return text[:1].upper() + text[1:]


def normalize_hotkey(text: str) -> str:
    """``ctrl+alt+a`` -> ``Ctrl+Alt+A``；修饰键按 Ctrl,Alt,Shift,Win 固定排序。"""
    parts = [p for p in (text or "").replace(" ", "").split("+") if p]
    mods: list[str] = []
    key = ""
    for part in parts:
        low = part.lower()
        if low in _MOD_ALIASES:
            mod = _MOD_ALIASES[low]
            if mod not in mods:
                mods.append(mod)
            continue
        key = _key_name(part)  # 多个键位时以最后一个为准，和前端的录入习惯一致
    mods.sort(key=_MOD_ORDER.index)
    return "+".join(mods + ([key] if key else []))


def _mods_from(mods: Qt.KeyboardModifier) -> list[str]:
    out: list[str] = []
    if mods & Qt.ControlModifier:
        out.append("Ctrl")
    if mods & Qt.AltModifier:
        out.append("Alt")
    if mods & Qt.ShiftModifier:
        out.append("Shift")
    if mods & Qt.MetaModifier:
        out.append("Win")
    return out


def _key_name_from_event(ev: QKeyEvent) -> str:
    name = QKeySequence(ev.key()).toString(QKeySequence.PortableText)
    return _key_name(name) if name else ""


class HotkeyEdit(QLineEdit):
    """只读热键录入框：按什么组合就写什么，Esc / Delete 清空。

    ``setText`` 走 ``normalize_hotkey``，所以从 cfg 读出来的 ``ctrl+alt+a``
    一进控件就是 ``Ctrl+Alt+A``，保存时也不用再洗一遍。
    """

    changed = Signal(str)

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.IBeamCursor)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 - 覆写 Qt 接口
        super().setText(normalize_hotkey(text))

    def keyPressEvent(self, ev: QKeyEvent) -> None:  # noqa: N802 - 覆写 Qt 接口
        key = ev.key()
        if key in (Qt.Key_Escape, Qt.Key_Backspace, Qt.Key_Delete):
            if self.text():
                super().setText("")
                self.changed.emit("")
            ev.accept()
            return
        # 只按修饰键、Unicode 未知键：不写，等真正的键位
        if key in (Qt.Key_unknown, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Shift,
                   Qt.Key_Meta, Qt.Key_AltGr, Qt.Key_CapsLock, Qt.Key_NumLock,
                   Qt.Key_ScrollLock):
            ev.accept()
            return
        name = _key_name_from_event(ev)
        if not name:
            ev.accept()
            return
        combo = normalize_hotkey("+".join(_mods_from(ev.modifiers()) + [name]))
        super().setText(combo)
        self.changed.emit(combo)
        ev.accept()


# ---------------------------------------------------------------- API 探测线程
class _ApiProbe(QThread):
    """后台 GET ``{base_url}/models``，2 秒超时；结果用 ``done(state, detail)`` 回主线程。

    状态：``ok``（<400）/ ``bad``（>=400）/ ``timeout`` / ``error``。
    """

    done = Signal(str, str)

    def __init__(self, base_url: str, api_key: str) -> None:
        super().__init__()
        self._base = base_url
        self._key = api_key

    def run(self) -> None:  # noqa: D401 - QThread 入口
        url = self._base.rstrip("/") + "/models"
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        try:
            resp = requests.get(url, headers=headers, timeout=API_PROBE_TIMEOUT)
        except requests.Timeout:
            self.done.emit("timeout", "")
        except requests.RequestException as exc:
            self.done.emit("error", exc.__class__.__name__)
        else:
            self.done.emit("ok" if resp.status_code < 400 else "bad", str(resp.status_code))


# ---------------------------------------------------------------- Config 兼容
def ensure_language_field(cfg: Config) -> str:
    """Config 没声明 ``language`` 时补上，类属性也补一份，``Config.load`` 的 hasattr 才认。"""
    if not hasattr(Config, "language"):
        setattr(Config, "language", DEFAULT_LANG)
    if not hasattr(cfg, "language"):
        setattr(cfg, "language", DEFAULT_LANG)
    return normalize_lang(str(getattr(cfg, "language", DEFAULT_LANG)))


def persist_config(cfg: Config, lang: str) -> Path:
    """``cfg.save()`` 走 ``asdict``，动态加的 language 进不去，这里补写一次 json。"""
    setattr(cfg, "language", lang)
    path = cfg.save()
    try:
        raw = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        return path
    if raw.get("language") != lang:
        raw["language"] = lang
        try:
            path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
    return path


# ---------------------------------------------------------------- 设置窗口
class SettingsDialog(QDialog):
    """设置窗口。字段全部在 ``_save`` 里写回 cfg，自启直接落注册表。"""

    def __init__(self, cfg: Config, pro: bool = False) -> None:
        super().__init__(None)
        self.cfg = cfg
        self.pro = pro
        self._lang = ensure_language_field(cfg)
        self._texts: list[tuple[QWidget, str, str]] = []  # (控件, 词条键, 设置文本的方法名)
        self._probe: _ApiProbe | None = None

        self.setFixedWidth(560)
        # PySide6 6.12 把 setAttribute(Qt.WindowStaysOnTopHint) 收紧了，窗口标志只能走 setWindowFlag
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setStyleSheet(stylesheet(cfg.skin))

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(12)
        root.addWidget(self._build_appearance())
        root.addWidget(self._build_hotkeys())
        root.addWidget(self._build_general())
        root.addWidget(self._build_api())

        self.notice = QLabel()
        self.notice.setObjectName("Hint")
        self.notice.setWordWrap(True)
        root.addWidget(self.notice)
        root.addLayout(self._build_buttons())
        self._retranslate()

        # 输入控件不拉满整行，避免设置页过宽、过长
        for cls in (QLineEdit, QComboBox, QSpinBox):
            for w in self.findChildren(cls):
                w.setMaximumWidth(360)
        for form in self.findChildren(QFormLayout):
            form.setVerticalSpacing(9)
            form.setHorizontalSpacing(16)
        self.adjustSize()

    # ---- 构造各分组 ----
    def _bind(self, widget: QWidget, key: str, attr: str = "setText") -> None:
        """登记一句话，切换语言时统一重设。"""
        self._texts.append((widget, key, attr))

    def _build_appearance(self) -> QGroupBox:
        box = QGroupBox()
        self._bind(box, "settings.group_appearance", "setTitle")
        form = QFormLayout(box)

        self.language = QComboBox()
        for code, label in LANGS.items():
            self.language.addItem(label, code)
        self.language.setCurrentIndex(max(self.language.findData(self._lang), 0))
        self.language.currentIndexChanged.connect(self._on_language)
        self._lab_language = QLabel()
        self._bind(self._lab_language, "settings.language")
        form.addRow(self._lab_language, self.language)

        self.theme = QComboBox()
        for skin in ("neutral", "pixpin"):
            self.theme.addItem(skin, skin)
        self.theme.setCurrentIndex(max(self.theme.findData(self.cfg.skin), 0))
        self.theme.currentIndexChanged.connect(self._on_theme)
        self._lab_theme = QLabel()
        self._bind(self._lab_theme, "settings.theme")
        form.addRow(self._lab_theme, self.theme)

        self.autostart = QCheckBox()
        self.autostart.setChecked(is_autostart())
        self._bind(self.autostart, "settings.autostart")
        form.addRow("", self.autostart)

        hint = QLabel()
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self._bind(hint, "settings.autostart_hint")
        form.addRow("", hint)
        return box

    def _build_hotkeys(self) -> QGroupBox:
        box = QGroupBox()
        self._bind(box, "settings.group_hotkey", "setTitle")
        form = QFormLayout(box)

        self.hk_capture = HotkeyEdit(self.cfg.hotkey_capture)
        self.hk_pin = HotkeyEdit(self.cfg.hotkey_pin)
        self.hk_ocr = HotkeyEdit(self.cfg.hotkey_ocr)
        for key, edit in (("settings.hotkey_capture", self.hk_capture),
                          ("settings.hotkey_pin", self.hk_pin),
                          ("settings.hotkey_ocr", self.hk_ocr)):
            lab = QLabel()
            self._bind(lab, key)
            form.addRow(lab, edit)

        hint = QLabel()
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self._bind(hint, "settings.hotkey_hint")
        form.addRow("", hint)
        return box

    def _build_general(self) -> QGroupBox:
        box = QGroupBox()
        self._bind(box, "settings.group_general", "setTitle")
        form = QFormLayout(box)

        self.ocr_lang = QComboBox()
        self.ocr_lang.addItems(["zh-Hans", "en-US", "ja-JP"])
        self.ocr_lang.setCurrentText(self.cfg.ocr_lang)
        if self.ocr_lang.currentText() != self.cfg.ocr_lang:
            self.ocr_lang.addItem(self.cfg.ocr_lang)
            self.ocr_lang.setCurrentText(self.cfg.ocr_lang)
        self._lab_ocr_lang = QLabel()
        self._bind(self._lab_ocr_lang, "settings.ocr_lang")
        form.addRow(self._lab_ocr_lang, self.ocr_lang)

        self.ocr_engine = QComboBox()
        for label, code in (("自动（先 Windows，失败走大模型）", "auto"),
                            ("Windows 自带 OCR", "windows"),
                            ("大模型视觉", "vlm")):
            self.ocr_engine.addItem(label, code)
        self.ocr_engine.setCurrentIndex(
            max(0, self.ocr_engine.findData(getattr(self.cfg, "ocr_engine", "auto"))))
        form.addRow("OCR 引擎", self.ocr_engine)

        self.save_dir = QLineEdit(self.cfg.save_dir)
        self.btn_dir = QPushButton()
        self._bind(self.btn_dir, "settings.browse")
        self.btn_dir.clicked.connect(self._pick_dir)
        row = QHBoxLayout()
        row.addWidget(self.save_dir, 1)
        row.addWidget(self.btn_dir)
        self._lab_dir = QLabel()
        self._bind(self._lab_dir, "settings.save_dir")
        form.addRow(self._lab_dir, row)

        self.opacity = QSpinBox()
        self.opacity.setRange(20, 100)
        self.opacity.setSuffix(" %")
        self.opacity.setValue(int(self.cfg.pin_opacity))
        self._lab_opacity = QLabel()
        self._bind(self._lab_opacity, "settings.opacity")
        form.addRow(self._lab_opacity, self.opacity)

        self.auto_tr = QCheckBox()
        self.auto_tr.setChecked(bool(self.cfg.auto_translate_ocr))
        self._bind(self.auto_tr, "settings.auto_translate")
        if self.pro:
            form.addRow("", self.auto_tr)
        else:
            self.auto_tr.hide()
        return box

    def _build_api(self) -> QGroupBox:
        box = QGroupBox()
        self._bind(box, "settings.group_api", "setTitle")
        form = QFormLayout(box)

        self.base_url = QLineEdit(self.cfg.api.base_url)
        self.api_key = QLineEdit(self.cfg.api.api_key)
        self.api_key.setEchoMode(QLineEdit.Password)
        self.model = QLineEdit(self.cfg.api.model)
        self.vision_model = QLineEdit(getattr(self.cfg.api, "vision_model", ""))
        self.vision_model.setPlaceholderText("留空则用上面的模型")
        for key, edit in (("settings.base_url", self.base_url),
                          ("settings.api_key", self.api_key),
                          ("settings.model", self.model)):
            lab = QLabel()
            self._bind(lab, key)
            form.addRow(lab, edit)
        form.addRow("视觉模型", self.vision_model)

        self.btn_test = QPushButton()
        self._bind(self.btn_test, "settings.test")
        self.btn_test.clicked.connect(self._test_api)
        self.api_status = QLabel("—")
        self.api_status.setObjectName("Hint")
        form.addRow(self.btn_test, self.api_status)
        return box

    def _build_buttons(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_cancel = QPushButton()
        self._bind(self.btn_cancel, "settings.cancel")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save = QPushButton()
        self.btn_save.setObjectName("Primary")
        self._bind(self.btn_save, "settings.save")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._save)
        row.addWidget(self.btn_cancel)
        row.addWidget(self.btn_save)
        return row

    # ---- 文案重设 ----
    def _retranslate(self) -> None:
        lang = self._lang
        self.setWindowTitle(f"{APP_NAME} · {tr('settings.title', lang)}")
        for widget, key, attr in self._texts:
            getattr(widget, attr)(tr(key, lang))
        self.theme.setItemText(0, tr("settings.theme_neutral", lang))
        self.theme.setItemText(1, tr("settings.theme_pixpin", lang))

    def _on_language(self, _index: int) -> None:
        code = self.language.currentData()
        if not code:
            return
        self._lang = normalize_lang(str(code))
        self._retranslate()

    def _on_theme(self, _index: int) -> None:
        skin = self.theme.currentData()
        if skin in ("neutral", "pixpin"):
            self.setStyleSheet(stylesheet(str(skin)))

    # ---- 交互 ----
    def _pick_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("settings.save_dir", self._lang),
                                             self.save_dir.text())
        if d:
            self.save_dir.setText(d)

    def _test_api(self) -> None:
        if self._probe is not None:
            return
        base = self.base_url.text().strip()
        if not base:
            self.api_status.setText(tr("settings.test_error", self._lang, msg="base_url"))
            return
        self.btn_test.setEnabled(False)
        self.api_status.setText(tr("settings.test_running", self._lang))
        probe = _ApiProbe(base, self.api_key.text().strip())
        probe.done.connect(self._on_probe_done)
        probe.finished.connect(probe.deleteLater)
        self._probe = probe
        probe.start()

    def _on_probe_done(self, state: str, detail: str) -> None:
        self._probe = None
        try:
            self.btn_test.setEnabled(True)
            self.api_status.setText(self._probe_text(state, detail))
        except RuntimeError:
            pass  # 窗口已经被销毁，结果丢掉

    def _probe_text(self, state: str, detail: str) -> str:
        lang = self._lang
        if state == "ok":
            return tr("settings.test_ok", lang, code=detail)
        if state == "bad":
            return tr("settings.test_fail", lang, code=detail)
        if state == "timeout":
            return tr("settings.test_timeout", lang)
        return tr("settings.test_error", lang, msg=detail)

    # ---- 保存 ----
    def _save(self) -> None:
        c = self.cfg
        c.api.base_url = self.base_url.text().strip()
        c.api.api_key = self.api_key.text().strip()
        c.api.model = self.model.text().strip()
        c.api.vision_model = self.vision_model.text().strip()
        # Esc 清空过的热键回退成旧值：空热键注册不上，等于把功能关掉
        c.hotkey_capture = normalize_hotkey(self.hk_capture.text()) or c.hotkey_capture
        c.hotkey_pin = normalize_hotkey(self.hk_pin.text()) or c.hotkey_pin
        c.hotkey_ocr = normalize_hotkey(self.hk_ocr.text()) or c.hotkey_ocr
        c.ocr_lang = self.ocr_lang.currentText()
        c.ocr_engine = str(self.ocr_engine.currentData() or "auto")
        c.save_dir = self.save_dir.text().strip() or c.save_dir
        c.pin_opacity = int(self.opacity.value())
        c.auto_translate_ocr = bool(self.auto_tr.isChecked())
        c.skin = str(self.theme.currentData() or c.skin)
        lang = normalize_lang(str(self.language.currentData() or self._lang))
        persist_config(c, lang)

        if sys.platform == "win32":
            if not set_autostart(self.autostart.isChecked(), launch_command()):
                self.notice.setText(tr("settings.autostart_fail", self._lang))
                return  # 不关窗，让用户看见注册表拒绝
        self.accept()

    def closeEvent(self, ev: QCloseEvent) -> None:  # noqa: N802 - 覆写 Qt 接口
        probe, self._probe = self._probe, None
        if probe is not None:
            try:
                probe.done.disconnect()
            except (RuntimeError, TypeError):
                pass
        super().closeEvent(ev)
