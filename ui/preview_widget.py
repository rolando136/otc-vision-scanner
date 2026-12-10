"""Image preview of the captured chart region with live/stale overlay.

Enhanced with Phase 8+ features:
- Chart detection status overlay (green/yellow/red)
- FPS and latency metrics display
- Detection confidence scoring
- Paused state support
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from analysis.candle_extraction import Candle
from analysis.chart_detection import ChartBounds
from ui.theme import COLORS


class PreviewWidget(QWidget):
    """Displays the latest captured frame, scaled to fit, with diagnostics."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._image: QImage | None = None
        self._live = False
        self._stale = False
        self._paused = False
        self._meta = ""
        self._resolution = ""
        self._age = 0.0
        self._overlay_bounds: ChartBounds | None = None
        self._overlay_candles: tuple[Candle, ...] = ()
        
        # Phase 8+ enhancements: metrics display
        self._fps = 0.0
        self._capture_latency_ms = 0.0
        self._processing_latency_ms = 0.0
        self._detection_confidence = 0.0
        self._detection_status = "missing"  # "success", "partial", "missing"

    # -- public API -------------------------------------------------------
    def set_frame(
        self,
        image: QImage,
        *,
        resolution: str,
        meta: str,
        fps: float = 0.0,
        capture_latency_ms: float = 0.0,
        processing_latency_ms: float = 0.0,
    ) -> None:
        """Update displayed frame with optional metrics."""
        if self._paused:
            return
        self._image = image
        self._resolution = resolution
        self._meta = meta
        self._fps = fps
        self._capture_latency_ms = capture_latency_ms
        self._processing_latency_ms = processing_latency_ms
        self.update()

    def set_overlay(self, bounds: ChartBounds | None, candles: tuple[Candle, ...] = ()) -> None:
        """Update chart detection and candle overlay."""
        self._overlay_bounds = bounds
        self._overlay_candles = tuple(candles)
        
        # Compute detection status and confidence
        if bounds is not None:
            self._detection_confidence = bounds.confidence * 100.0
            if bounds.confidence >= 0.70:
                self._detection_status = "success"
            elif bounds.confidence >= 0.30:
                self._detection_status = "partial"
            else:
                self._detection_status = "missing"
        else:
            self._detection_status = "missing"
            self._detection_confidence = 0.0
        
        self.update()

    def clear_overlay(self) -> None:
        if self._overlay_bounds is not None or self._overlay_candles:
            self._overlay_bounds = None
            self._overlay_candles = ()
            self._detection_status = "missing"
            self._detection_confidence = 0.0
            self.update()

    def set_live(self, live: bool) -> None:
        if self._live != live:
            self._live = live
            self.update()

    def set_stale(self, stale: bool, age: float = 0.0) -> None:
        if self._stale != stale or abs(age - self._age) > 0.05:
            self._stale = stale
            self._age = age
            self.update()

    def set_paused(self, paused: bool) -> None:
        """Pause or resume preview updates."""
        self._paused = paused
        self.update()

    def clear(self) -> None:
        self._image = None
        self._live = False
        self._stale = False
        self._paused = False
        self._meta = ""
        self._overlay_bounds = None
        self._overlay_candles = ()
        self._fps = 0.0
        self._capture_latency_ms = 0.0
        self._processing_latency_ms = 0.0
        self._detection_status = "missing"
        self._detection_confidence = 0.0
        self.update()

    # -- painting ---------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#070C11"))

        if self._image is None or self._image.isNull():
            self._paint_empty(painter)
            painter.end()
            return

        target = self._fit_rect()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(target, self._image)
        self._paint_overlay(painter, target)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(COLORS["border"]), 1))
        painter.drawRect(target.adjusted(0, 0, -1, -1))

        self._paint_status_badge(painter, target)
        self._paint_meta(painter, target)

        if self._stale:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            pen = QPen(QColor(COLORS["danger"]), 2)
            painter.setPen(pen)
            painter.drawRect(target.adjusted(1, 1, -2, -2))
        painter.end()

    def _fit_rect(self) -> QRect:
        assert self._image is not None
        margin = 10
        available = self.rect().adjusted(margin, margin, -margin, -margin)
        size: QSize = self._image.size().scaled(
            available.size(), Qt.AspectRatioMode.KeepAspectRatio
        )
        x = available.x() + (available.width() - size.width()) // 2
        y = available.y() + (available.height() - size.height()) // 2
        return QRect(x, y, size.width(), size.height())

    def _paint_overlay(self, painter: QPainter, target: QRect) -> None:
        bounds = self._overlay_bounds
        if bounds is None or self._image is None or self._image.isNull():
            return
        image_w = max(1, self._image.width())
        image_h = max(1, self._image.height())
        sx = target.width() / image_w
        sy = target.height() / image_h

        def px(x: float) -> float:
            return target.x() + x * sx

        def py(y: float) -> float:
            return target.y() + y * sy

        painter.save()
        painter.setClipRect(target)

        # Phase 8+ enhancement: color-coded chart detection outline
        # Green = success (confidence ≥ 0.70)
        # Yellow = partial (confidence 0.30-0.70)
        # Red = missing (confidence < 0.30)
        if self._detection_status == "success":
            outline_color = QColor("#00E676")  # Bright green
            fill_alpha = 25
            outline_width = 2.0
        elif self._detection_status == "partial":
            outline_color = QColor("#FFD740")  # Yellow
            fill_alpha = 20
            outline_width = 2.0
        else:
            outline_color = QColor("#FF5252")  # Red
            fill_alpha = 15
            outline_width = 1.5

        # Draw semi-transparent fill
        fill_color = QColor(outline_color)
        fill_color.setAlpha(fill_alpha)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill_color)
        plot = QRect(
            int(px(bounds.x)),
            int(py(bounds.y)),
            max(1, int(bounds.w * sx)),
            max(1, int(bounds.h * sy)),
        )
        painter.drawRect(plot)

        # Draw grid lines (subtle)
        grid_pen = QPen(QColor(120, 210, 200, 50), 1)
        painter.setPen(grid_pen)
        for gx in bounds.grid_x:
            x = px(gx)
            painter.drawLine(int(x), target.y(), int(x), target.bottom())
        for gy in bounds.grid_y:
            y = py(gy)
            painter.drawLine(target.x(), int(y), target.right(), int(y))

        # Draw bright outline with status color
        outline_color.setAlpha(200)
        plot_pen = QPen(outline_color, outline_width)
        painter.setPen(plot_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(plot)

        for candle in self._overlay_candles:
            color = COLORS["bull"] if candle.direction == "bull" else COLORS["danger"]
            wick = QColor(color)
            wick.setAlpha(230)
            painter.setPen(QPen(wick, 1))
            center = px((candle.x0 + candle.x1 + 1) / 2.0)
            painter.drawLine(
                int(center), int(py(candle.high_y)), int(center), int(py(candle.low_y + 1))
            )
            body = QColor(color)
            body.setAlpha(150)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(body)
            body_rect = QRect(
                int(px(candle.x0)),
                int(py(candle.body_top)),
                max(1, int((candle.x1 - candle.x0 + 1) * sx)),
                max(1, int((candle.body_bottom - candle.body_top + 1) * sy)),
            )
            painter.drawRect(body_rect)

        painter.restore()

    def _paint_empty(self, painter: QPainter) -> None:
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
            "Select the Brave window or a chart region,\nthen start scanning.",
        )

    def _paint_status_badge(self, painter: QPainter, target: QRect) -> None:
        # Phase 8+ enhancement: Show LIVE/PAUSED/NO FEED status
        if self._paused:
            label, color = "PAUSED", "#FFA726"
        elif not self._live:
            label, color = "NO LIVE FEED", "#7E91A3"
        elif self._stale:
            label, color = f"STALE \u00b7 {self._age:.1f}s", COLORS["danger"]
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
            label.upper(),
        )

        # Phase 8+ enhancement: Display FPS, latency, and resolution metrics
        font.setPointSize(8)
        font.setBold(False)
        painter.setFont(font)
        
        metrics_x = target.right() - 140
        metrics_y = target.y() + 14
        
        # Resolution
        if self._resolution:
            painter.setPen(QColor("#8FA3B6"))
            painter.drawText(
                metrics_x, metrics_y,
                self._resolution,
            )
            metrics_y += 15
        
        # FPS (green if ≥10, yellow if 5-10, red if <5)
        if self._fps > 0:
            if self._fps >= 10:
                fps_color = COLORS["bull"]
            elif self._fps >= 5:
                fps_color = "#FFA726"
            else:
                fps_color = COLORS["danger"]
            painter.setPen(QColor(fps_color))
            painter.drawText(
                metrics_x, metrics_y,
                f"{self._fps:.1f} FPS",
            )
            metrics_y += 15
        
        # Total latency (green if <50ms, yellow if <100ms, red if ≥100ms)
        total_latency = self._capture_latency_ms + self._processing_latency_ms
        if total_latency > 0:
            if total_latency < 50:
                latency_color = COLORS["bull"]
            elif total_latency < 100:
                latency_color = "#FFA726"
            else:
                latency_color = COLORS["danger"]
            painter.setPen(QColor(latency_color))
            painter.drawText(
                metrics_x, metrics_y,
                f"{total_latency:.0f}ms",
            )
        
        # Phase 8+ enhancement: Chart detection status indicator
        if self._live and self._detection_status != "missing":
            status_y = target.bottom() - 38
            status_x = target.x() + 12
            
            if self._detection_status == "success":
                status_label = "CHART DETECTED"
                status_color = "#00E676"  # Green
            elif self._detection_status == "partial":
                status_label = "NEEDS VERIFICATION"
                status_color = "#FFD740"  # Yellow
            else:
                status_label = "DETECTION FAILED"
                status_color = "#FF5252"  # Red
            
            status_badge = QRect(status_x, status_y, 180, 24)
            painter.setBrush(QColor(6, 12, 17, 210))
            painter.setPen(QPen(QColor(status_color), 1))
            painter.drawRoundedRect(status_badge, 6, 6)
            
            painter.setPen(QColor(status_color))
            font.setPointSize(7)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                status_badge.adjusted(8, 0, -60, 0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                status_label,
            )
            
            # Show confidence score
            if self._detection_confidence > 0:
                painter.drawText(
                    status_badge.adjusted(0, 0, -8, 0),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                    f"{self._detection_confidence:.0f}%",
                )

    def _paint_meta(self, painter: QPainter, target: QRect) -> None:
        if not self._meta:
            return
        strip = QRect(target.x(), target.bottom() - 26, target.width(), 26)
        painter.fillRect(strip, QColor(6, 11, 16, 205))
        painter.setPen(QColor("#93A7BA"))
        font = QFont(self.font())
        font.setPointSize(8)
        painter.setFont(font)
        painter.drawText(
            strip.adjusted(10, 0, -10, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._meta,
        )


class ThrottledRepaint:
    """Helper retained for future high-FPS rendering paths (Phase 3+)."""

    def __init__(self, widget: QWidget, hz: int = 20) -> None:
        self.widget = widget
        self._timer = QTimer(widget)
        self._timer.setInterval(max(1, int(1000 / max(1, hz))))
        self._timer.timeout.connect(widget.update)
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
