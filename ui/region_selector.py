"""Full-screen snapshot dialog for manually selecting the chart region."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.theme import COLORS


class RegionCanvas(QWidget):
    """Displays a scaled desktop screenshot and captures a drag rectangle."""

    def __init__(self, image: QImage, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image = image
        self.setFixedSize(image.size())
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._origin: QPoint | None = None
        self._selection = QRect()
        self._dragging = False

    def selection(self) -> QRect:
        return QRect(self._selection)

    def clear_selection(self) -> None:
        self._selection = QRect()
        self._origin = None
        self.update()

    # -- mouse ------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = self._clamp(event.position().toPoint())
            self._selection = QRect(self._origin, QSize())
            self._dragging = True
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._dragging and self._origin is not None:
            current = self._clamp(event.position().toPoint())
            self._selection = QRect(self._origin, current).normalized()
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            if self._selection.width() < 4 or self._selection.height() < 4:
                self._selection = QRect()
            self.update()

    def _clamp(self, point: QPoint) -> QPoint:
        x = max(0, min(self._image.width() - 1, point.x()))
        y = max(0, min(self._image.height() - 1, point.y()))
        return QPoint(x, y)

    # -- painting ---------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.drawImage(0, 0, self._image)

        dim = QColor(4, 8, 12, 165)
        selection = self._selection
        if selection.isValid() and not selection.isEmpty():
            # Dim everything outside the selection without shadowing the target.
            painter.fillRect(QRect(0, 0, self.width(), selection.top()), dim)
            painter.fillRect(
                QRect(0, selection.bottom() + 1, self.width(), self.height() - selection.bottom() - 1),
                dim,
            )
            painter.fillRect(
                QRect(0, selection.top(), selection.left(), selection.height()), dim
            )
            painter.fillRect(
                QRect(
                    selection.right() + 1,
                    selection.top(),
                    self.width() - selection.right() - 1,
                    selection.height(),
                ),
                dim,
            )

            painter.setPen(QPen(QColor(COLORS["accent"]), 2))
            painter.drawRect(selection)

            handle = 4
            painter.setBrush(QColor(COLORS["accent"]))
            painter.setPen(Qt.PenStyle.NoPen)
            for point in (
                selection.topLeft(),
                selection.topRight(),
                selection.bottomLeft(),
                selection.bottomRight(),
            ):
                painter.drawRect(
                    QRect(point.x() - handle, point.y() - handle, handle * 2 + 1, handle * 2 + 1)
                )

            label = f"{selection.width()} \u00d7 {selection.height()} px"
            badge = QRect(
                selection.left() + 6,
                max(4, selection.top() - 26),
                max(110, len(label) * 8),
                22,
            )
            painter.setBrush(QColor(6, 12, 17, 220))
            painter.setPen(QPen(QColor(COLORS["accent"]), 1))
            painter.drawRoundedRect(badge, 5, 5)
            painter.setPen(QColor("#CFF9F0"))
            font = QFont(self.font())
            font.setPointSize(9)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, label)
        else:
            painter.fillRect(self.rect(), QColor(4, 8, 12, 80))
            painter.setPen(QColor(255, 255, 255, 150))
            font = QFont(self.font())
            font.setPointSize(12)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Drag to select the Pocket Option chart area",
            )
        painter.end()


class RegionSelectorDialog(QDialog):
    """Returns a physical-pixel region from a scaled desktop screenshot."""

    def __init__(
        self,
        image: QImage,
        origin: QPoint,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Select chart region")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self._image = image
        self._origin = origin
        self._scale = 1.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(10)

        title = QLabel("Select the chart region")
        title.setStyleSheet("font-size: 15px; font-weight: 700; color: #F0F7FD;")
        layout.addWidget(title)

        hint = QLabel(
            "Drag over the Pocket Option candle chart in the snapshot below. "
            "The selection is stored in physical pixels and can be adjusted later."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8194A6; font-size: 11px;")
        layout.addWidget(hint)

        screen = QGuiApplication.primaryScreen()
        available = screen.availableGeometry() if screen else QRect(0, 0, 1600, 900)
        max_w = max(480, int(available.width() * 0.88) - 40)
        max_h = max(320, int(available.height() * 0.82) - 40)
        self._scale = min(max_w / max(1, image.width()), max_h / max(1, image.height()), 1.0)
        if self._scale < 1.0:
            display_image = image.scaled(
                max(1, int(round(image.width() * self._scale))),
                max(1, int(round(image.height() * self._scale))),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        else:
            display_image = image

        self.canvas = RegionCanvas(display_image)
        canvas_wrap = QHBoxLayout()
        canvas_wrap.addStretch(1)
        canvas_wrap.addWidget(self.canvas)
        canvas_wrap.addStretch(1)
        layout.addLayout(canvas_wrap, 1)

        bottom = QHBoxLayout()
        self.selection_label = QLabel("No selection")
        self.selection_label.setProperty("role", "mono")
        bottom.addWidget(self.selection_label)
        bottom.addStretch(1)

        cancel = QPushButton("Cancel")
        cancel.setProperty("role", "ghost")
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)

        self.confirm = QPushButton("Use selected region")
        self.confirm.setProperty("role", "primary")
        self.confirm.setEnabled(False)
        self.confirm.clicked.connect(self.accept)
        bottom.addWidget(self.confirm)
        layout.addLayout(bottom)

        # Poll the drag selection; it is updated continuously by the canvas.
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(80)
        self._poll_timer.timeout.connect(self._update_selection_state)
        self._poll_timer.start()

        self._fit_to_screen(available)

    def _fit_to_screen(self, available: QRect) -> None:
        hint = self.sizeHint()
        width = min(hint.width(), max(560, int(available.width() * 0.92)))
        height = min(hint.height(), max(420, int(available.height() * 0.9)))
        self.resize(width, height)

    def _update_selection_state(self) -> None:
        selection = self.canvas.selection()
        has_selection = selection.width() >= 8 and selection.height() >= 8
        self.confirm.setEnabled(has_selection)
        if has_selection:
            physical = self._to_physical(selection)
            self.selection_label.setText(
                f"Selection: {physical['w']} \u00d7 {physical['h']} at "
                f"({physical['x']}, {physical['y']})"
            )
        else:
            self.selection_label.setText("No selection")

    def _to_physical(self, selection: QRect) -> dict[str, int]:
        scale = self._scale if self._scale > 0 else 1.0
        left = int(round(selection.left() / scale)) + self._origin.x()
        top = int(round(selection.top() / scale)) + self._origin.y()
        right = int(round((selection.right() + 1) / scale)) + self._origin.x()
        bottom = int(round((selection.bottom() + 1) / scale)) + self._origin.y()
        return {
            "x": left,
            "y": top,
            "w": max(1, right - left),
            "h": max(1, bottom - top),
        }

    def selected_region(self) -> dict[str, int] | None:
        selection = self.canvas.selection()
        if selection.width() < 8 or selection.height() < 8:
            return None
        return self._to_physical(selection)

    def accept(self) -> None:  # noqa: D401 - Qt API
        if self.selected_region() is None:
            return
        super().accept()
