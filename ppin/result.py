"""取字/翻译结果窗口：可编辑、可复制、可继续翻译。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QPlainTextEdit,
                               QPushButton, QVBoxLayout)


class ResultWindow(QDialog):
    translate_requested = Signal(str)

    def __init__(self, title: str, text: str, can_translate: bool = True) -> None:
        super().__init__(None)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.resize(520, 340)
        self.setAttribute(Qt.WA_DeleteOnClose, True)

        lay = QVBoxLayout(self)
        self.edit = QPlainTextEdit(text, self)
        self.edit.setPlaceholderText("没有识别到文字")
        lay.addWidget(self.edit, 1)

        row = QHBoxLayout()
        self.hint = QLabel("", self)
        self.hint.setObjectName("Hint")
        row.addWidget(self.hint, 1)
        if can_translate:
            btn_tr = QPushButton("翻译", self)
            btn_tr.clicked.connect(lambda: self.translate_requested.emit(self.edit.toPlainText()))
            row.addWidget(btn_tr)
        btn_copy = QPushButton("复制", self)
        btn_copy.setObjectName("Primary")
        btn_copy.clicked.connect(self._copy)
        row.addWidget(btn_copy)
        btn_close = QPushButton("关闭", self)
        btn_close.clicked.connect(self.close)
        row.addWidget(btn_close)
        lay.addLayout(row)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.edit.toPlainText())
        self.hint.setText("已复制")

    def set_text(self, text: str) -> None:
        self.edit.setPlainText(text)

    def append_text(self, text: str) -> None:
        cur = self.edit.toPlainText()
        self.edit.setPlainText((cur + "\n\n" + text).strip() if cur else text)
