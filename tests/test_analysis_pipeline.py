"""End-to-end vision pipeline tests (detection + extraction + calibration)."""

from __future__ import annotations

import cv2
import numpy as np

from analysis.pipeline import CalibrationSpec, analyze_frame
from tests.synthetic import make_chart


def _good_spec() -> CalibrationSpec:
    return CalibrationSpec(
        price_top=1.1000,
        price_bottom=1.0900,
        expected_size=(640, 400),
    )


def test_good_chart_produces_priced_candles() -> None:
    frame, expected = make_chart()
    analysis = analyze_frame(frame, spec=_good_spec())

    assert not analysis.suppressed
    assert analysis.bounds is not None
    assert analysis.candle_count == len(expected)
    assert analysis.quality >= 70.0
    assert analysis.calibration is not None
    assert analysis.has_prices
    assert len(analysis.priced) == len(expected)

    for priced in analysis.priced:
        assert priced.estimated is True
        assert priced.high >= priced.low
        assert priced.high >= max(priced.open, priced.close)
        assert priced.low <= min(priced.open, priced.close)


def test_bgra_frames_are_accepted() -> None:
    frame, _ = make_chart()
    bgra = cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA)
    analysis = analyze_frame(bgra, spec=_good_spec())
    assert not analysis.suppressed
    assert analysis.candle_count == 8
    assert analysis.frame_size == (640, 400)


def test_blank_frame_is_suppressed() -> None:
    frame = np.full((300, 400, 3), 18, dtype=np.uint8)
    analysis = analyze_frame(frame)
    assert analysis.suppressed
    assert analysis.bounds is None
    assert analysis.candle_count == 0
    assert analysis.quality <= 55.0
    assert any("no chart plot" in issue for issue in analysis.issues)


def test_stale_calibration_is_ignored() -> None:
    frame, _ = make_chart()
    spec = CalibrationSpec(
        price_top=1.1000,
        price_bottom=1.0900,
        expected_size=(320, 200),
    )
    analysis = analyze_frame(frame, spec=spec)
    assert analysis.calibration is None
    assert analysis.priced == ()
    assert "stale" in analysis.calibration_note


def test_invalid_price_order_is_ignored_not_fatal() -> None:
    frame, _ = make_chart()
    spec = CalibrationSpec(price_top=1.0900, price_bottom=1.1000)
    analysis = analyze_frame(frame, spec=spec)
    assert analysis.calibration is None
    assert "calibration ignored" in analysis.calibration_note
    assert analysis.candle_count == 8  # extraction still works


def test_tiny_frame_never_raises() -> None:
    analysis = analyze_frame(np.zeros((8, 8, 3), dtype=np.uint8))
    assert analysis.suppressed
    assert analysis.frame_size == (8, 8)


def test_unscored_fraction_quality_is_bounded() -> None:
    frame, _ = make_chart()
    analysis = analyze_frame(frame)
    assert 0.0 <= analysis.quality <= 100.0
    assert analysis.calibration is None
    assert analysis.calibration_note == "prices not calibrated"
