"""Indicator math tests (Phase 5).

These tests use hand-computable series. They verify alignment, the explicit
``None`` warm-up, and that no indicator invents values before it has history.
"""

from __future__ import annotations

import math

from analysis.indicators import (
    CandleValue,
    average_true_range,
    bollinger_bands,
    exponential_moving_average,
    linear_slope,
    macd,
    momentum_score,
    normalized_slope,
    relative_strength_index,
    simple_moving_average,
    trend_structure,
    true_ranges,
)


def _candles(closes: list[float], spread: float = 0.5) -> list[CandleValue]:
    result: list[CandleValue] = []
    previous = closes[0]
    for close in closes:
        result.append(
            CandleValue(
                open=previous,
                high=max(previous, close) + spread,
                low=min(previous, close) - spread,
                close=close,
            )
        )
        previous = close
    return result


def test_sma_is_aligned_and_has_explicit_warmup() -> None:
    result = simple_moving_average([1, 2, 3, 4, 5], 3)
    assert result[:2] == (None, None)
    assert result[2:] == (2.0, 3.0, 4.0)


def test_ema_seeds_with_sma_and_smooths() -> None:
    result = exponential_moving_average([1, 2, 3, 4, 5], 3)
    assert result[:2] == (None, None)
    assert result[2] == 2.0
    assert result[3] == 3.0
    assert result[4] == 4.0
    assert exponential_moving_average([5, 5, 5, 5], 3) == (None, None, 5.0, 5.0)


def test_rsi_reaches_extremes_and_handles_flat_data() -> None:
    rising = relative_strength_index(list(range(1, 21)), 5)
    falling = relative_strength_index(list(range(20, 0, -1)), 5)
    flat = relative_strength_index([10.0] * 10, 5)
    assert rising[-1] == 100.0
    assert falling[-1] == 0.0
    assert flat[-1] == 50.0
    assert rising[4] is None
    assert rising[5] is not None


def test_true_range_and_atr_are_measurable() -> None:
    candles = _candles([1.0, 2.0, 3.0, 2.5, 4.0])
    ranges = true_ranges(candles)
    assert ranges[0] == 1.0
    assert ranges[1] == 2.0
    atr = average_true_range(candles, 3)
    assert atr[:2] == (None, None)
    assert atr[2] is not None
    assert math.isclose(atr[2], (1.0 + 2.0 + 2.0) / 3.0)


def test_bollinger_bands_are_aligned_and_flat_for_constant_values() -> None:
    bands = bollinger_bands([10.0] * 6, 5)
    assert bands.middle[:4] == (None, None, None, None)
    assert bands.middle[4] == 10.0
    assert bands.upper[4] == 10.0
    assert bands.lower[4] == 10.0
    assert bands.bandwidth[4] == 0.0


def test_macd_is_zero_for_a_constant_series() -> None:
    result = macd([7.0] * 20, fast=3, slow=6, signal=2)
    assert all(value is None for value in result.macd[:5])
    assert result.macd[5] == 0.0
    assert result.signal[6] == 0.0
    assert result.histogram[6] == 0.0


def test_slope_recovers_a_linear_series() -> None:
    values = [1.0, 3.0, 5.0, 7.0, 9.0]
    slopes = linear_slope(values, 3)
    assert slopes[2] == 2.0
    assert slopes[3] == 2.0
    normalized = normalized_slope(values, 3)
    assert normalized[2] == 2.0 / 3.0 * 100.0


def test_trend_structure_reads_higher_and_lower_swings() -> None:
    rising = trend_structure(_candles(list(range(1, 13))), lookback=12, minimum=6)
    falling = trend_structure(_candles(list(range(12, 0, -1))), lookback=12, minimum=6)
    assert rising.direction == "bullish"
    assert rising.score > 0.5
    assert "higher highs" in rising.label
    assert falling.direction == "bearish"
    assert falling.score < -0.5


def test_insufficient_series_produces_none_not_fabricated_values() -> None:
    assert simple_moving_average([1, 2], 5) == (None, None)
    assert exponential_moving_average([1, 2], 5) == (None, None)
    assert relative_strength_index([1, 2], 5) == (None, None)
    assert macd([1, 2], 3, 6, 3).macd == (None, None)
    assert momentum_score(_candles([1.0]), 3) == 0.0
