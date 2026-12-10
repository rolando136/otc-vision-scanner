"""Price calibration math and validation tests."""

from __future__ import annotations

import math

import pytest

from analysis.chart_detection import ChartBounds
from analysis.price_calibration import CalibrationError, PriceCalibration

BOUNDS = ChartBounds(x=40, y=20, w=560, h=320, method="test", confidence=0.9)


def test_linear_mapping_round_trip() -> None:
    scale = PriceCalibration(y_top=20, price_top=1.1000, y_bottom=339, price_bottom=1.0900)
    assert scale.slope < 0
    assert scale.price_at(20) == pytest.approx(1.1000)
    assert scale.price_at(339) == pytest.approx(1.0900)
    midpoint = (20 + 339) / 2
    assert scale.price_at(midpoint) == pytest.approx(1.0950)
    for y in (35.0, 180.0, 300.0):
        assert scale.y_at(scale.price_at(y)) == pytest.approx(y)


def test_from_fractions_uses_plot_bounds() -> None:
    scale = PriceCalibration.from_fractions(
        BOUNDS, price_top=1.0862, price_bottom=1.0842
    )
    assert scale.y_top == pytest.approx(BOUNDS.y)
    assert scale.y_bottom == pytest.approx(BOUNDS.y + BOUNDS.h - 1)
    assert scale.price_per_pixel > 0
    assert scale.uncertainty(2.0) == pytest.approx(scale.price_per_pixel * 2.0)


def test_invalid_anchor_orders_are_rejected() -> None:
    with pytest.raises(CalibrationError):
        PriceCalibration(y_top=10, price_top=1.0, y_bottom=300, price_bottom=2.0)
    with pytest.raises(CalibrationError):
        PriceCalibration(y_top=10, price_top=1.0, y_bottom=300, price_bottom=1.0)
    with pytest.raises(CalibrationError):
        PriceCalibration(y_top=10, price_top=1.0, y_bottom=300, price_bottom=-1.0)
    with pytest.raises(CalibrationError):
        PriceCalibration(y_top=100, price_top=1.0, y_bottom=105, price_bottom=0.9)
    with pytest.raises(CalibrationError):
        PriceCalibration(y_top=float("nan"), price_top=1.0, y_bottom=300, price_bottom=0.9)


def test_inverted_fractions_rejected() -> None:
    with pytest.raises(CalibrationError):
        PriceCalibration.from_fractions(
            BOUNDS,
            price_top=1.1,
            price_bottom=1.0,
            top_fraction=0.8,
            bottom_fraction=0.2,
        )


def test_tiny_plot_cannot_be_calibrated() -> None:
    with pytest.raises(CalibrationError):
        PriceCalibration.from_fractions(
            ChartBounds(0, 0, 100, 10, "test", 0.5),
            price_top=1.1,
            price_bottom=1.0,
        )


def test_describe_marks_estimate() -> None:
    scale = PriceCalibration(y_top=20, price_top=1.1000, y_bottom=339, price_bottom=1.0900)
    text = scale.describe()
    assert "estimated" in text
    assert math.isfinite(scale.pixels_per_price_unit)
