"""Reusable dashboard widgets (cards, chips, stat tiles, logo)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class Card(QFrame):
    """Rounded panel with an optional title row and body layout."""

    def __init__(
        self,
        title: str = "",
        subtitle: str = "",
        parent: QWidget | None = None,
        *,
        spacing: int = 10,
    ) -> None:
        super().__init__(parent)
        self.setProperty("role", "card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(spacing)

        self.title_label: QLabel | None = None
        self.header_actions = QHBoxLayout()
        self.header_actions.setSpacing(6)
        if title:
            row = QHBoxLayout()
            row.setSpacing(8)
            self.title_label = QLabel(title)
            self.title_label.setProperty("role", "cardTitle")
            row.addWidget(self.title_label)
            row.addStretch(1)
            row.addLayout(self.header_actions)
            outer.addLayout(row)

        self.subtitle_label: QLabel | None = None
        if subtitle:
            self.subtitle_label = QLabel(subtitle)
            self.subtitle_label.setProperty("role", "muted")
            self.subtitle_label.setWordWrap(True)
            outer.addWidget(self.subtitle_label)

        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body)

    def add_header_widget(self, widget: QWidget) -> None:
        self.header_actions.addWidget(widget)


class StatusChip(QFrame):
    """Compact status indicator: colored dot + uppercase label."""

    def __init__(self, text: str, color: str = "#5C6E80", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "chip")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 11, 4)
        layout.setSpacing(7)

        self.dot = QLabel()
        self.dot.setFixedSize(7, 7)
        layout.addWidget(self.dot)

        self.text = QLabel(text)
        font = QFont()
        font.setPointSize(8)
        font.setBold(True)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
        self.text.setFont(font)
        layout.addWidget(self.text)

        self.set_status(text, color)

    def set_status(self, text: str, color: str) -> None:
        self.text.setText(text.upper())
        self.dot.setStyleSheet(f"background-color: {color}; border-radius: 3px;")
        self.text.setStyleSheet(f"color: {color}; background: transparent;")


class StatTile(QFrame):
    """Small metric tile used in the capture panel and signal panel."""

    def __init__(self, caption: str, value: str = "\u2014", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "statTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 8)
        layout.setSpacing(2)

        self.caption = QLabel(caption.upper())
        self.caption.setProperty("role", "tiny")
        font = self.caption.font()
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
        self.caption.setFont(font)
        layout.addWidget(self.caption)

        self.value = QLabel(value)
        self.value.setProperty("role", "value")
        self.value.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.value)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, text: str, color: str | None = None) -> None:
        self.value.setText(text)
        self.value.setStyleSheet(
            f"font-size: 14px; color: {color};" if color else "font-size: 14px;"
        )


class CheckRow(QWidget):
    """Readiness checklist row with a colored state dot."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        layout.addWidget(self.dot)
        self.label = QLabel(text)
        self.label.setStyleSheet("color: #9CAFC1; font-size: 11px;")
        layout.addWidget(self.label)
        layout.addStretch(1)
        self._state: bool | None = None
        self.set_state(None)

    def set_state(self, state: bool | None) -> None:
        self._state = state
        color = "#44515E" if state is None else ("#2FD27C" if state else "#FF6B6B")
        text_color = "#8A9AAB" if state is None else ("#B7C8D8" if state else "#9AACBE")
        self.dot.setStyleSheet(f"background-color: {color}; border-radius: 4px;")
        self.label.setStyleSheet(f"color: {text_color}; font-size: 11px;")


class Separator(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "separator")
        self.setFixedHeight(1)


class LogoWidget(QWidget):
    """Painted brand mark: a scan ring around three candles."""

    def __init__(self, size: int = 42, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        size = float(self._size)
        rect = QRectF(1.0, 1.0, size - 2.0, size - 2.0)

        gradient = QLinearGradient(0.0, 0.0, size, size)
        gradient.setColorAt(0.0, QColor("#3BE6C9"))
        gradient.setColorAt(1.0, QColor("#2073D6"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRoundedRect(rect, 11.0, 11.0)

        center = QPointF(size / 2.0, size / 2.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(6, 26, 34, 80), 1.2))
        painter.drawEllipse(center, size * 0.30, size * 0.30)
        painter.drawEllipse(center, size * 0.21, size * 0.21)

        dark = QColor("#06222A")
        candles = (
            (12.0, 10.0, 30.0, 15.0, 25.0),
            (20.0, 8.0, 32.0, 12.0, 24.0),
            (28.0, 13.0, 29.0, 17.0, 26.0),
        )
        painter.setPen(QPen(dark, 1.4))
        for x, top, bottom, body_top, body_bottom in candles:
            if size != 42.0:
                factor = size / 42.0
                x, top, bottom, body_top, body_bottom = (
                    x * factor,
                    top * factor,
                    bottom * factor,
                    body_top * factor,
                    body_bottom * factor,
                )
            painter.drawLine(QPointF(x, top), QPointF(x, bottom))
            painter.setBrush(dark)
            painter.setPen(Qt.PenStyle.NoPen)
            body = QRectF(x - 2.2, body_top, 4.4, max(2.0, body_bottom - body_top))
            painter.drawRoundedRect(body, 1.2, 1.2)
            painter.setPen(QPen(dark, 1.4))

        painter.end()


def make_app_icon(size: int = 64) -> QIcon:
    """Render the painted logo into a window/taskbar icon."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    logo = LogoWidget(size)
    logo.render(pixmap)
    return QIcon(pixmap)
