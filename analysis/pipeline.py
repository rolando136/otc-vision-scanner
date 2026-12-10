"""Phase 2 vision pipeline: chart bounds, candles and estimated prices.

The pipeline is deliberately signal-free. It produces observations plus a
quality score and suppression reasons; no CALL/PUT decision is made here.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

from analysis.candle_extraction import Candle, CandleSeries, extract_candles
from analysis.chart_detection import ChartBounds, ChartDetectionError, as_bgr, detect_chart
from analysis.price_calibration import CalibrationError, PriceCalibration


@dataclass(frozen=True)
class CalibrationSpec:
    """User-provided axis prices, resolved against each detected plot."""

    price_top: float
    price_bottom: float
    top_fraction: float = 0.0
    bottom_fraction: float = 1.0
    expected_size: tuple[int, int] | None = None


@dataclass(frozen=True)
class PricedCandle:
    """A candle with estimated absolute prices (never claimed as exact)."""

    x0: int
    x1: int
    direction: str
    high: float
    low: float
    open: float
    close: float
    split: bool
    estimated: bool = True


@dataclass(frozen=True)
class ChartAnalysis:
    frame_size: tuple[int, int]
    bounds: ChartBounds | None
    series: CandleSeries
    calibration: PriceCalibration | None
    priced: tuple[PricedCandle, ...]
    quality: float
    suppressed: bool
    issues: tuple[str, ...] = ()
    calibration_note: str = ""
    analysis_ms: float = 0.0

    @property
    def candle_count(self) -> int:
        return len(self.series.candles)

    @property
    def has_prices(self) -> bool:
        return bool(self.priced) and self.calibration is not None

    def summary(self) -> str:
        if self.bounds is None:
            return "No chart plot detected"
        parts = [
            f"plot {self.bounds.w}\u00d7{self.bounds.h}",
            f"{self.candle_count} candles",
            f"quality {self.quality:.0f}/100",
        ]
        if self.suppressed:
            parts.append("SUPPRESSED")
        return " \u00b7 ".join(parts)


def _dedupe(items: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        text = item.strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return tuple(result)


def _priced(candles: tuple[Candle, ...], scale: PriceCalibration) -> tuple[PricedCandle, ...]:
    result: list[PricedCandle] = []
    for candle in candles:
        result.append(
            PricedCandle(
                x0=candle.x0,
                x1=candle.x1,
                direction=candle.direction,
                high=scale.price_at(candle.high_y),
                low=scale.price_at(candle.low_y),
                open=scale.price_at(candle.open_y),
                close=scale.price_at(candle.close_y),
                split=candle.split,
            )
        )
    return tuple(result)


def analyze_frame(
    frame: np.ndarray,
    *,
    spec: CalibrationSpec | None = None,
    with_prices: bool = True,
) -> ChartAnalysis:
    """Run detection, extraction and optional calibration on one frame."""
    started = time.perf_counter()
    try:
        bgr = as_bgr(frame)
    except ChartDetectionError as exc:
        analysis = ChartAnalysis(
            frame_size=(0, 0),
            bounds=None,
            series=CandleSeries((), 0.0, 0.0, 0.0, 0.0, 0, (str(exc),)),
            calibration=None,
            priced=(),
            quality=0.0,
            suppressed=True,
            issues=(str(exc),),
            analysis_ms=(time.perf_counter() - started) * 1000.0,
        )
        return analysis
    height, width = bgr.shape[:2]

    bounds = detect_chart(bgr)
    issues: list[str] = []
    series = CandleSeries((), 0.0, 0.0, 0.0, 0.0, 0, ("chart plot not found",))
    calibration: PriceCalibration | None = None
    priced: tuple[PricedCandle, ...] = ()
    calibration_note = "prices not calibrated"

    if bounds is not None:
        series = extract_candles(bgr, bounds)
        issues.extend(series.issues)
        if spec is not None and with_prices:
            if spec.expected_size is not None and tuple(spec.expected_size) != (width, height):
                calibration_note = "calibration is stale: capture size changed"
                issues.append(calibration_note)
            else:
                try:
                    calibration = PriceCalibration.from_fractions(
                        bounds,
                        price_top=spec.price_top,
                        price_bottom=spec.price_bottom,
                        top_fraction=spec.top_fraction,
                        bottom_fraction=spec.bottom_fraction,
                    )
                    priced = _priced(series.candles, calibration)
                    calibration_note = calibration.describe()
                except CalibrationError as exc:
                    calibration_note = f"calibration ignored: {exc}"
                    issues.append(calibration_note)
    else:
        issues.append("chart plot not found")

    detection_confidence = bounds.confidence if bounds is not None else 0.0
    quality = 0.45 * detection_confidence * 100.0 + 0.55 * series.quality
    suppressed = True
    if bounds is None:
        issues.append("analysis suppressed: no chart plot")
    elif bounds.confidence < 0.30:
        issues.append("analysis suppressed: chart detection confidence too low")
    elif series.count < 3:
        issues.append("analysis suppressed: fewer than 3 candles")
    elif series.quality < 45.0:
        issues.append("analysis suppressed: candle extraction quality too low")
    else:
        suppressed = False

    if suppressed:
        quality = min(quality, 55.0)
    quality = round(max(0.0, min(100.0, quality)), 1)

    analysis = ChartAnalysis(
        frame_size=(width, height),
        bounds=bounds,
        series=series,
        calibration=calibration,
        priced=priced,
        quality=quality,
        suppressed=suppressed,
        issues=_dedupe(issues),
        calibration_note=calibration_note,
        analysis_ms=(time.perf_counter() - started) * 1000.0,
    )
    return analysis
