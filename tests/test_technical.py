"""Visible-candle technical and expiration-profile tests (Phase 5)."""

from __future__ import annotations

from analysis.pipeline import CalibrationSpec, analyze_frame
from analysis.technical import (
    MIN_TECH_CANDLES,
    analyze_technical,
    technical_from_candles,
)
from tests.synthetic import default_candles, make_chart
from tests.test_indicators import _candles


def test_technical_requires_minimum_visible_history() -> None:
    assert MIN_TECH_CANDLES == 4
    assert technical_from_candles(_candles([1.0, 2.0, 1.5])) is None


def test_five_expiration_profiles_are_bounded_and_explicit() -> None:
    closes = [10, 11, 12, 11, 13, 14, 13, 15, 16, 15, 17, 18]
    result = technical_from_candles(_candles([float(item) for item in closes]))
    assert result is not None
    assert [item.seconds for item in result.strategies] == [5, 10, 15, 30, 60]
    assert all(item.direction in {"bullish", "bearish", "neutral"} for item in result.strategies)
    assert all(0 <= item.strength <= 100 for item in result.strategies)
    assert all("CALL" not in item.direction and "PUT" not in item.direction for item in result.strategies)
    assert "not a claim about the real candle period" in result.strategies[-1].caveat
    assert result.source_label == "relative pixel units"
    assert any("No calibration" in note for note in result.notes)


def test_horizons_are_visible_candle_counts_not_clock_timeframes() -> None:
    result = technical_from_candles(_candles([float(item) for item in range(1, 17)]))
    assert result is not None
    assert [(item.key, item.window_preferred) for item in result.horizons] == [
        ("short", 6),
        ("medium", 12),
        ("long", 24),
    ]
    assert result.horizons[0].window_used == 6
    assert result.horizons[1].window_used == 12
    assert result.horizons[2].window_used == 16


def test_focused_expiration_set_is_respected() -> None:
    result = technical_from_candles(
        _candles([float(item) for item in range(1, 13)]), expirations=[15]
    )
    assert result is not None
    assert [item.seconds for item in result.strategies] == [15]


def test_analysis_adapter_uses_calibrated_prices_or_relative_pixels() -> None:
    frame, _ = make_chart()
    relative = analyze_frame(frame)
    relative_result = analyze_technical(relative)
    assert relative_result is not None
    assert relative_result.source_label == "relative pixel units"

    spec = CalibrationSpec(price_top=1.1, price_bottom=1.09, expected_size=(640, 400))
    calibrated = analyze_frame(frame, spec=spec)
    calibrated_result = analyze_technical(calibrated)
    assert calibrated_result is not None
    assert calibrated_result.source_label == "estimated prices"
    assert any("estimated" in note.lower() for note in calibrated_result.notes)


def test_suppressed_or_too_short_chart_returns_no_technical_read() -> None:
    frame, _ = make_chart(candles=default_candles(count=3))
    result = analyze_frame(frame)
    assert result.suppressed or result.candle_count < MIN_TECH_CANDLES
    assert analyze_technical(result) is None
