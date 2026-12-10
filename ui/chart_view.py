"""Reconstructed candle chart for Phase 3.

Phase 2 extracts candles from the screenshot. Phase 3 draws those candles in
their own chart, either as a clean reconstruction or over the source pixels at
reduced opacity ("compare" mode). Nothing here is synthetic: the view only
renders candles that were measured in the current frame, and it states the
estimated axis / pixel units explicitly.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from analysis.chart_detection import ChartBounds
from analysis.pipeline import ChartAnalysis
from analysis.reconstruction import ReconstructionReport
from ui.theme import COLORS

AXIS_GUTTER = 66
TOP_PAD = 12
BOTTOM_PAD = 20
RIGHT_PAD = 14


def _format_price(value: float) -> str:
    if not math.isfinite(value):
        return "\u2014"
    magnitude = abs(value)
    if magnitude >= 100:
        return f"{value:.2f}"
    if magnitude >= 10:
        return f"{value:.3f}"
    if magnitude >= 1:
        return f"{value:.5f}"
    return f"{value:.6g}"


class ChartView(QWidget):
    """Renders extracted candles, optionally over the original pixels."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._analysis: ChartAnalysis | None = None
        self._report: ReconstructionReport | None = None
        self._source: QImage | None = None
        self._compare = False

    # -- public API -------------------------------------------------------
    def set_analysis(
        self,
        analysis: ChartAnalysis | None,
        report: ReconstructionReport | None = None,
        source: QImage | None = None,
    ) -> None:
        self._analysis = analysis
        self._report = report
        self._source = source
        self.update()

    def set_compare(self, compare: bool) -> None:
        self._compare = bool(compare)
        self.update()

    @property
    def compare_mode(self) -> bool:
        return self._compare

    def clear(self) -> None:
        self._analysis = None
        self._report = None
        self._source = None
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        return QSize(640, 240)

    # -- painting ---------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#080E14"))
        analysis = self._analysis
        if (
            analysis is None
            or analysis.bounds is None
            or not analysis.series.candles
        ):
            self._paint_empty(painter, analysis)
            painter.end()
            return
        self._paint_chart(painter, analysis)
        painter.end()

    def _paint_empty(
        self, painter: QPainter, analysis: ChartAnalysis | None
    ) -> None:
        grid_pen = QPen(QColor(COLORS["grid"]), 1)
        painter.setPen(grid_pen)
        step = 42
        for x in range(step, self.width(), step):
            painter.drawLine(x, 0, x, self.height())
        for y in range(step, self.height(), step):
            painter.drawLine(0, y, self.width(), y)

        painter.setPen(QColor("#33475A"))
        font = QFont(self.font())
        font.setPointSize(11)
        font.setBold(True)
        painter.setFont(font)
        if analysis is not None and analysis.bounds is not None:
            title = "No candles were measured in this frame"
        else:
            title = "Reconstructed candles will appear here"
        painter.drawText(
            self.rect().adjusted(0, -46, 0, 0),
            Qt.AlignmentFlag.AlignCenter,
            title,
        )

        font.setPointSize(9)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor("#566A7D"))
        hint = QRectF(
            self.width() * 0.14,
            self.height() / 2 - 8,
            self.width() * 0.72,
            48,
        )
        painter.drawText(
            hint,
            Qt.AlignmentFlag.AlignHCenter
            | Qt.AlignmentFlag.AlignTop
            | Qt.TextFlag.TextWordWrap,
            "Start scanning a visible chart. The view renders only the candles "
            "that were actually extracted, with an estimated price axis when "
            "calibration is configured.",
        )

        self._paint_badge(painter, "PIPELINE \u00b7 PHASE 3")

    def _paint_badge(self, painter: QPainter, text: str) -> None:
        badge = QRectF(self.width() - 132, 12, 118, 24)
        painter.setBrush(QColor("#0E1A22"))
        painter.setPen(QPen(QColor("#1E3A38"), 1))
        painter.drawRoundedRect(badge, 6, 6)
        painter.setPen(QColor("#57B7A7"))
        font = QFont(self.font())
        font.setPointSize(8)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)

    def _plot_rect(self) -> QRectF:
        width = max(24, self.width() - AXIS_GUTTER - RIGHT_PAD)
        height = max(24, self.height() - TOP_PAD - BOTTOM_PAD)
        return QRectF(AXIS_GUTTER, TOP_PAD, width, height)

    def _paint_chart(self, painter: QPainter, analysis: ChartAnalysis) -> None:
        bounds: ChartBounds = analysis.bounds  # type: ignore[assignment]
        plot = self._plot_rect()
        sx = plot.width() / max(1, bounds.w)
        sy = plot.height() / max(1, bounds.h)

        def px(fx: float) -> float:
            return plot.left() + (fx - bounds.x) * sx

        def py(fy: float) -> float:
            return plot.top() + (fy - bounds.y) * sy

        painter.save()
        painter.setClipRect(plot)

        if (
            self._compare
            and self._source is not None
            and not self._source.isNull()
        ):
            painter.setOpacity(0.70)
            painter.drawImage(
                plot,
                self._source,
                QRectF(float(bounds.x), float(bounds.y), float(bounds.w), float(bounds.h)),
            )
            painter.setOpacity(1.0)

        painter.setPen(QPen(QColor(COLORS["grid"]), 1))
        for gx in bounds.grid_x:
            x = px(float(gx))
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        for gy in bounds.grid_y:
            y = py(float(gy))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))

        body_alpha = 120 if self._compare else 215
        wick_alpha = 220 if self._compare else 235
        for candle in analysis.series.candles:
            color = COLORS["bull"] if candle.direction == "bull" else COLORS["bear"]
            wick = QColor(color)
            wick.setAlpha(wick_alpha)
            painter.setPen(QPen(wick, max(1.0, sx * 1.1)))
            center = px((candle.x0 + candle.x1 + 1) / 2.0)
            painter.drawLine(
                QPointF(center, py(float(candle.high_y))),
                QPointF(center, py(float(candle.low_y + 1))),
            )

            body = QRectF(
                px(float(candle.x0)),
                py(float(candle.body_top)),
                max(1.0, (candle.x1 - candle.x0 + 1) * sx),
                max(1.0, (candle.body_bottom - candle.body_top + 1) * sy),
            )
            if self._compare:
                # Outlines only, so the source pixels stay visible underneath.
                outline = QColor(color)
                outline.setAlpha(235)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(outline, 1.2))
                painter.drawRect(body)
            else:
                fill = QColor(color)
                fill.setAlpha(body_alpha)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(fill)
                painter.drawRect(body)

            if candle.split:
                outline = QColor(COLORS["warn"])
                outline.setAlpha(190)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(outline, 1, Qt.PenStyle.DashLine))
                painter.drawRect(body.adjusted(-1.5, -1.5, 1.5, 1.5))

        painter.restore()

        painter.setPen(QPen(QColor(COLORS["border"]), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(plot)

        self._paint_axis(painter, analysis, plot, py)
        self._paint_legend(painter, analysis, plot)

    def _paint_axis(
        self,
        painter: QPainter,
        analysis: ChartAnalysis,
        plot: QRectF,
        py,
    ) -> None:
        bounds: ChartBounds = analysis.bounds  # type: ignore[assignment]
        calibration = analysis.calibration
        font = QFont(self.font())
        font.setPointSize(8)
        painter.setFont(font)
        for fraction in (0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0):
            fy = bounds.y + fraction * max(1, bounds.h - 1)
            y = py(float(fy))
            painter.setPen(QPen(QColor("#22313F"), 1))
            painter.drawLine(
                QPointF(plot.left() - 5.0, y), QPointF(plot.left(), y)
            )
            if calibration is not None:
                text = _format_price(calibration.price_at(fy))
            else:
                text = f"{int(round(fy - bounds.y))} px"
            painter.setPen(QColor(COLORS["muted"]))
            painter.drawText(
                QRectF(2.0, y - 9.0, AXIS_GUTTER - 10.0, 18.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                text,
            )

    def _paint_legend(
        self, painter: QPainter, analysis: ChartAnalysis, plot: QRectF
    ) -> None:
        font = QFont(self.font())
        font.setPointSize(8)
        font.setBold(True)
        painter.setFont(font)
        if self._compare:
            text = "SOURCE + RECONSTRUCTED OUTLINES"
            color = COLORS["info"]
        else:
            text = "RECONSTRUCTED"
            color = COLORS["accent"]
        axis_note = (
            "estimated axis"
            if analysis.calibration is not None
            else "pixel axis"
        )
        text = f"{text}  \u00b7  {axis_note}"
        painter.setPen(QColor(color))
        painter.drawText(
            QRectF(plot.left() + 8.0, plot.top() + 5.0, plot.width() - 16.0, 14.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            text,
        )

        report = self._report
        if report is None:
            detail = f"{analysis.candle_count} candles \u00b7 not compared"
        else:
            detail = report.summary()
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)
        painter.setPen(QColor(COLORS["muted"]))
        painter.drawText(
            QRectF(
                plot.left() + 8.0,
                plot.bottom() - 18.0,
                plot.width() - 16.0,
                14.0,
            ),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            detail,
        )
