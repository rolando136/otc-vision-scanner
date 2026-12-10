"""Reconstruction fidelity tests against known synthetic pixels."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from analysis.candle_extraction import CandleSeries
from analysis.pipeline import CalibrationSpec, analyze_frame
from analysis.reconstruction import compare_reconstruction
from tests.synthetic import BACKGROUND_BGR, make_chart


def _analysis(**kwargs):
    frame, expected = make_chart()
    return frame, expected, analyze_frame(frame, **kwargs)


def test_good_chart_reconstructs_faithfully() -> None:
    frame, expected, analysis = _analysis()
    report = compare_reconstruction(frame, analysis)
    assert report is not None
    assert report.matches and len(report.matches) == len(expected)
    assert report.coverage >= 0.95
    assert report.precision >= 0.90
    assert report.score >= 90.0
    assert report.usable
    assert report.matched == len(expected)
    assert report.direction_agreement == 1.0
    assert report.order_ok
    assert report.containment_ok
    assert report.calibration_error is None


def test_calibration_uncertainty_is_exposed() -> None:
    frame, _, analysis = _analysis(
        spec=CalibrationSpec(
            price_top=1.1,
            price_bottom=1.09,
            expected_size=(640, 400),
        )
    )
    report = compare_reconstruction(frame, analysis)
    assert report is not None
    assert analysis.calibration is not None
    assert report.calibration_error == pytest.approx(
        analysis.calibration.price_per_pixel
    )
    assert "axis" in report.summary()


def test_removed_source_candles_reduce_precision() -> None:
    frame, expected, analysis = _analysis()
    assert analysis is not None
    broken = frame.copy()
    for candle in expected[2:4]:
        left = candle.center - candle.width // 2
        broken[candle.high : candle.low + 1, left : left + candle.width] = (
            BACKGROUND_BGR
        )
    report = compare_reconstruction(broken, analysis)
    assert report is not None
    assert report.precision < 0.90
    assert any("outside candle colors" in issue for issue in report.issues)


def test_reordered_candles_violate_order_invariant() -> None:
    frame, _, analysis = _analysis()
    assert analysis is not None
    reversed_series = CandleSeries(
        candles=tuple(reversed(analysis.series.candles)),
        pitch=analysis.series.pitch,
        regularity=analysis.series.regularity,
        purity=analysis.series.purity,
        quality=analysis.series.quality,
        splits=analysis.series.splits,
        issues=analysis.series.issues,
    )
    broken = replace(analysis, series=reversed_series)
    report = compare_reconstruction(frame, broken)
    assert report is not None
    assert not report.order_ok
    assert not report.usable
    assert any("order" in issue for issue in report.issues)


def test_body_outside_wick_violates_containment() -> None:
    frame, _, analysis = _analysis()
    assert analysis is not None
    first = analysis.series.candles[0]
    malformed = replace(first, body_top=first.high_y - 6)
    series = CandleSeries(
        candles=(malformed,) + analysis.series.candles[1:],
        pitch=analysis.series.pitch,
        regularity=analysis.series.regularity,
        purity=analysis.series.purity,
        quality=analysis.series.quality,
        splits=analysis.series.splits,
        issues=analysis.series.issues,
    )
    broken = replace(analysis, series=series)
    report = compare_reconstruction(frame, broken)
    assert report is not None
    assert not report.containment_ok
    assert any("wick" in issue for issue in report.issues)


def test_nothing_to_compare_returns_none() -> None:
    frame = np.full((300, 400, 3), 18, dtype=np.uint8)
    analysis = analyze_frame(frame)
    assert compare_reconstruction(frame, analysis) is None


def test_frame_without_plot_overlap_returns_none() -> None:
    _, _, analysis = _analysis()
    assert analysis is not None
    tiny = np.full((8, 8, 3), 18, dtype=np.uint8)
    assert compare_reconstruction(tiny, analysis) is None
