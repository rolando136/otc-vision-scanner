"""Pure indicator functions over a visible-candle series (Phase 5).

Every function is aligned to its input: the returned tuple has exactly one
entry per input value, with ``None`` wherever the indicator cannot be computed
yet (not enough history, or a non-finite input). Nothing is extrapolated or
back-filled, so a caller can always tell which values are measured.

The candles here are observations extracted from screen pixels. They are
treated as *visible chart candles*, not as a tick feed, and no function claims
to know the real candle period.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

Aligned = tuple[float | None, ...]


@dataclass(frozen=True)
class CandleValue:
    """One candle in price-like units (estimated or relative)."""

    open: float
    high: float
    low: float
    close: float

    @property
    def body(self) -> float:
        return self.close - self.open

    @property
    def range(self) -> float:
        return self.high - self.low

    @property
    def bullish(self) -> bool:
        return self.close > self.open

    @property
    def bearish(self) -> bool:
        return self.close < self.open


@dataclass(frozen=True)
class MACDResult:
    """Aligned MACD line, signal line and histogram."""

    macd: Aligned
    signal: Aligned
    histogram: Aligned


@dataclass(frozen=True)
class BollingerBands:
    """Aligned Bollinger middle/upper/lower bands and relative width."""

    middle: Aligned
    upper: Aligned
    lower: Aligned
    bandwidth: Aligned


@dataclass(frozen=True)
class TrendStructure:
    """Swing-structure read from two consecutive halves of a window."""

    label: str
    direction: str  # bullish / bearish / neutral
    score: float  # -1.0 .. 1.0
    detail: str


def clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _clean(values: Sequence[float]) -> list[float]:
    cleaned: list[float] = []
    for value in values:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Indicator inputs must be finite numbers.")
        cleaned.append(number)
    return cleaned


def _empty(length: int) -> list[float | None]:
    return [None] * max(0, length)


def _require_period(period: int) -> None:
    if not isinstance(period, int) or period < 1:
        raise ValueError("Indicator periods must be positive integers.")


def simple_moving_average(values: Sequence[float], period: int) -> Aligned:
    """Arithmetic mean of the trailing ``period`` values."""
    _require_period(period)
    numbers = _clean(values)
    output = _empty(len(numbers))
    if len(numbers) < period:
        return tuple(output)
    running = sum(numbers[:period])
    output[period - 1] = running / period
    for index in range(period, len(numbers)):
        running += numbers[index] - numbers[index - period]
        output[index] = running / period
    return tuple(output)


def exponential_moving_average(values: Sequence[float], period: int) -> Aligned:
    """EMA seeded with the first SMA, then smoothed with 2/(period+1)."""
    _require_period(period)
    numbers = _clean(values)
    output = _empty(len(numbers))
    if len(numbers) < period:
        return tuple(output)
    seed = sum(numbers[:period]) / period
    output[period - 1] = seed
    alpha = 2.0 / (period + 1.0)
    previous = seed
    for index in range(period, len(numbers)):
        previous = previous + alpha * (numbers[index] - previous)
        output[index] = previous
    return tuple(output)


def relative_strength_index(values: Sequence[float], period: int = 14) -> Aligned:
    """Wilder RSI, aligned to the input and ``None`` before enough history."""
    _require_period(period)
    numbers = _clean(values)
    output = _empty(len(numbers))
    if len(numbers) <= period:
        return tuple(output)

    gains: list[float] = []
    losses: list[float] = []
    for index in range(1, period + 1):
        delta = numbers[index] - numbers[index - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
    average_gain = sum(gains) / period
    average_loss = sum(losses) / period

    def read(gain: float, loss: float) -> float:
        if gain <= 0.0 and loss <= 0.0:
            return 50.0
        if loss <= 0.0:
            return 100.0
        if gain <= 0.0:
            return 0.0
        strength = gain / loss
        return 100.0 - 100.0 / (1.0 + strength)

    output[period] = read(average_gain, average_loss)
    for index in range(period + 1, len(numbers)):
        delta = numbers[index] - numbers[index - 1]
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        average_gain = (average_gain * (period - 1) + gain) / period
        average_loss = (average_loss * (period - 1) + loss) / period
        output[index] = read(average_gain, average_loss)
    return tuple(output)


def true_ranges(candles: Sequence[CandleValue]) -> tuple[float, ...]:
    """True range per candle; the first candle uses high minus low."""
    ranges: list[float] = []
    previous_close: float | None = None
    for candle in candles:
        high_low = candle.high - candle.low
        if previous_close is None:
            ranges.append(max(0.0, high_low))
        else:
            ranges.append(
                max(
                    high_low,
                    abs(candle.high - previous_close),
                    abs(candle.low - previous_close),
                )
            )
        previous_close = candle.close
    return tuple(ranges)


def average_true_range(candles: Sequence[CandleValue], period: int = 14) -> Aligned:
    """Wilder ATR over true ranges."""
    _require_period(period)
    ranges = true_ranges(candles)
    output = _empty(len(ranges))
    if len(ranges) < period:
        return tuple(output)
    seed = sum(ranges[:period]) / period
    output[period - 1] = seed
    previous = seed
    for index in range(period, len(ranges)):
        previous = (previous * (period - 1) + ranges[index]) / period
        output[index] = previous
    return tuple(output)


def bollinger_bands(
    values: Sequence[float],
    period: int = 20,
    deviations: float = 2.0,
) -> BollingerBands:
    """Population-standard-deviation Bollinger bands."""
    _require_period(period)
    if not math.isfinite(deviations) or deviations <= 0:
        raise ValueError("Bollinger deviations must be a positive number.")
    numbers = _clean(values)
    middle = _empty(len(numbers))
    upper = _empty(len(numbers))
    lower = _empty(len(numbers))
    bandwidth = _empty(len(numbers))
    if len(numbers) < period:
        return BollingerBands(
            tuple(middle), tuple(upper), tuple(lower), tuple(bandwidth)
        )

    for index in range(period - 1, len(numbers)):
        window = numbers[index - period + 1 : index + 1]
        mean = sum(window) / period
        variance = sum((value - mean) ** 2 for value in window) / period
        spread = math.sqrt(max(0.0, variance)) * deviations
        middle[index] = mean
        upper[index] = mean + spread
        lower[index] = mean - spread
        bandwidth[index] = (spread * 2.0 / abs(mean) * 100.0) if mean else 0.0
    return BollingerBands(tuple(middle), tuple(upper), tuple(lower), tuple(bandwidth))


def macd(
    values: Sequence[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> MACDResult:
    """MACD line, signal EMA and histogram, all aligned to the input."""
    _require_period(fast)
    _require_period(slow)
    _require_period(signal)
    if fast >= slow:
        raise ValueError("MACD fast period must be smaller than slow period.")
    numbers = _clean(values)
    count = len(numbers)
    fast_ema = exponential_moving_average(numbers, fast)
    slow_ema = exponential_moving_average(numbers, slow)
    macd_values = _empty(count)
    first_macd: int | None = None
    for index in range(count):
        if fast_ema[index] is not None and slow_ema[index] is not None:
            macd_values[index] = fast_ema[index] - slow_ema[index]  # type: ignore[operator]
            if first_macd is None:
                first_macd = index
    if first_macd is None:
        return MACDResult(tuple(macd_values), _empty_tuple(count), _empty_tuple(count))

    compact = [float(value) for value in macd_values[first_macd:]]
    compact_signal = exponential_moving_average(compact, signal)
    signal_values = _empty(count)
    histogram = _empty(count)
    for offset, value in enumerate(compact_signal):
        if value is None:
            continue
        index = first_macd + offset
        signal_values[index] = value
        macd_value = macd_values[index]
        if macd_value is not None:
            histogram[index] = macd_value - value
    return MACDResult(tuple(macd_values), tuple(signal_values), tuple(histogram))


def _empty_tuple(length: int) -> Aligned:
    return tuple(_empty(length))


def linear_slope(values: Sequence[float], period: int) -> Aligned:
    """Least-squares slope per candle over the trailing ``period`` values."""
    _require_period(period)
    numbers = _clean(values)
    output = _empty(len(numbers))
    if len(numbers) < period:
        return tuple(output)
    if period == 1:
        for index in range(len(numbers)):
            output[index] = 0.0
        return tuple(output)
    denominator = period * (period * period - 1) / 12.0
    for index in range(period - 1, len(numbers)):
        window = numbers[index - period + 1 : index + 1]
        mean_x = (period - 1) / 2.0
        mean_y = sum(window) / period
        covariance = sum(
            (offset - mean_x) * (value - mean_y) for offset, value in enumerate(window)
        )
        output[index] = covariance / denominator
    return tuple(output)


def normalized_slope(values: Sequence[float], period: int) -> Aligned:
    """Slope as a percentage of the window mean, per candle."""
    numbers = _clean(values)
    slopes = linear_slope(numbers, period)
    output = _empty(len(numbers))
    for index, slope in enumerate(slopes):
        if slope is None:
            continue
        window = numbers[index - period + 1 : index + 1]
        mean = sum(window) / period
        output[index] = (slope / abs(mean) * 100.0) if mean else 0.0
    return tuple(output)


def trend_structure(
    candles: Sequence[CandleValue],
    lookback: int = 24,
    minimum: int = 6,
) -> TrendStructure:
    """Compare the swing highs/lows of two consecutive halves of a window."""
    if lookback < minimum:
        raise ValueError("Trend lookback must cover at least the minimum.")
    sequence = tuple(candles[-lookback:])
    if len(sequence) < minimum:
        return TrendStructure(
            "insufficient structure",
            "neutral",
            0.0,
            f"needs at least {minimum} visible candles",
        )
    half = len(sequence) // 2
    first = sequence[:half]
    second = sequence[half:]
    first_high = max(candle.high for candle in first)
    first_low = min(candle.low for candle in first)
    second_high = max(candle.high for candle in second)
    second_low = min(candle.low for candle in second)

    higher_high = second_high > first_high
    higher_low = second_low > first_low
    lower_high = second_high < first_high
    lower_low = second_low < first_low

    if higher_high and higher_low:
        structural = 1.0
        label = "higher highs + higher lows"
    elif lower_high and lower_low:
        structural = -1.0
        label = "lower highs + lower lows"
    elif higher_high and lower_low:
        structural = 0.0
        label = "range expansion"
    elif lower_high and higher_low:
        structural = 0.0
        label = "range contraction"
    else:
        structural = 0.0
        label = "mixed structure"

    span = max(candle.high for candle in sequence) - min(
        candle.low for candle in sequence
    )
    drift = (sequence[-1].close - sequence[0].close) / span if span > 0 else 0.0
    score = clamp(0.7 * structural + 0.3 * clamp(drift))
    if score >= 0.12:
        direction = "bullish"
    elif score <= -0.12:
        direction = "bearish"
    else:
        direction = "neutral"
    detail = (
        f"swing highs {'up' if higher_high else 'down' if lower_high else 'flat'}, "
        f"swing lows {'up' if higher_low else 'down' if lower_low else 'flat'}"
    )
    return TrendStructure(label, direction, score, detail)


def momentum_score(candles: Sequence[CandleValue], lookback: int = 3) -> float:
    """Body/close momentum in -1..1 over the most recent candles."""
    if not candles:
        return 0.0
    sequence = tuple(candles[-max(1, lookback) :])
    if len(sequence) < 2:
        return 0.0
    bodies: list[float] = []
    bullish = 0
    bearish = 0
    for candle in sequence:
        span = candle.range
        bodies.append((candle.close - candle.open) / span if span > 0 else 0.0)
        if candle.bullish:
            bullish += 1
        elif candle.bearish:
            bearish += 1
    average_body = sum(bodies) / len(bodies)
    direction_component = (bullish - bearish) / len(sequence)
    return clamp(0.6 * clamp(average_body * 2.0) + 0.4 * direction_component)
