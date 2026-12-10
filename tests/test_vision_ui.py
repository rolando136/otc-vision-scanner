"""Vision panel, overlay rendering and calibration dialog smoke tests."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QImage, QPainter

from analysis.pipeline import CalibrationSpec, analyze_frame
from config import AnalysisConfig
from tests.synthetic import make_chart
from ui.calibration_dialog import CalibrationDialog
from ui.preview_widget import PreviewWidget
from ui.vision_panel import VisionPanel


def _analysis():
    frame, _ = make_chart()
    return analyze_frame(
        frame,
        spec=CalibrationSpec(price_top=1.1, price_bottom=1.09, expected_size=(640, 400)),
    )


def _qimage(frame) -> QImage:
    return QImage(
        frame.data,
        int(frame.shape[1]),
        int(frame.shape[0]),
        int(frame.strides[0]),
        QImage.Format.Format_BGR888,
    ).copy()


def test_vision_panel_reports_analysis(qtbot) -> None:
    panel = VisionPanel()
    qtbot.addWidget(panel)
    analysis = _analysis()
    panel.update_analysis(analysis, calibrated=True)
    assert panel.candles_tile.value.text() == str(analysis.candle_count)
    assert panel.plot_tile.value.text() == f"{analysis.bounds.w}\u00d7{analysis.bounds.h}"
    assert panel.quality_tile.value.text() == f"{analysis.quality:.0f}"
    assert "Estimated axis mapping" in panel.calibration_label.text()

    panel.update_analysis(analysis, calibrated=True, calibration_stale=True)
    assert "stale" in panel.calibration_label.text().lower()

    panel.update_analysis(None)
    assert panel.candles_tile.value.text() == "\u2014"


def test_preview_overlay_renders_without_error(qtbot) -> None:
    frame, _ = make_chart()
    analysis = analyze_frame(frame)
    preview = PreviewWidget()
    qtbot.addWidget(preview)
    preview.resize(640, 420)
    preview.set_frame(_qimage(frame), resolution="640 \u00d7 400 px", meta="test")
    preview.set_overlay(analysis.bounds, analysis.series.candles)

    canvas = QImage(640, 420, QImage.Format.Format_ARGB32)
    canvas.fill(0)
    painter = QPainter(canvas)
    preview.render(painter, QPoint(0, 0))
    painter.end()

    assert preview._overlay_bounds is analysis.bounds
    preview.clear_overlay()
    assert preview._overlay_bounds is None


def test_calibration_dialog_values_and_validation(qtbot) -> None:
    dialog = CalibrationDialog(None, AnalysisConfig())
    qtbot.addWidget(dialog)
    dialog.top_price.setText("1.08620")
    dialog.bottom_price.setText("1.08420")
    dialog.top_fraction.setValue(0.0)
    dialog.bottom_fraction.setValue(100.0)
    values = dialog.values()
    assert values["price_top"] == pytest.approx(1.08620)
    assert values["price_bottom"] == pytest.approx(1.08420)
    assert values["bottom_fraction"] > values["top_fraction"]

    dialog.top_price.setText("not-a-number")
    with pytest.raises(ValueError):
        dialog.values()
