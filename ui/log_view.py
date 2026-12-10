"""Diagnostics log panel and Qt logging bridge."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QPlainTextEdit, QPushButton, QWidget

from ui.widgets import Card


class _LogEmitter(QObject):
    message = Signal(str)


class QtLogHandler(logging.Handler):
    """Forwards log records to the GUI thread without blocking the worker."""

    def __init__(self, level: int = logging.INFO) -> None:
        super().__init__(level)
        self.emitter = _LogEmitter()
        self.setFormatter(
            logging.Formatter("%(asctime)s  %(levelname)-7s  %(message)s", "%H:%M:%S")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.emitter.message.emit(self.format(record))
        except Exception:
            # Never let logging tear down the application or a capture thread.
            pass


class LogPanel(Card):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Diagnostics", parent=parent)
        clear = QPushButton("Clear")
        clear.setProperty("role", "ghost")
        clear.setFixedHeight(24)
        clear.setStyleSheet("font-size: 10px; padding: 2px 8px;")
        clear.clicked.connect(self.clear)
        self.add_header_widget(clear)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(1000)
        self.output.setMinimumHeight(84)
        self.output.setPlaceholderText("Capture events and diagnostics appear here.")
        self.body.addWidget(self.output)

    def append(self, text: str) -> None:
        self.output.appendPlainText(text)
        bar = self.output.verticalScrollBar()
        bar.setValue(bar.maximum())

    def clear(self) -> None:
        self.output.clear()
