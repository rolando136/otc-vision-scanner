"""Enhanced live capture preview with chart detection overlay and diagnostic mode.

Phase 8+ feature: Comprehensive preview system with:
- Live capture display with FPS/latency metrics
- Chart detection outline (green/yellow/red)
- Manual region selection
- Candle extraction overlay
- Diagnostic split-screen mode
- Pause/resume/fullscreen controls
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from analysis.candle_extraction import Candle
from analysis.chart_detection import ChartBounds
from ui.theme import COLORS

if TYPE_CHECKING:
    from analysis.quality import DataQuality


class DetectionStatus(Enum):
    """Chart detection status levels."""

    SUCCESS = "success"  # Green: detected and calibrated
    PARTIAL = "partial"  # Yellow: detected but needs verification
    MISSING = "missing"  # Red: not detected or unreliable


class PreviewMode(Enum):
    """Preview display modes."""

    NORMAL = "normal"  # Captured frame with chart outline
    DIAGNOSTIC = "diagnostic"  # Side-by-side with detection overlays


class EnhancedPreviewWidget(QWidget):
    """Live capture preview with chart detection overlay and diagnostic tools."""

    regionSelected = Signal(QRect)  # Emitted when user manually selects region

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(360)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # State
        self._image: QImage | None = None
        self._mode = PreviewMode.NORMAL
        self._paused = False
        self._live = False
        self._detection_status = DetectionStatus.MISSING
        self._detection_confidence = 0.0

        # Metrics
        self._resolution = ""
        self._fps = 0.0
        self._capture_latency_ms = 0.0
        self._processing_latency_ms = 0.0
        self._frame_timestamp = ""

        # Overlays
        self._chart_bounds: ChartBounds | None = None
        self._candles: tuple[Candle, ...] = ()
        self._data_quality: DataQuality | None = None

        # Manual selection state
        self._selecting = False
        self._selection_start: QPoint | None = None
        self._selection_rect: QRect | None = None

        # Display options
        self._show_candle_overlay = False
        self._show_metrics = True

    # -- Public API -------------------------------------------------------

    def set_frame(
        self,
        image: QImage,
        *,
        fps: float = 0.0,
        capture_latency_ms: float = 0.0,
        processing_latency_ms: float = 0.0,
        timestamp: str = "",
    ) -> None:
        """Update the displayed frame with metrics."""
        if self._paused:
            return
        self._image = image
        self._fps = fps
        self._capture_latency_ms = capture_latency_ms
        self._processing_latency_ms = processing_latency_ms
        self._frame_timestamp = timestamp
        if image:
            self._resolution = f"{image.width()} × {image.height()}"
        self.update()

    def set_chart_detection(
        self,
        bounds: ChartBounds | None,
        status: DetectionStatus,
        confidence: float = 0.0,
    ) -> None:
        """Update chart detection outline and status."""
        self._chart_bounds = bounds
        self._detection_status = status
        self._detection_confidence = confidence
        self.update()

    def set_candle_overlay(
        self, candles: tuple[Candle, ...], quality: DataQuality | None = None
    ) -> None:
        """Update candle extraction overlay."""
        self._candles = tuple(candles)
        self._data_quality = quality
        self.update()

    def set_live(self, live: bool) -> None:
        """Mark preview as live or disconnected."""
        if self._live != live:
            self._live = live
            self.update()

    def set_paused(self, paused: bool) -> None:
        """Pause or resume preview updates."""
        self._paused = paused

    def set_mode(self, mode: PreviewMode) -> None:
        """Switch between normal and diagnostic mode."""
        if self._mode != mode:
            self._mode = mode
            self.update()

    def set_candle_overlay_enabled(self, enabled: bool) -> None:
        """Toggle candle extraction overlay."""
        if self._show_candle_overlay != enabled:
            self._show_candle_overlay = enabled
            self.update()

    def clear(self) -> None:
        """Clear all preview state."""
        self._image = None
        self._live = False
        self._paused = False
        self._chart_bounds = None
        self._candles = ()
        self._data_quality = None
        self._detection_status = DetectionStatus.MISSING
        self._detection_confidence = 0.0
        self._fps = 0.0
        self._capture_latency_ms = 0.0
        self._processing_latency_ms = 0.0
        self._frame_timestamp = ""
        self._resolution = ""
        self.update()

    def begin_manual_selection(self) -> None:
        """Enable manual chart region selection mode."""
        self._selecting = True
        self._selection_start = None
        self._selection_rect = None
        self.setCursor(Qt.CursorShape.CrossCursor)

    def cancel_manual_selection(self) -> None:
        """Cancel manual selection mode."""
        self._selecting = False
        self._selection_start = None
        self._selection_rect = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    # -- Mouse interaction for manual selection ---------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Begin manual region selection."""
        if not self._selecting or event.button() != Qt.MouseButton.LeftButton:
            return
        self._selection_start = event.pos()
        self._selection_rect = None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Update selection rectangle."""
        if not self._selecting or self._selection_start is None:
            return
        self._selection_rect = QRect(self._selection_start, event.pos()).normalized()
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Finalize selection."""
        if not self._selecting or event.button() != Qt.MouseButton.LeftButton:
            return
        if self._selection_rect is not None and not self._selection_rect.isEmpty():
            # Convert from widget coordinates to image coordinates
            if self._image is not None:
                target = self._fit_rect()
                img_rect = self._widget_to_image_rect(self._selection_rect, target)
                if not img_rect.isEmpty():
                    self.regionSelected.emit(img_rect)
        self.cancel_manual_selection()

    def _widget_to_image_rect(self, widget_rect: QRect, target: QRect) -> QRect:
        """Convert widget coordinates to image coordinates."""
        if self._image is None or self._image.isNull():
            return QRect()

        sx = self._image.width() / target.width()
        sy = self._image.height() / target.height()

        x = int((widget_rect.x() - target.x()) * sx)
        y = int((widget_rect.y() - target.y()) * sy)
        w = int(widget_rect.width() * sx)
        h = int(widget_rect.height() * sy)

        return QRect(x, y, w, h).intersected(
            QRect(0, 0, self._image.width(), self._image.height())
        )

    # -- Painting ---------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802
        """Render preview with overlays."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#070C11"))

        if self._image is None or self._image.isNull():
            self._paint_empty(painter)
            painter.end()
            return

        if self._mode == PreviewMode.NORMAL:
            self._paint_normal_mode(painter)
        else:
            self._paint_diagnostic_mode(painter)

        painter.end()

    def _paint_normal_mode(self, painter: QPainter) -> None:
        """Paint normal preview with chart outline."""
        target = self._fit_rect()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(target, self._image)

        # Chart detection outline
        if self._chart_bounds is not None:
            self._paint_chart_outline(painter, target)

        # Candle overlay (optional)
        if self._show_candle_overlay and self._candles:
            self._paint_candle_overlay(painter, target)

        # Manual selection overlay
        if self._selecting and self._selection_rect is not None:
            self._paint_selection_overlay(painter)

        # Status badges and metrics
        if self._show_metrics:
            self._paint_status_badge(painter, target)
            self._paint_metrics(painter, target)
            self._paint_detection_status(painter, target)

    def _paint_diagnostic_mode(self, painter: QPainter) -> None:
        """Paint split-screen diagnostic view."""
        # For Phase 8+: split view showing original + processed
        # For now, just show normal mode with extended overlays
        self._paint_normal_mode(painter)

    def _paint_chart_outline(self, painter: QPainter, target: QRect) -> None:
        """Draw chart detection outline with color-coded status."""
        if self._chart_bounds is None or self._image is None:
            return

        # Choose color based on detection status
        if self._detection_status == DetectionStatus.SUCCESS:
            color = QColor("#00E676")  # Bright green
            alpha = 180
        elif self._detection_status == DetectionStatus.PARTIAL:
            color = QColor("#FFD740")  # Yellow
            alpha = 160
        else:
            color = QColor("#FF5252")  # Red
            alpha = 140

        # Scale bounds to fit target
        sx = target.width() / self._image.width()
        sy = target.height() / self._image.height()

        def px(img_x: float) -> float:
            return target.x() + img_x * sx

        def py(img_y: float) -> float:
            return target.y() + img_y * sy

        # Draw semi-transparent fill
        fill_color = QColor(color)
        fill_color.setAlpha(30)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill_color)
        chart_rect = QRect(
            int(px(self._chart_bounds.x0)),
            int(py(self._chart_bounds.y0)),
            int((self._chart_bounds.x1 - self._chart_bounds.x0 + 1) * sx),
            int((self._chart_bounds.y1 - self._chart_bounds.y0 + 1) * sy),
        )
        painter.drawRect(chart_rect)

        # Draw bright outline
        outline_color = QColor(color)
        outline_color.setAlpha(alpha)
        painter.setPen(QPen(outline_color, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(chart_rect)

    def _paint_candle_overlay(self, painter: QPainter, target: QRect) -> None:
        """Draw candle extraction overlays."""
        if not self._candles or self._image is None:
            return

        painter.save()
        sx = target.width() / self._image.width()
        sy = target.height() / self._image.height()

        def px(img_x: float) -> float:
            return target.x() + img_x * sx

        def py(img_y: float) -> float:
            return target.y() + img_y * sy

        for candle in self._candles:
            # Candle color
            color = COLORS["bull"] if candle.direction == "bull" else COLORS["danger"]

            # Draw wick
            wick_color = QColor(color)
            wick_color.setAlpha(200)
            painter.setPen(QPen(wick_color, 1))
            center = px((candle.x0 + candle.x1 + 1) / 2.0)
            painter.drawLine(
                int(center),
                int(py(candle.high_y)),
                int(center),
                int(py(candle.low_y + 1)),
            )

            # Draw body
            body_color = QColor(color)
            body_color.setAlpha(120)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(body_color)
            body_rect = QRect(
                int(px(candle.x0)),
                int(py(candle.body_top)),
                max(1, int((candle.x1 - candle.x0 + 1) * sx)),
                max(1, int((candle.body_bottom - candle.body_top + 1) * sy)),
            )
            painter.drawRect(body_rect)

        painter.restore()

    def _paint_selection_overlay(self, painter: QPainter) -> None:
        """Draw manual selection rectangle."""
        if self._selection_rect is None:
            return

        # Semi-transparent fill
        fill = QColor("#2196F3")
        fill.setAlpha(40)
        painter.setBrush(fill)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(self._selection_rect)

        # Bright outline
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#2196F3"), 2, Qt.PenStyle.DashLine))
        painter.drawRect(self._selection_rect)

    def _paint_empty(self, painter: QPainter) -> None:
        """Draw placeholder when no capture available."""
        rect = self.rect().adjusted(24, 24, -24, -24)
        pen = QPen(QColor("#1A2836"), 1, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawRoundedRect(rect, 12, 12)

        painter.setPen(QColor("#8194A6"))
        font = QFont(self.font())
        font.setPointSize(12)
        font.setBold(True)
        painter.setFont(font)
        title_rect = QRect(rect.left(), rect.center().y() - 42, rect.width(), 24)
        painter.drawText(
            title_rect,
            Qt.AlignmentFlag.AlignCenter,
            "No live capture",
        )

        painter.setPen(QColor("#54677A"))
        font.setPointSize(9)
        font.setBold(False)
        painter.setFont(font)
        hint_rect = QRect(rect.left() + 24, rect.center().y() - 8, rect.width() - 48, 48)
        painter.drawText(
            hint_rect,
            Qt.AlignmentFlag.AlignHCenter
            | Qt.AlignmentFlag.AlignTop
            | Qt.TextFlag.TextWordWrap,
            "Select Brave window or chart region, then start capture.",
        )

    def _paint_status_badge(self, painter: QPainter, target: QRect) -> None:
        """Draw LIVE/PAUSED/NO FEED badge."""
        if self._paused:
            label, color = "PAUSED", "#FFA726"
        elif not self._live:
            label, color = "NO FEED", "#7E91A3"
        else:
            label, color = "LIVE", COLORS["bull"]

        badge = QRect(target.x() + 12, target.y() + 12, 88, 24)
        painter.setBrush(QColor(6, 12, 17, 210))
        painter.setPen(QPen(QColor(color), 1))
        painter.drawRoundedRect(badge, 6, 6)

        painter.setBrush(QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(badge.x() + 9, badge.y() + 9, 6, 6)

        painter.setPen(QColor(color))
        font = QFont(self.font())
        font.setPointSize(8)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            badge.adjusted(20, 0, 0, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            label,
        )

    def _paint_metrics(self, painter: QPainter, target: QRect) -> None:
        """Draw FPS, latency, and resolution metrics."""
        if not self._live:
            return

        # Top-right metrics
        metrics_y = target.y() + 12
        metrics_right = target.right() - 12

        font = QFont(self.font())
        font.setPointSize(8)
        painter.setFont(font)

        # Resolution
        if self._resolution:
            painter.setPen(QColor("#8FA3B6"))
            res_rect = QRect(metrics_right - 120, metrics_y, 120, 12)
            painter.drawText(
                res_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                self._resolution,
            )
            metrics_y += 14

        # FPS
        if self._fps > 0:
            fps_color = COLORS["bull"] if self._fps >= 10 else "#FFA726"
            painter.setPen(QColor(fps_color))
            fps_rect = QRect(metrics_right - 120, metrics_y, 120, 12)
            painter.drawText(
                fps_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                f"{self._fps:.1f} FPS",
            )
            metrics_y += 14

        # Latency
        if self._capture_latency_ms > 0 or self._processing_latency_ms > 0:
            total_latency = self._capture_latency_ms + self._processing_latency_ms
            latency_color = (
                COLORS["bull"] if total_latency < 50 else "#FFA726" if total_latency < 100 else COLORS["danger"]
            )
            painter.setPen(QColor(latency_color))
            latency_rect = QRect(metrics_right - 120, metrics_y, 120, 12)
            painter.drawText(
                latency_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                f"{total_latency:.0f}ms latency",
            )

    def _paint_detection_status(self, painter: QPainter, target: QRect) -> None:
        """Draw chart detection status indicator."""
        if self._detection_status == DetectionStatus.MISSING:
            return

        # Bottom-left detection status
        status_y = target.bottom() - 32
        status_x = target.x() + 12

        # Status badge
        if self._detection_status == DetectionStatus.SUCCESS:
            label, color = "CHART DETECTED", "#00E676"
        elif self._detection_status == DetectionStatus.PARTIAL:
            label, color = "NEEDS VERIFICATION", "#FFD740"
        else:
            label, color = "DETECTION FAILED", "#FF5252"

        badge_width = 160
        badge = QRect(status_x, status_y, badge_width, 24)
        painter.setBrush(QColor(6, 12, 17, 210))
        painter.setPen(QPen(QColor(color), 1))
        painter.drawRoundedRect(badge, 6, 6)

        painter.setPen(QColor(color))
        font = QFont(self.font())
        font.setPointSize(7)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            badge.adjusted(8, 0, -8, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            label,
        )

        # Confidence score (if available)
        if self._detection_confidence > 0:
            conf_text = f"{self._detection_confidence:.0f}%"
            painter.drawText(
                badge.adjusted(8, 0, -8, 0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                conf_text,
            )

    def _fit_rect(self) -> QRect:
        """Calculate fitted image rectangle."""
        if self._image is None or self._image.isNull():
            return QRect()

        img_w = self._image.width()
        img_h = self._image.height()
        widget_w = self.width()
        widget_h = self.height()

        scale = min(widget_w / img_w, widget_h / img_h)
        scaled_w = int(img_w * scale)
        scaled_h = int(img_h * scale)

        x = (widget_w - scaled_w) // 2
        y = (widget_h - scaled_h) // 2

        return QRect(x, y, scaled_w, scaled_h)


class PreviewControlPanel(QWidget):
    """Control panel for preview widget with pause/mode/overlay toggles."""

    pauseToggled = Signal(bool)
    modeChanged = Signal(PreviewMode)
    candleOverlayToggled = Signal(bool)
    manualSelectionRequested = Signal()
    fullscreenRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # Pause/Resume button
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setCheckable(True)
        self.pause_btn.setProperty("role", "ghost")
        self.pause_btn.clicked.connect(self._on_pause_clicked)
        layout.addWidget(self.pause_btn)

        # Mode selector
        layout.addWidget(QLabel("Mode:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Normal", PreviewMode.NORMAL)
        self.mode_combo.addItem("Diagnostic", PreviewMode.DIAGNOSTIC)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        layout.addWidget(self.mode_combo)

        # Candle overlay toggle
        self.candle_check = QCheckBox("Candle overlay")
        self.candle_check.toggled.connect(self.candleOverlayToggled.emit)
        layout.addWidget(self.candle_check)

        layout.addStretch(1)

        # Manual selection button
        self.select_btn = QPushButton("Select region")
        self.select_btn.setProperty("role", "ghost")
        self.select_btn.clicked.connect(self.manualSelectionRequested.emit)
        layout.addWidget(self.select_btn)

        # Fullscreen button
        self.fullscreen_btn = QPushButton("⛶")
        self.fullscreen_btn.setProperty("role", "ghost")
        self.fullscreen_btn.setToolTip("Fullscreen preview")
        self.fullscreen_btn.clicked.connect(self.fullscreenRequested.emit)
        layout.addWidget(self.fullscreen_btn)

    def _on_pause_clicked(self, checked: bool) -> None:
        self.pause_btn.setText("Resume" if checked else "Pause")
        self.pauseToggled.emit(checked)

    def _on_mode_changed(self, index: int) -> None:
        mode = self.mode_combo.itemData(index)
        if mode is not None:
            self.modeChanged.emit(mode)


class FullscreenPreviewDialog(QDialog):
    """Fullscreen preview dialog."""

    def __init__(self, preview_widget: EnhancedPreviewWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Live Capture Preview")
        self.setModal(False)
        self.resize(1280, 720)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Clone preview state (simplified - real impl would share worker)
        self._preview = EnhancedPreviewWidget()
        layout.addWidget(self._preview)

        # ESC to close
        self.setWindowFlags(Qt.WindowType.Window)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)
