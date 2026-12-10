"""Timestamped observations built from Phase 2–3 vision output.

An observation is one validated snapshot of the visible candles: it answers
"what did the app see, when, and how trustworthy was it". It is **not** a
market tick and it never contains invented candles. Duplicate frames are
suppressed by a geometry signature, and continuity between stored snapshots is
classified as new / continuing / jump so later phases can detect chart resets.

All values are frame-local pixels unless an estimated price is explicitly
present. Prices are ``None`` when calibration is unavailable.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any

from analysis.pipeline import ChartAnalysis
from analysis.quality import DataQuality
from analysis.reconstruction import ReconstructionReport


@dataclass(frozen=True)
class CandleObservation:
    """One candle snapshot with optional estimated prices."""

    direction: str
    open_y: int
    high_y: int
    low_y: int
    close_y: int
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    split: bool
    purity: float
    solidity: float

    @property
    def body_height(self) -> int:
        return abs(self.close_y - self.open_y) + 1

    @property
    def range_height(self) -> int:
        return self.low_y - self.high_y + 1

    @property
    def priced(self) -> bool:
        return (
            self.open is not None
            and self.high is not None
            and self.low is not None
            and self.close is not None
        )


@dataclass(frozen=True)
class Observation:
    """A validated, timestamped snapshot of the visible chart."""

    observation_id: str
    session_id: str
    captured_at: datetime
    frame_index: int
    monotonic_ts: float
    region: dict[str, int] | None
    frame_size: tuple[int, int]
    candles: tuple[CandleObservation, ...]
    quality_score: float
    quality_level: str
    usable: bool
    detection_method: str | None
    detection_confidence: float
    reconstruction_fit: float | None
    calibrated: bool
    calibration: dict[str, Any] | None
    analysis_ms: float
    continuity: str = "new"
    count_delta: int = 0
    issues: tuple[str, ...] = ()

    @property
    def candle_count(self) -> int:
        return len(self.candles)

    @property
    def prices_available(self) -> bool:
        return self.calibrated and all(candle.priced for candle in self.candles)

    def to_record(self) -> dict[str, Any]:
        """Primitive dict for SQLite serialization (no numpy objects)."""
        return {
            "observation_id": self.observation_id,
            "session_id": self.session_id,
            "captured_at": self.captured_at.isoformat(),
            "frame_index": int(self.frame_index),
            "monotonic_ts": float(self.monotonic_ts),
            "region": dict(self.region) if self.region else None,
            "frame_width": int(self.frame_size[0]),
            "frame_height": int(self.frame_size[1]),
            "candle_count": self.candle_count,
            "continuity": self.continuity,
            "count_delta": int(self.count_delta),
            "quality_score": float(self.quality_score),
            "quality_level": self.quality_level,
            "usable": bool(self.usable),
            "detection_method": self.detection_method,
            "detection_confidence": float(self.detection_confidence),
            "reconstruction_fit": (
                float(self.reconstruction_fit)
                if self.reconstruction_fit is not None
                else None
            ),
            "calibrated": bool(self.calibrated),
            "calibration": dict(self.calibration) if self.calibration else None,
            "analysis_ms": float(self.analysis_ms),
            "candles": [
                {
                    "direction": candle.direction,
                    "open_y": candle.open_y,
                    "high_y": candle.high_y,
                    "low_y": candle.low_y,
                    "close_y": candle.close_y,
                    "open": candle.open,
                    "high": candle.high,
                    "low": candle.low,
                    "close": candle.close,
                    "split": candle.split,
                    "purity": candle.purity,
                    "solidity": candle.solidity,
                }
                for candle in self.candles
            ],
            "issues": list(self.issues),
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> Observation:
        """Reconstruct an :class:`Observation` from a serialized SQLite record."""
        captured = _normalized_time(datetime.fromisoformat(str(record["captured_at"])))
        raw_candles = record.get("candles") or ()
        candles = tuple(
            CandleObservation(
                direction=str(item["direction"]),
                open_y=int(item["open_y"]),
                high_y=int(item["high_y"]),
                low_y=int(item["low_y"]),
                close_y=int(item["close_y"]),
                open=float(item["open"]) if item.get("open") is not None else None,
                high=float(item["high"]) if item.get("high") is not None else None,
                low=float(item["low"]) if item.get("low") is not None else None,
                close=float(item["close"]) if item.get("close") is not None else None,
                split=bool(item.get("split", False)),
                purity=float(item.get("purity", 0.0)),
                solidity=float(item.get("solidity", 0.0)),
            )
            for item in raw_candles
        )
        region = record.get("region")
        calibration = record.get("calibration")
        issues = record.get("issues") or ()
        return cls(
            observation_id=str(record["observation_id"]),
            session_id=str(record["session_id"]),
            captured_at=captured,
            frame_index=int(record["frame_index"]),
            monotonic_ts=float(record["monotonic_ts"]),
            region=dict(region) if isinstance(region, Mapping) else None,
            frame_size=(int(record["frame_width"]), int(record["frame_height"])),
            candles=candles,
            quality_score=float(record["quality_score"]),
            quality_level=str(record["quality_level"]),
            usable=bool(record["usable"]),
            detection_method=(
                str(record["detection_method"])
                if record.get("detection_method") is not None
                else None
            ),
            detection_confidence=float(record["detection_confidence"]),
            reconstruction_fit=(
                float(record["reconstruction_fit"])
                if record.get("reconstruction_fit") is not None
                else None
            ),
            calibrated=bool(record["calibrated"]),
            calibration=(
                dict(calibration) if isinstance(calibration, Mapping) else None
            ),
            analysis_ms=float(record["analysis_ms"]),
            continuity=str(record.get("continuity") or "new"),
            count_delta=int(record.get("count_delta") or 0),
            issues=tuple(str(item) for item in issues),
        )


def _normalized_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def build_observation(
    analysis: ChartAnalysis,
    *,
    session_id: str,
    captured_at: datetime,
    quality: DataQuality,
    report: ReconstructionReport | None = None,
    frame_index: int = 0,
    monotonic_ts: float = 0.0,
    region: dict[str, int] | None = None,
    observation_id: str | None = None,
) -> Observation:
    """Convert one analysis into an observation without amplifying its claims."""
    series = analysis.series
    priced = analysis.priced
    aligned = len(priced) == len(series.candles)
    candles: list[CandleObservation] = []
    for index, candle in enumerate(series.candles):
        price = priced[index] if aligned else None
        candles.append(
            CandleObservation(
                direction=candle.direction,
                open_y=candle.open_y,
                high_y=candle.high_y,
                low_y=candle.low_y,
                close_y=candle.close_y,
                open=price.open if price is not None else None,
                high=price.high if price is not None else None,
                low=price.low if price is not None else None,
                close=price.close if price is not None else None,
                split=candle.split,
                purity=candle.purity,
                solidity=candle.solidity,
            )
        )

    bounds = analysis.bounds
    captured = _normalized_time(captured_at)
    if observation_id is None:
        observation_id = f"{session_id}-{frame_index}-{captured.strftime('%H%M%S%f')}"

    return Observation(
        observation_id=observation_id,
        session_id=session_id,
        captured_at=captured,
        frame_index=int(frame_index),
        monotonic_ts=float(monotonic_ts),
        region=dict(region) if region else None,
        frame_size=(int(analysis.frame_size[0]), int(analysis.frame_size[1])),
        candles=tuple(candles),
        quality_score=float(quality.score),
        quality_level=quality.level,
        usable=bool(quality.usable),
        detection_method=bounds.method if bounds is not None else None,
        detection_confidence=float(bounds.confidence) if bounds is not None else 0.0,
        reconstruction_fit=(
            float(report.score) if report is not None else None
        ),
        calibrated=analysis.calibration is not None,
        calibration=(
            analysis.calibration.to_dict()
            if analysis.calibration is not None
            else None
        ),
        analysis_ms=float(analysis.analysis_ms),
        issues=tuple(analysis.issues),
    )


def observation_signature(observation: Observation) -> tuple[Any, ...]:
    """Geometry signature used to suppress duplicate frames.

    Horizontal position is deliberately excluded: the chart scrolls, but the
    set of candle shapes and directions is what changes when new data appears.
    Values are quantized to 2 px to tolerate one-pixel rendering jitter.
    """
    return (
        len(observation.candles),
        tuple(
            (
                candle.direction,
                round(candle.range_height / 2),
                round(candle.body_height / 2),
                round((candle.close_y - candle.open_y) / 2),
            )
            for candle in observation.candles
        ),
    )


def _range(observation: Observation) -> tuple[int, int] | None:
    if not observation.candles:
        return None
    return (
        min(candle.high_y for candle in observation.candles),
        max(candle.low_y for candle in observation.candles),
    )


def _bull_ratio(observation: Observation) -> float:
    if not observation.candles:
        return 0.0
    bulls = sum(1 for candle in observation.candles if candle.direction == "bull")
    return bulls / len(observation.candles)


def _continuity(previous: Observation | None, current: Observation) -> tuple[str, int]:
    if previous is None:
        return "new", 0
    delta = len(current.candles) - len(previous.candles)
    before = _range(previous)
    after = _range(current)
    if before is not None and after is not None:
        top = max(before[0], after[0])
        bottom = min(before[1], after[1])
        union_top = min(before[0], after[0])
        union_bottom = max(before[1], after[1])
        overlap = max(0, bottom - top)
        span = max(1, union_bottom - union_top)
        ratio = overlap / span
        agree = abs(_bull_ratio(previous) - _bull_ratio(current)) <= 0.40
        if ratio >= 0.25 or (abs(delta) <= 1 and agree):
            return "continuing", delta
    return "jump", delta


class ObservationTracker:
    """Suppresses duplicate frames and classifies chart continuity."""

    def __init__(self) -> None:
        self._previous: Observation | None = None
        self._signature: tuple[Any, ...] | None = None

    def reset(self) -> None:
        self._previous = None
        self._signature = None

    def observe(self, observation: Observation) -> tuple[Observation, bool]:
        """Return the annotated observation and whether it is a duplicate."""
        signature = observation_signature(observation)
        duplicate = signature == self._signature
        if duplicate:
            return replace(observation, continuity="same", count_delta=0), True

        continuity, delta = _continuity(self._previous, observation)
        annotated = replace(
            observation, continuity=continuity, count_delta=int(delta)
        )
        self._previous = annotated
        self._signature = signature
        return annotated, False

    @property
    def previous(self) -> Observation | None:
        return self._previous
