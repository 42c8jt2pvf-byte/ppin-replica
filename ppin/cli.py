"""命令行入口：正常启动 / --selftest / --shot。"""
from __future__ import annotations

import argparse
import sys


def selftest() -> int:
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from .capture import grab_screen
    from .ocr import ocr_image

    QApplication(sys.argv)
    t0 = __import__("time").perf_counter()
    shot = grab_screen()
    t1 = __import__("time").perf_counter()
    grab_screen()
    t2 = __import__("time").perf_counter()
    w, h = shot.image.width(), shot.image.height()
    print(f"capture {w}x{h}: first {(t1 - t0) * 1000:.0f} ms, second {(t2 - t1) * 1000:.0f} ms")

    img = QImage(900, 260, QImage.Format_RGB32)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    p.setPen(QColor("#111111"))
    p.setFont(QFont("Microsoft YaHei UI", 28))
    p.drawText(QRect(30, 30, 840, 80), Qt.AlignLeft, "过滤器需要更换 FF-2048")
    p.setFont(QFont("Segoe UI", 22))
    p.drawText(QRect(30, 120, 840, 60), Qt.AlignLeft, "Replace the filter element")
    p.end()
    t3 = __import__("time").perf_counter()
    text = ocr_image(img, "zh-Hans")
    t4 = __import__("time").perf_counter()
    print(f"ocr {(t4 - t3) * 1000:.0f} ms, {len(text)} chars")
    print(text)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="ppin")
    ap.add_argument("--selftest", action="store_true", help="抓屏 + OCR 自检后退出")
    ap.add_argument("--shot", metavar="PATH", help="保存一张全屏截图后退出")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    from PySide6.QtWidgets import QApplication

    from . import APP_NAME, DEFAULT_SKIN
    from .app import Controller
    from .capture import grab_screen
    from .config import Config, app_dir
    from .theme import stylesheet

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    if args.shot:
        grab_screen().image.save(args.shot)
        print(f"saved {args.shot}")
        return 0

    cfg = Config.load(APP_NAME)
    if not (app_dir(APP_NAME) / "config.json").exists():
        cfg.skin = DEFAULT_SKIN
    app.setStyleSheet(stylesheet(cfg.skin))
    return Controller(app, cfg).run()
