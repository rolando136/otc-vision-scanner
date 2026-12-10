"""Chart plot-area detection tests on synthetic screenshots."""

from __future__ import annotations

import cv2
import numpy as np

from analysis.chart_detection import ChartDetectionError, as_bgr, detect_chart
from tests.synthetic import make_chart


def test_detects_gridline_plot_within_pixels() -> None:
    frame, _ = make_chart()
    bounds = detect_chart(frame)
    assert bounds is not None
    assert abs(bounds.x - 40) <= 2
    assert abs(bounds.y - 20) <= 2
    assert abs(bounds.right - (40 + 560 - 1)) <= 2
    assert abs(bounds.bottom - (20 + 320 - 1)) <= 2
    assert bounds.method == "gridlines"
    assert bounds.confidence >= 0.60
    assert bounds.usable


def test_falls_back_to_candle_extents_without_gridlines() -> None:
    frame, candles = make_chart(grid=False)
    bounds = detect_chart(frame)
    assert bounds is not None
    assert bounds.method == "candle-extent"
    left = min(c.center - c.width // 2 for c in candles)
    right = max(c.center + c.width // 2 for c in candles)
    assert bounds.x <= left
    assert bounds.right >= right


def test_blank_screenshot_is_reported_as_no_chart() -> None:
    frame = np.full((300, 400, 3), 20, dtype=np.uint8)
    assert detect_chart(frame) is None


def test_bgra_input_matches_bgr() -> None:
    frame, _ = make_chart()
    bgra = cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA)
    bounds_bgr = detect_chart(frame)
    bounds_bgra = detect_chart(bgra)
    assert bounds_bgr is not None and bounds_bgra is not None
    assert bounds_bgr.as_rect() == bounds_bgra.as_rect()


def test_as_bgr_rejects_empty_and_bad_shapes() -> None:
    try:
        as_bgr(np.zeros((0, 0, 3), dtype=np.uint8))
    except ChartDetectionError:
        pass
    else:  # pragma: no cover
        raise AssertionError("empty frame must be rejected")
    try:
        as_bgr(np.zeros((10, 10, 2), dtype=np.uint8))
    except ChartDetectionError:
        pass
    else:  # pragma: no cover
        raise AssertionError("two-channel frame must be rejected")
