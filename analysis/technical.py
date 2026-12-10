"""Technical reads over visible candles (Phase 5).

This module answers "what do the measurements agree on?" for several candidate
expiration horizons. It deliberately does **not** produce CALL/PUT signals,
win probabilities or a confluence score: that belongs to Phase 6, after the
signal engine and its hard filters have been approved.

Two honesty rules shape the design:

* A candle period is unknown. Horizons therefore count *visible candles*
  (short / medium / long), never wall-clock timeframes.
* An expiration read is a sensitivity profile, not a prediction. Five standard
  expirations are reported as bullish / bearish / neutral bias with evidence.
  The 60-second read of a chart with eight visible candles is explicitly marked
  as short-history-limited instead of pretending to see more context.

When prices are calibrated the adapter uses the estimated prices. Without
calibration it uses relative pixel units; direction and shape remain valid,
but absolute levels are not displayed as prices.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from analysis.indicators import (
    CandleValue,
    TrendStructure,
    average_true_range,
    bollinger_bands,
    clamp,
    exponential_moving_average,
    macd,
    momentum_score,
    normalized_slope,
    relative_strength_index,
    trend_structure,
)
from analysis.pipeline import ChartAnalysis
from config import EXPIRATIONS

MIN_TECH_CANDLES = 4

HORIZONS: tuple[tuple[str, str, int], ...] = (
    ("short", "Short", 6),
    ("medium", "Medium", 12),
    ("long", "Long", 24),
)


@dataclass(frozen=True)
class PeriodSet:
    """Adaptive indicator periods so short visible histories can still be read."""

    fast: int
    slow: int
    rsi: int
    macd_fast: int
    macd_slow: int
    macd_signal: int
    bollinger: int
    atr: int
    slope: int

    def describe(self) -> str:
        return (
            f"EMA {self.fast}/{self.slow} \u00b7 RSI {self.rsi} \u00b7 "
            f"MACD {self.macd_fast}/{self.macd_slow}/{self.macd_signal} \u00b7 "
            f"BB {self.bollinger} \u00b7 ATR {self.atr}"
        )


@dataclass(frozen=True)
class IndicatorSet:
    """Latest values of every indicator, plus the swing-structure read."""

    periods: PeriodSet
    ema_fast: float | None
    ema_slow: float | None
    rsi: float | None
    macd_line: float | None
    macd_signal: float | None
    macd_hist: float | None
    atr: float | None
    atr_pct: float | None
    bb_middle: float | None
    bb_upper: float | None
    bb_lower: float | None
    bb_position: float | None
    slope_pct: float | None
    structure: TrendStructure
    momentum: float

    @property
    def ema_state(self) -> str:
        if self.ema_fast is None or self.ema_slow is None:
            return "insufficient"
        delta = self.ema_fast - self.ema_slow
        if delta > 0:
            return "fast above slow"
        if delta < 0:
            return "fast below slow"
        return "flat"

    @property
    def rsi_state(self) -> str:
        if self.rsi is None:
            return "insufficient"
        if self.rsi >= 70.0:
            return "stretched high"
        if self.rsi >= 55.0:
            return "bullish side"
        if self.rsi <= 30.0:
            return "stretched low"
        if self.rsi <= 45.0:
            return "bearish side"
        return "balanced"

    @property
    def macd_state(self) -> str:
        if self.macd_hist is None:
            return "insufficient"
        if self.macd_hist > 0:
            return "positive histogram"
        if self.macd_hist < 0:
            return "negative histogram"
        return "flat histogram"


@dataclass(frozen=True)
class HorizonRead:
    """One visible-candle horizon (short / medium / long)."""

    key: str
    label: str
    window_used: int
    window_preferred: int
    direction: str
    strength: float
    evidence: tuple[str, ...]
    detail: str
    indicators: IndicatorSet

    @property
    def available(self) -> bool:
        return self.direction != "unavailable"

    @property
    def coverage(self) -> float:
        return min(1.0, self.window_used / max(1, self.window_preferred))


@dataclass(frozen=True)
class ExpirationRead:
    """Bias assessment for one standard expiration. Never a trade instruction."""

    seconds: int
    name: str
    direction: str  # bullish / bearish / neutral / unavailable
    strength: float  # 0..100, evidence weighting, not a probability
    window_used: int
    window_preferred: int
    evidence: tuple[str, ...]
    caveat: str

    @property
    def available(self) -> bool:
        return self.direction != "unavailable"

    @property
    def label(self) -> str:
        return f"{self.seconds}s"

    @property
    def coverage(self) -> float:
        return min(1.0, self.window_used / max(1, self.window_preferred))


@dataclass(frozen=True)
class TechnicalSnapshot:
    """Complete technical read for one analyzed visible chart."""

    candle_count: int
    source_label: str
    primary: IndicatorSet
    horizons: tuple[HorizonRead, ...]
    strategies: tuple[ExpirationRead, ...]
    agreement: str
    notes: tuple[str, ...]
    bullish_horizons: int
    bearish_horizons: int
    neutral_horizons: int

    @property
    def sufficient(self) -> bool:
        return self.candle_count >= MIN_TECH_CANDLES

    @property
    def ema_state(self) -> str:
        return self.primary.ema_state

    @property
    def rsi_state(self) -> str:
        return self.primary.rsi_state

    @property
    def macd_state(self) -> str:
        return self.primary.macd_state

    @property
    def structure(self) -> TrendStructure:
        return self.primary.structure


@dataclass(frozen=True)
class _Profile:
    seconds: int
    name: str
    window: int
    weights: tuple[tuple[str, float], ...]


# The profiles shift emphasis from recent momentum to broader structure. They
# are sensitivity profiles over visible candles, not mappings from seconds to a
# known candle duration.
_EXPIRATION_PROFILES: tuple[_Profile, ...] = (
    _Profile(
        5,
        "Momentum impulse",
        5,
        (
            ("momentum", 0.35),
            ("ema", 0.20),
            ("macd", 0.20),
            ("rsi", 0.15),
            ("structure", 0.10),
        ),
    ),
    _Profile(
        10,
        "EMA continuation",
        8,
        (
            ("ema", 0.30),
            ("macd", 0.20),
            ("momentum", 0.20),
            ("slope", 0.15),
            ("rsi", 0.15),
        ),
    ),
    _Profile(
        15,
        "MACD swing",
        12,
        (
            ("macd", 0.30),
            ("slope", 0.20),
            ("structure", 0.20),
            ("ema", 0.15),
            ("rsi", 0.15),
        ),
    ),
    _Profile(
        30,
        "Trend alignment",
        18,
        (
            ("structure", 0.30),
            ("slope", 0.30),
            ("ema", 0.25),
            ("macd", 0.10),
            ("rsi", 0.05),
        ),
    ),
    _Profile(
        60,
        "Structure & range",
        28,
        (
            ("structure", 0.35),
            ("slope", 0.30),
            ("ema", 0.15),
            ("bands", 0.10),
            ("rsi", 0.10),
        ),
    ),
)

_HORIZON_PROFILES: dict[str, tuple[tuple[str, float], ...]] = {
    "short": (
        ("momentum", 0.30),
        ("ema", 0.20),
        ("macd", 0.20),
        ("rsi", 0.15),
        ("structure", 0.15),
    ),
    "medium": (
        ("ema", 0.25),
        ("macd", 0.20),
        ("slope", 0.20),
        ("structure", 0.25),
        ("rsi", 0.10),
    ),
    "long": (
        ("structure", 0.35),
        ("slope", 0.30),
        ("ema", 0.20),
        ("bands", 0.10),
        ("rsi", 0.05),
    ),
}


def _periods(count: int) -> PeriodSet:
    if count >= 40:
        return PeriodSet(8, 21, 14, 12, 26, 9, 20, 14, 10)
    if count >= 24:
        return PeriodSet(5, 13, 12, 8, 17, 7, 12, 10, 7)
    if count >= 12:
        return PeriodSet(3, 7, 9, 5, 11, 5, 8, 7, 5)
    return PeriodSet(2, 4, 5, 3, 6, 3, 5, 5, 3)


def _last(values: Sequence[float | None]) -> float | None:
    for value in reversed(values):
        if value is not None:
            return value
    return None


def _evaluate(candles: Sequence[CandleValue]) -> IndicatorSet:
    periods = _periods(len(candles))
    closes = [candle.close for candle in candles]
    ema_fast_series = exponential_moving_average(closes, periods.fast)
    ema_slow_series = exponential_moving_average(closes, periods.slow)
    rsi_series = relative_strength_index(closes, periods.rsi)
    macd_result = macd(
        closes,
        fast=periods.macd_fast,
        slow=periods.macd_slow,
        signal=periods.macd_signal,
    )
    atr_series = average_true_range(candles, periods.atr)
    bands = bollinger_bands(closes, periods.bollinger)
    slopes = normalized_slope(closes, periods.slope)

    atr = _last(atr_series)
    mean_close = sum(closes) / len(closes) if closes else 0.0
    atr_pct = (
        (atr / abs(mean_close) * 100.0) if atr is not None and mean_close else None
    )
    upper = _last(bands.upper)
    lower = _last(bands.lower)
    close = closes[-1] if closes else None
    position = None
    if upper is not None and lower is not None and close is not None and upper > lower:
        position = clamp((close - lower) / (upper - lower), 0.0, 1.0)

    minimum = min(6, len(candles))
    structure = trend_structure(
        candles,
        lookback=min(24, len(candles)),
        minimum=minimum,
    )
    return IndicatorSet(
        periods=periods,
        ema_fast=_last(ema_fast_series),
        ema_slow=_last(ema_slow_series),
        rsi=_last(rsi_series),
        macd_line=_last(macd_result.macd),
        macd_signal=_last(macd_result.signal),
        macd_hist=_last(macd_result.histogram),
        atr=atr,
        atr_pct=atr_pct,
        bb_middle=_last(bands.middle),
        bb_upper=upper,
        bb_lower=lower,
        bb_position=position,
        slope_pct=_last(slopes),
        structure=structure,
        momentum=momentum_score(candles, lookback=min(3, len(candles))),
    )


def _votes(indicators: IndicatorSet) -> dict[str, float]:
    atr = indicators.atr
    ema_vote = 0.0
    if (
        indicators.ema_fast is not None
        and indicators.ema_slow is not None
        and atr is not None
        and atr > 0
    ):
        ema_vote = clamp((indicators.ema_fast - indicators.ema_slow) / (atr * 2.0))
    rsi_vote = 0.0 if indicators.rsi is None else clamp((indicators.rsi - 50.0) / 25.0)
    macd_vote = 0.0
    if indicators.macd_hist is not None and atr is not None and atr > 0:
        macd_vote = clamp(indicators.macd_hist / (atr * 0.60))
    slope_vote = 0.0
    if indicators.slope_pct is not None:
        denominator = max(0.01, (indicators.atr_pct or 0.0) * 0.35)
        slope_vote = clamp(indicators.slope_pct / denominator)
    bands_vote = (
        0.0
        if indicators.bb_position is None
        else clamp((indicators.bb_position - 0.5) * 2.0)
    )
    return {
        "ema": ema_vote,
        "rsi": rsi_vote,
        "macd": macd_vote,
        "slope": slope_vote,
        "bands": bands_vote,
        "structure": indicators.structure.score,
        "momentum": indicators.momentum,
    }


def _weighted_bias(
    indicators: IndicatorSet, weights: tuple[tuple[str, float], ...]
) -> float:
    votes = _votes(indicators)
    return clamp(sum(votes.get(key, 0.0) * weight for key, weight in weights))


def _direction(score: float, threshold: float = 0.12) -> str:
    if score >= threshold:
        return "bullish"
    if score <= -threshold:
        return "bearish"
    return "neutral"


def _evidence(
    indicators: IndicatorSet,
    weights: tuple[tuple[str, float], ...],
    limit: int = 3,
) -> tuple[str, ...]:
    votes = _votes(indicators)
    items: list[tuple[float, str]] = []
    for key, weight in weights:
        vote = votes.get(key, 0.0)
        contribution = abs(vote * weight)
        if contribution < 0.035:
            continue
        if key == "ema":
            arrow = "\u2191" if vote > 0 else "\u2193" if vote < 0 else "\u2192"
            text = f"EMA {indicators.periods.fast}/{indicators.periods.slow} {arrow}"
        elif key == "rsi":
            value = "—" if indicators.rsi is None else f"{indicators.rsi:.0f}"
            text = f"RSI {value}"
        elif key == "macd":
            sign = "+" if vote > 0 else "\u2212"
            text = f"MACD {sign}"
        elif key == "slope":
            value = (
                "—" if indicators.slope_pct is None else f"{indicators.slope_pct:+.2f}"
            )
            text = f"slope {value}%/bar"
        elif key == "bands":
            value = (
                "—"
                if indicators.bb_position is None
                else f"{indicators.bb_position * 100:.0f}%"
            )
            text = f"band position {value}"
        elif key == "momentum":
            text = f"recent bodies {indicators.momentum:+.2f}"
        else:
            text = f"structure {indicators.structure.label}"
        items.append((contribution, text))
    items.sort(key=lambda item: item[0], reverse=True)
    result = [text for _score, text in items[:limit]]
    if not result:
        if indicators.rsi is None and indicators.macd_hist is None:
            return ("insufficient indicator history",)
        return ("mixed or flat evidence",)
    return tuple(result)


def _horizon_read(key: str, label: str, candles: Sequence[CandleValue]) -> HorizonRead:
    preferred = next(window for name, _label, window in HORIZONS if name == key)
    used = min(len(candles), preferred)
    if used < MIN_TECH_CANDLES:
        indicators = _evaluate(candles)
        return HorizonRead(
            key=key,
            label=label,
            window_used=used,
            window_preferred=preferred,
            direction="unavailable",
            strength=0.0,
            evidence=(f"needs {MIN_TECH_CANDLES} visible candles",),
            detail=f"only {used} visible candle(s)",
            indicators=indicators,
        )
    indicators = _evaluate(candles[-used:])
    weights = _HORIZON_PROFILES[key]
    raw = _weighted_bias(indicators, weights)
    coverage = used / preferred
    strength = abs(raw) * 100.0 * (0.55 + 0.45 * coverage)
    direction = _direction(raw)
    evidence = _evidence(indicators, weights)
    detail = (
        f"{used}/{preferred} visible candles \u00b7 {indicators.structure.label} \u00b7 "
        f"{indicators.ema_state}"
    )
    return HorizonRead(
        key=key,
        label=label,
        window_used=used,
        window_preferred=preferred,
        direction=direction,
        strength=strength,
        evidence=evidence,
        detail=detail,
        indicators=indicators,
    )


def _expiration_read(
    profile: _Profile, candles: Sequence[CandleValue]
) -> ExpirationRead:
    used = min(len(candles), profile.window)
    if used < MIN_TECH_CANDLES:
        return ExpirationRead(
            seconds=profile.seconds,
            name=profile.name,
            direction="unavailable",
            strength=0.0,
            window_used=used,
            window_preferred=profile.window,
            evidence=(f"needs {MIN_TECH_CANDLES} visible candles",),
            caveat="Not enough visible history.",
        )
    indicators = _evaluate(candles[-used:])
    raw = _weighted_bias(indicators, profile.weights)
    coverage = used / profile.window
    strength = abs(raw) * 100.0 * (0.55 + 0.45 * coverage)
    direction = _direction(raw)
    evidence = _evidence(indicators, profile.weights)
    if coverage < 1.0:
        caveat = (
            f"short-history-limited: {used}/{profile.window} candles used; "
            "not a claim about the real candle period"
        )
    else:
        caveat = "visible-candle profile; not a trade instruction"
    return ExpirationRead(
        seconds=profile.seconds,
        name=profile.name,
        direction=direction,
        strength=strength,
        window_used=used,
        window_preferred=profile.window,
        evidence=evidence,
        caveat=caveat,
    )


def _agreement(strategies: Sequence[ExpirationRead]) -> tuple[str, int, int, int]:
    bullish = sum(1 for item in strategies if item.direction == "bullish")
    bearish = sum(1 for item in strategies if item.direction == "bearish")
    neutral = sum(1 for item in strategies if item.direction == "neutral")
    available = bullish + bearish + neutral
    if available == 0:
        return "insufficient", 0, 0, 0
    if bullish == available:
        return "aligned bullish", bullish, bearish, neutral
    if bearish == available:
        return "aligned bearish", bullish, bearish, neutral
    if bullish > bearish and bullish >= max(1, available // 2):
        return "mostly bullish", bullish, bearish, neutral
    if bearish > bullish and bearish >= max(1, available // 2):
        return "mostly bearish", bullish, bearish, neutral
    if neutral == available:
        return "neutral", bullish, bearish, neutral
    return "mixed", bullish, bearish, neutral


def technical_from_candles(
    candles: Sequence[CandleValue],
    *,
    source_label: str = "relative pixel units",
    expirations: Sequence[int] = EXPIRATIONS,
) -> TechnicalSnapshot | None:
    """Build a technical snapshot from already-prepared candle values."""
    sequence = tuple(candles)
    if len(sequence) < MIN_TECH_CANDLES:
        return None
    primary = _evaluate(sequence)
    horizons = tuple(
        _horizon_read(key, label, sequence) for key, label, _window in HORIZONS
    )
    profiles = tuple(
        profile
        for profile in _EXPIRATION_PROFILES
        if profile.seconds in set(expirations)
    )
    strategies = tuple(_expiration_read(profile, sequence) for profile in profiles)
    agreement, bullish, bearish, neutral = _agreement(strategies)
    notes: list[str] = []
    if source_label == "estimated prices":
        notes.append("Prices are estimated from the manual axis anchors.")
    else:
        notes.append(
            "No calibration: reads use relative pixel units; absolute price levels are unavailable."
        )
    if len(sequence) < 12:
        notes.append(
            f"Only {len(sequence)} visible candles; medium/long structure is limited."
        )
    return TechnicalSnapshot(
        candle_count=len(sequence),
        source_label=source_label,
        primary=primary,
        horizons=horizons,
        strategies=strategies,
        agreement=agreement,
        notes=tuple(notes),
        bullish_horizons=bullish,
        bearish_horizons=bearish,
        neutral_horizons=neutral,
    )


def _candle_values(analysis: ChartAnalysis) -> tuple[tuple[CandleValue, ...], str]:
    if analysis.has_prices and len(analysis.priced) == analysis.candle_count:
        values = tuple(
            CandleValue(
                open=item.open,
                high=item.high,
                low=item.low,
                close=item.close,
            )
            for item in analysis.priced
        )
        return values, "estimated prices"

    candles = analysis.series.candles
    bottom = max(candle.low_y for candle in candles)

    def upward(y: float) -> float:
        return float(bottom - y) + 1.0

    values = tuple(
        CandleValue(
            open=upward(candle.open_y),
            high=upward(candle.high_y),
            low=upward(candle.low_y),
            close=upward(candle.close_y),
        )
        for candle in candles
    )
    return values, "relative pixel units"


def analyze_technical(
    analysis: ChartAnalysis,
    *,
    expirations: Sequence[int] = EXPIRATIONS,
) -> TechnicalSnapshot | None:
    """Technical read for an analyzed chart, or ``None`` when unmeasurable."""
    if analysis.bounds is None or analysis.suppressed:
        return None
    if len(analysis.series.candles) < MIN_TECH_CANDLES:
        return None
    values, source_label = _candle_values(analysis)
    return technical_from_candles(
        values,
        source_label=source_label,
        expirations=expirations,
    )


def quick_candle(
    open_price: float,
    high: float,
    low: float,
    close: float,
) -> CandleValue:
    """Convenience builder used by tests and small simulations."""
    return CandleValue(open=open_price, high=high, low=low, close=close)
