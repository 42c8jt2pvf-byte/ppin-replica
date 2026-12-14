"""应用控制器：托盘、全局热键、截图→标注→贴图/取字/翻译/表格/公式/滚动/录屏 的接线。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from . import APP_NAME, PRO
from .annotate import Editor
from .capture import Shot
from .config import Config
from .formula import formula_auto
from .i18n import tr
from .icons import icon
from .ocr import ocr_auto
from .overlay import SelectionOverlay
from .pin import PinWindow
from .pinbar import PinBar
from .platform_win import HotkeyManager
from .record import Recorder
from .record_ui import RecordHUD, RecordResultDialog
from .result import ResultWindow
from .scroll import capture_scrolled
from .settings_ui import SettingsDialog
from .table import table_auto
from .theme import palette, stylesheet
from .translate import translate_text

try:  # 闭源版专有功能
    from .pro_extras import extend_menu as _pro_menu
except ImportError:
    _pro_menu = None

HK_CAPTURE, HK_PIN, HK_OCR, HK_THROUGH = 1, 2, 3, 4


class _Signals(QObject):
    done = Signal(object)
    fail = Signal(str)


class _Job(QRunnable):
    def __init__(self, fn) -> None:
        super().__init__()
        self.fn = fn
        self.signals = _Signals()

    def run(self) -> None:  # noqa: D401
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001
            try:
                self.signals.fail.emit(str(exc) or exc.__class__.__name__)
            except RuntimeError:
                pass
            return
        try:
            self.signals.done.emit(result)
        except RuntimeError:
            pass


class Controller(QObject):
    def __init__(self, app: QApplication, cfg: Config, pro: bool | None = None) -> None:
        super().__init__()
        self.app = app
        self.cfg = cfg
        self.pro = PRO if pro is None else pro
        self.lang = getattr(cfg, "language", "zh") or "zh"
        self.pins: list[PinWindow] = []
        self._editor: Editor | None = None
        self._overlay: SelectionOverlay | None = None
        self._hud: RecordHUD | None = None
        self._hud_timer: QTimer | None = None
        self._recorder = Recorder(cfg.ffmpeg, cfg.record_fps)
        self.pinbar = PinBar()

        self._hwnd_host = QWidget()
        self._hwnd_host.setWindowTitle(APP_NAME + " hotkeys")
        self._hwnd_host.resize(0, 0)
        self._hotkeys = HotkeyManager(lambda: int(self._hwnd_host.winId()))
        self.app.installNativeEventFilter(self._hotkeys)
        self._hotkeys.fired.connect(self._on_hotkey)

        self.tray = QSystemTrayIcon(self._tray_icon(), self)
        self.tray.setToolTip(APP_NAME)
        self.tray.setContextMenu(self._build_menu())
        self.tray.activated.connect(self._on_tray)
        self.tray.show()
        self._bind_hotkeys()

    # ---- 文案 ----
    def t(self, key: str, default: str) -> str:
        return tr(key, self.lang) or default

    # ---- 外观 ----
    def _tray_icon(self) -> QIcon:
        pm = QPixmap(32, 32)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor("#f59e0b" if self.pro else "#4c8dff"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(3, 3, 26, 26, 7, 7)
        p.setPen(QColor("#1b1c1f"))
        p.drawRect(9, 11, 14, 10)
        p.end()
        return QIcon(pm)

    def _build_menu(self) -> QMenu:
        m = QMenu()
        fg = palette(self.cfg.skin)["fg"]

        def act(name: str, text: str, slot, shortcut: str = "") -> QAction:
            a = m.addAction(icon(name, fg, 16), text, slot)
            if shortcut:
                a.setShortcut(shortcut)
            return a

        act("capture", self.t("tray.capture", "截图"), self.capture, self.cfg.hotkey_capture)
        act("scroll", "滚动截图", self.capture_scroll)
        m.addSeparator()
        act("pin", self.t("tray.pin", "贴图（剪贴板）"), self.pin_from_clipboard, self.cfg.hotkey_pin)
        act("layers", "贴图栏", self.toggle_pinbar)
        m.addSeparator()
        act("ocr", self.t("tray.ocr", "取字"), self.capture_ocr, self.cfg.hotkey_ocr)
        act("table", "表格识别 → CSV", self.capture_table)
        act("formula", "公式识别 → LaTeX", self.capture_formula)
        eng = m.addMenu(icon("ocr", fg, 16), "OCR 引擎")
        grp = QActionGroup(eng)
        grp.setExclusive(True)
        for key, label in (("auto", "自动（先 Windows，失败走大模型）"),
                           ("windows", "Windows 自带 OCR"),
                           ("vlm", "大模型视觉")):
            item = QAction(label, eng)
            item.setCheckable(True)
            item.setChecked((getattr(self.cfg, "ocr_engine", "auto") or "auto") == key)
            item.triggered.connect(lambda _c=False, k=key: self._set_engine(k))
            grp.addAction(item)
            eng.addAction(item)
        m.addSeparator()
        act("record", self.t("tray.record", "录屏"), self.start_record)
        act("stop", self.t("tray.record_stop", "停止录屏"), self.stop_record)
        m.addSeparator()
        act("settings", self.t("tray.settings", "设置…"), self.open_settings)
        act("quit", self.t("tray.quit", "退出"), self.quit)
        if _pro_menu is not None:
            _pro_menu(self, m)
        return m

    def _on_tray(self, reason) -> None:
        if reason == QSystemTrayIcon.DoubleClick:
            self.capture()

    def _bind_hotkeys(self) -> None:
        bad = self._hotkeys.bind({HK_CAPTURE: self.cfg.hotkey_capture,
                                  HK_PIN: self.cfg.hotkey_pin,
                                  HK_OCR: self.cfg.hotkey_ocr,
                                  HK_THROUGH: self.cfg.hotkey_through})
        if bad:
            self.tray.showMessage(APP_NAME, "热键被占用：" + ", ".join(bad),
                                  QSystemTrayIcon.Warning, 4000)

    def _on_hotkey(self, text: str) -> None:
        if text == self.cfg.hotkey_capture:
            self.capture()
        elif text == self.cfg.hotkey_pin:
            self.pin_from_clipboard()
        elif text == self.cfg.hotkey_ocr:
            self.capture_ocr()
        elif text == self.cfg.hotkey_through:
            self.toggle_click_through()

    # ---- 选区 ----
    def _select(self, on_done, quick: bool = True) -> None:
        if self._overlay is not None:
            return
        self._overlay = SelectionOverlay(quick=quick, skin=self.cfg.skin)
        self._overlay.done.connect(
            lambda rect, shot, action: (self._clear_overlay(), on_done(shot, rect, action)))
        self._overlay.cancelled.connect(self._clear_overlay)

    def _clear_overlay(self) -> None:
        self._overlay = None

    # ---- 截图 ----
    def capture(self) -> None:
        self._select(self._dispatch)

    def _dispatch(self, shot: Shot, rect, action: str) -> None:
        crop = shot.crop(rect)
        if action == "edit":
            self._open_editor(shot, rect)
        elif action == "copy":
            QApplication.clipboard().setImage(crop)
            self.tray.showMessage(APP_NAME, "已复制到剪贴板", QSystemTrayIcon.Information, 1800)
        elif action == "pin":
            self.pin_image(crop)
        elif action == "ocr":
            self._run_ocr(crop)
        elif action == "translate":
            self._run_translate(crop)
        elif action == "save":
            self._save_shot(crop)

    def _save_shot(self, image: QImage) -> None:
        import time as _t
        path = Path(self.cfg.save_dir) / _t.strftime("ppin_%Y%m%d_%H%M%S.png")
        path.parent.mkdir(parents=True, exist_ok=True)
        if image.save(str(path)):
            self.tray.showMessage(APP_NAME, f"已保存 {path}", QSystemTrayIcon.Information, 2500)

    def _open_editor(self, shot: Shot, rect) -> None:
        ed = Editor(shot.crop(rect), self.cfg.skin)
        ed.pin_requested.connect(self.pin_image)
        ed.ocr_requested.connect(self._run_ocr)
        ed.translate_requested.connect(self._run_translate)
        ed.saved.connect(lambda p: self.tray.showMessage(
            APP_NAME, f"已保存 {p}", QSystemTrayIcon.Information, 2500))
        ed.show()
        ed.raise_()
        ed.activateWindow()
        self._editor = ed

    def capture_scroll(self) -> None:
        def run(shot: Shot, rect, action) -> None:
            self.tray.showMessage(APP_NAME, "滚动截图中… 松手后别动鼠标", QSystemTrayIcon.Information, 2500)
            self._run(lambda: capture_scrolled(rect, max_frames=40),
                      self._show_editor,
                      lambda msg: self.tray.showMessage(APP_NAME, f"滚动截图失败：{msg}",
                                                        QSystemTrayIcon.Critical, 4000))
        self._select(run, quick=False)

    def _show_editor(self, image: QImage) -> None:
        ed = Editor(image, self.cfg.skin)
        ed.pin_requested.connect(self.pin_image)
        ed.ocr_requested.connect(self._run_ocr)
        ed.translate_requested.connect(self._run_translate)
        ed.saved.connect(lambda p: self.tray.showMessage(
            APP_NAME, f"已保存 {p}", QSystemTrayIcon.Information, 2500))
        ed.show()
        ed.raise_()
        ed.activateWindow()
        self._editor = ed

    # ---- 贴图 ----
    def pin_from_clipboard(self) -> None:
        img = QApplication.clipboard().image()
        if img.isNull():
            self.tray.showMessage(APP_NAME, "剪贴板里没有图片", QSystemTrayIcon.Information, 2500)
            return
        self.pin_image(img)

    def pin_image(self, image: QImage) -> None:
        w = PinWindow(image, self.cfg.pin_opacity)
        w.ocr_requested.connect(self._run_ocr)
        w.translate_requested.connect(self._run_translate)
        w.destroyed.connect(lambda *_: self._drop_pin(w))
        self.pins.append(w)
        self.pinbar.add_pin(w)

    def _drop_pin(self, win: PinWindow) -> None:
        try:
            if win in self.pins:
                self.pins.remove(win)
            if self.pinbar is not None:
                self.pinbar.remove_pin(win)
        except RuntimeError:   # 退出时 C++ 对象已销毁
            pass

    def toggle_pinbar(self) -> None:
        if self.pinbar.count() == 0:
            self.tray.showMessage(APP_NAME, "还没有贴图", QSystemTrayIcon.Information, 2000)
            return
        self.pinbar.setVisible(not self.pinbar.isVisible())
        if self.pinbar.isVisible():
            self.pinbar.refresh()

    # ---- 取字 / 表格 / 公式 ----
    def _run(self, fn, on_done, on_fail=None) -> None:
        job = _Job(fn)
        job.signals.done.connect(on_done)
        job.signals.fail.connect(on_fail or (lambda m: self.tray.showMessage(
            APP_NAME, f"失败：{m}", QSystemTrayIcon.Critical, 4000)))
        QThreadPool.globalInstance().start(job)

    def capture_ocr(self) -> None:
        self._select(lambda shot, rect, action: self._run_ocr(shot.crop(rect)), quick=False)

    def capture_table(self) -> None:
        def run(shot: Shot, rect, action) -> None:
            img = shot.crop(rect)
            self._run(lambda: table_auto(img, self.cfg),
                      lambda csv_text: self._show_text("表格识别（CSV）", csv_text),
                      lambda m: self.tray.showMessage(APP_NAME, f"表格识别失败：{m}",
                                                      QSystemTrayIcon.Critical, 4000))
        self._select(run, quick=False)

    def capture_formula(self) -> None:
        def run(shot: Shot, rect, action) -> None:
            img = shot.crop(rect)
            self._run(lambda: formula_auto(img, self.cfg),
                      lambda tex: self._show_text("公式识别（LaTeX）", tex or "（没识别出公式）"),
                      lambda m: self.tray.showMessage(APP_NAME, f"公式识别失败：{m}",
                                                      QSystemTrayIcon.Critical, 4000))
        self._select(run, quick=False)

    def _set_engine(self, key: str) -> None:
        self.cfg.ocr_engine = key
        self.cfg.save()
        self.tray.setContextMenu(self._build_menu())
        self.tray.showMessage(APP_NAME, f"OCR 引擎：{key}", QSystemTrayIcon.Information, 1800)

    def _show_text(self, title: str, text: str) -> None:
        win = ResultWindow(title, text, can_translate=False)
        win.show()
        win.raise_()

    def _run_text_job(self, fn, title: str, translate_after: bool = False) -> None:
        job = _Job(fn)
        win = ResultWindow(title, "识别中…", can_translate=True)

        def on_done(text: str) -> None:
            win.set_text(text or "（空）")
            if translate_after and text:
                win.translate_requested.emit(text)

        job.signals.done.connect(on_done)
        job.signals.fail.connect(lambda msg: win.set_text(f"失败：{msg}"))
        win.translate_requested.connect(lambda t: self._translate_into(win, t))
        QThreadPool.globalInstance().start(job)
        win.show()

    def _run_ocr(self, image: QImage) -> None:
        auto = self.pro and self.cfg.auto_translate_ocr
        job = _Job(lambda: ocr_auto(image, self.cfg))
        win = ResultWindow("取字", "识别中…", can_translate=True)

        def done(res) -> None:
            text, engine = res
            win.setWindowTitle(f"取字 · {engine}")
            win.set_text(text or "（空）")
            if auto and text:
                win.translate_requested.emit(text)

        job.signals.done.connect(done)
        job.signals.fail.connect(lambda msg: win.set_text(f"失败：{msg}"))
        win.translate_requested.connect(lambda s: self._translate_into(win, s))
        QThreadPool.globalInstance().start(job)
        win.show()

    def _run_translate(self, image: QImage) -> None:
        target, api = self.cfg.translate_to, self.cfg.api
        self._run_text_job(
            lambda: translate_text(ocr_auto(image, self.cfg)[0], api, target), "翻译")

    def _translate_into(self, win: ResultWindow, text: str) -> None:
        target, api = self.cfg.translate_to, self.cfg.api
        job = _Job(lambda: translate_text(text, api, target))
        job.signals.done.connect(lambda t: win.append_text(t))
        job.signals.fail.connect(lambda m: win.append_text(f"翻译失败：{m}"))
        QThreadPool.globalInstance().start(job)

    # ---- 录屏 ----
    def start_record(self) -> None:
        if self._recorder.running:
            self.tray.showMessage(APP_NAME, "已经在录屏", QSystemTrayIcon.Information, 2000)
            return

        def begin(shot: Shot, rect, action) -> None:
            phys = shot.physical_global(rect)
            try:
                self._recorder.start(phys, Path(self.cfg.save_dir))
            except Exception as exc:  # noqa: BLE001
                self.tray.showMessage(APP_NAME, f"录屏失败：{exc}", QSystemTrayIcon.Critical, 4000)
                return
            self._show_hud()

        self._select(begin, quick=False)

    def _show_hud(self) -> None:
        self._hud = RecordHUD(self.cfg.skin)
        self._hud.stop_clicked.connect(self.stop_record)
        self._hud.pause_clicked.connect(self._toggle_pause)
        self._hud.begin()
        self._hud.move_to_corner()
        self._hud.show()

    def _toggle_pause(self) -> None:
        if not self._recorder.running:
            return
        if self._recorder.paused:
            self._recorder.resume()
            self._hud and self._hud.set_paused(False)
        else:
            self._recorder.pause()
            self._hud and self._hud.set_paused(True)

    def stop_record(self) -> None:
        if self._hud is not None:
            self._hud.finish()
            self._hud.close()
            self._hud = None
        path = self._recorder.stop()
        if not path:
            return
        self.tray.showMessage(APP_NAME, f"已保存 {path}", QSystemTrayIcon.Information, 3000)
        dlg = RecordResultDialog(path, self.cfg.ffmpeg, self.cfg.skin)
        dlg.show()
        dlg.raise_()

    # ---- 设置 ----
    def open_settings(self) -> None:
        dlg = SettingsDialog(self.cfg, pro=self.pro)
        if dlg.exec():
            self.lang = getattr(self.cfg, "language", "zh") or "zh"
            self.app.setStyleSheet(stylesheet(self.cfg.skin))
            self.tray.setContextMenu(self._build_menu())
            self._hotkeys.unregister(int(self._hwnd_host.winId()))
            self._bind_hotkeys()

    def toggle_click_through(self) -> None:
        """Ctrl+Alt+T：有穿透中的贴图就全部恢复，否则让最新一张穿透。"""
        if not self.pins:
            self.tray.showMessage(APP_NAME, "没有贴图", QSystemTrayIcon.Information, 1800)
            return
        through = [w for w in self.pins if w.is_click_through()]
        if through:
            for w in through:
                w.set_click_through(False)
            self.tray.showMessage(APP_NAME, f"已恢复 {len(through)} 张贴图可点击",
                                  QSystemTrayIcon.Information, 1800)
        else:
            self.pins[-1].set_click_through(True)
            self.tray.showMessage(APP_NAME, "最新贴图已穿透，再按一次恢复",
                                  QSystemTrayIcon.Information, 2200)

    def quit(self) -> None:
        if self._recorder.running:
            self._recorder.stop()
        for w in list(self.pins):
            try:
                w.close()
            except RuntimeError:
                pass
        self.pins.clear()
        self.pinbar = None
        self._hotkeys.unregister(int(self._hwnd_host.winId()))
        self.tray.hide()
        self.app.quit()

    def run(self) -> int:
        return self.app.exec()
