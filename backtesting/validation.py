"""Descriptive backtests over recorded visible-snapshot proxy outcomes.

These functions never reconstruct missing candles or simulate broker fills. They
summarize only resolved SignalEvent records; unresolved lifecycle events are
excluded and reported separately. Walk-forward folds are chronological holdout
summaries of the fixed, already-recorded advisory cohort, not optimized strategy
retraining or evidence of profitability.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, timedelta

from analysis.indicators import CandleValue
from analysis.observations import Observation
from analysis.quality import DataQuality
from analysis.signals import CONFIRMED, EXPIRED, SignalEngine
from analysis.technical import technical_from_candles
from config import SignalConfig
from data.signal_history import SignalEvent, SignalHistoryStore, context_fingerprint
from vision.screen_capture import CaptureStats


@dataclass(frozen=True)
class OutcomeMetrics:
    """Counts for estimated price-direction proxy outcomes, not trade returns."""

    resolved: int
    favorable: int
    adverse: int
    unchanged: int
    unresolved: int

    @property
    def favorable_share(self) -> float | None:
        """Share among non-tie proxies; not a win probability or edge estimate."""
        decisive = self.favorable + self.adverse
        return self.favorable / decisive if decisive else None


@dataclass(frozen=True)
class WalkForwardFold:
    """One chronological train/test window over resolved recorded outcomes."""

    fold: int
    train_start: str
    train_end: str
    test_start: str
    test_end: str
    train: OutcomeMetrics
    test: OutcomeMetrics


def outcome_metrics(events: Iterable[SignalEvent]) -> OutcomeMetrics:
    """Summarize statuses and outcomes without imputing any missing result."""
    records = tuple(events)
    resolved = [event for event in records if event.status == "RESOLVED"]
    return OutcomeMetrics(
        resolved=len(resolved),
        favorable=sum(event.outcome == "WIN" for event in resolved),
        adverse=sum(event.outcome == "LOSS" for event in resolved),
        unchanged=sum(event.outcome == "TIE" for event in resolved),
        unresolved=sum(event.status != "RESOLVED" for event in records),
    )


def walk_forward(
    events: Iterable[SignalEvent],
    *,
    min_train: int = 5,
    test_size: int = 5,
    max_folds: int | None = None,
) -> tuple[WalkForwardFold, ...]:
    """Return expanding-window chronological summaries of resolved events.

    Timestamps determine order; ties are stable by signal id. All test records
    start strictly after the latest training resolution timestamp so overlapping
    expirations cannot leak across folds. Unresolved records are omitted because
    they have no eligible later snapshot outcome, not guessed as losses.
    """
    if min_train < 1 or test_size < 1:
        raise ValueError("min_train and test_size must both be positive")
    resolved = sorted(
        (event for event in events if event.status == "RESOLVED"),
        key=lambda event: (
            event.created_at,
            event.resolved_at or event.created_at,
            event.signal_id,
        ),
    )
    folds: list[WalkForwardFold] = []
    train_end = min_train
    while train_end < len(resolved):
        train = resolved[:train_end]
        train_cutoff = max((event.resolved_at or event.created_at) for event in train)
        test_indices = [
            index
            for index in range(train_end, len(resolved))
            if resolved[index].created_at > train_cutoff
        ][:test_size]
        if not test_indices:
            break
        test = [resolved[index] for index in test_indices]
        folds.append(
            WalkForwardFold(
                fold=len(folds) + 1,
                train_start=min(event.created_at for event in train).isoformat(),
                train_end=train_cutoff.isoformat(),
                test_start=min(event.created_at for event in test).isoformat(),
                test_end=max(
                    (event.resolved_at or event.created_at) for event in test
                ).isoformat(),
                train=outcome_metrics(train),
                test=outcome_metrics(test),
            )
        )
        if max_folds is not None and len(folds) >= max_folds:
            break
        train_end = test_indices[-1] + 1
    return tuple(folds)


def resolve_from_observations(
    store: SignalHistoryStore,
    observations: Iterable[Observation],
    *,
    asset: str,
) -> int:
    """Resolve due EXPIRED history rows using saved chronological observations."""
    ordered = sorted(
        observations,
        key=lambda obs: (obs.captured_at, obs.frame_index, obs.observation_id),
    )
    resolved = 0
    for obs in ordered:
        if (
            not obs.usable
            or not obs.calibrated
            or not obs.prices_available
            or not obs.candles
        ):
            continue
        close = obs.candles[-1].close
        if close is None or not math.isfinite(close) or close <= 0:
            continue
        context = context_fingerprint(
            asset=asset,
            capture_region=obs.region,
            calibration=obs.calibration or {},
        )
        resolved += store.resolve_due(
            captured_at=obs.captured_at,
            asset=asset,
            context_json=context,
            exit_price=float(close),
            observation_id=obs.observation_id,
            usable=obs.usable,
            calibrated=obs.calibrated,
        )
    return resolved


def _observation_candles(
    observation: Observation,
) -> tuple[tuple[CandleValue, ...], str]:
    if observation.prices_available:
        values = tuple(
            CandleValue(
                open=float(candle.open),
                high=float(candle.high),
                low=float(candle.low),
                close=float(candle.close),
            )
            for candle in observation.candles
            if candle.open is not None
            and candle.high is not None
            and candle.low is not None
            and candle.close is not None
        )
        if len(values) == len(observation.candles):
            return values, "estimated prices"

    bottom = max(candle.low_y for candle in observation.candles)

    def upward(y: float) -> float:
        return float(bottom - y) + 1.0

    values = tuple(
        CandleValue(
            open=upward(candle.open_y),
            high=upward(candle.high_y),
            low=upward(candle.low_y),
            close=upward(candle.close_y),
        )
        for candle in observation.candles
    )
    return values, "relative pixel units"


def replay_observations(
    observations: Iterable[Observation],
    *,
    asset: str,
    signals: SignalConfig | None = None,
    capture_fps: float = 15.0,
    capture_ms: float = 2.0,
) -> tuple[SignalEvent, ...]:
    """Replay saved observations through the fixed signal engine without fitting.

    Outcomes are resolved strictly from later usable, calibrated observations in
    the same asset/region/calibration context after expiry. Missing or mismatched
    later snapshots leave events unresolved rather than guessing outcomes.
    """
    cfg = signals or SignalConfig(asset=asset)
    ordered = sorted(
        observations,
        key=lambda obs: (obs.captured_at, obs.frame_index, obs.observation_id),
    )
    engine = SignalEngine()
    events: list[SignalEvent] = []
    active_index: int | None = None
    last_context: str | None = None

    for index, obs in enumerate(ordered):
        observed_at = obs.captured_at.astimezone(UTC)
        if (
            active_index is not None
            and events[active_index].status == "ACTIVE"
            and observed_at >= events[active_index].expires_at
        ):
            events[active_index] = replace(
                events[active_index],
                status="EXPIRED",
                resolution_note=(
                    "Advisory expiration elapsed. Awaiting a later eligible calibrated snapshot."
                ),
            )
            active_index = None

        context = context_fingerprint(
            asset=asset,
            capture_region=obs.region,
            calibration=(obs.calibration or {}) if obs.calibrated else {},
        )
        if obs.continuity == "jump" or (
            last_context is not None and context != last_context
        ):
            if active_index is not None and events[active_index].status == "ACTIVE":
                events[active_index] = replace(
                    events[active_index],
                    status="INVALIDATED",
                    resolution_note="Chart continuity jump or context change before expiry.",
                )
                active_index = None
            engine.reset()
        last_context = context

        technical = None
        if obs.usable and obs.candles:
            candles, source_label = _observation_candles(obs)
            technical = technical_from_candles(
                candles,
                source_label=source_label,
                expirations=cfg.expirations,
            )
        quality = DataQuality(
            score=obs.quality_score,
            level=obs.quality_level,
            checks=(),
            usable=obs.usable,
            reasons=() if obs.usable else ("observation marked unusable",),
        )
        stats = CaptureStats(
            frames=max(3, index + 1),
            measured_fps=capture_fps,
            target_fps=max(10, min(20, round(capture_fps))),
            avg_capture_ms=capture_ms,
            p95_capture_ms=capture_ms,
            jitter_ms=0.0,
            missed_schedule=0,
            last_frame_age_s=0.0,
            state="RUNNING",
        )
        assessment = engine.evaluate(
            technical=technical,
            quality=quality,
            stats=stats,
            processing_ms=obs.analysis_ms,
            signals=cfg,
            now=obs.captured_at.astimezone(UTC).timestamp(),
            frame_id=(obs.session_id, obs.frame_index, obs.observation_id),
        )

        if active_index is not None and events[active_index].status == "ACTIVE":
            if assessment.state == EXPIRED:
                events[active_index] = replace(
                    events[active_index],
                    status="EXPIRED",
                    resolution_note=(
                        "Advisory expiration elapsed. Awaiting a later eligible calibrated snapshot."
                    ),
                )
                active_index = None
            elif (
                assessment.state != CONFIRMED
                or assessment.direction != events[active_index].direction
            ):
                events[active_index] = replace(
                    events[active_index],
                    status="INVALIDATED",
                    resolution_note="Advisory was invalidated or reset before its expiry.",
                )
                active_index = None

        if (
            assessment.state == CONFIRMED
            and active_index is None
            and assessment.expiration is not None
        ):
            entry_price = None
            if (
                obs.usable
                and obs.calibrated
                and obs.prices_available
                and obs.candles
            ):
                candidate = obs.candles[-1].close
                if candidate is not None and math.isfinite(candidate) and candidate > 0:
                    entry_price = float(candidate)
            captured_at = obs.captured_at.astimezone(UTC)
            events.append(
                SignalEvent(
                    signal_id=(
                        f"{obs.session_id}:{obs.frame_index}:"
                        f"{assessment.direction}:{captured_at.isoformat()}"
                    ),
                    session_id=obs.session_id,
                    asset=asset,
                    direction=assessment.direction,
                    score=assessment.score,
                    bull_score=assessment.bull_score,
                    bear_score=assessment.bear_score,
                    quality_score=assessment.quality_score,
                    expiration_seconds=assessment.expiration,
                    created_at=captured_at,
                    expires_at=captured_at + timedelta(seconds=assessment.expiration),
                    frame_index=obs.frame_index,
                    entry_observation_id=obs.observation_id,
                    entry_price=entry_price,
                    price_basis=(
                        "estimated calibrated price"
                        if entry_price is not None
                        else "relative pixels"
                    ),
                    context_json=context,
                    status="ACTIVE",
                )
            )
            active_index = len(events) - 1

        if (
            obs.usable
            and obs.calibrated
            and obs.prices_available
            and obs.candles
        ):
            exit_close = obs.candles[-1].close
            if (
                exit_close is not None
                and math.isfinite(exit_close)
                and exit_close > 0
            ):
                observed_at = obs.captured_at.astimezone(UTC)
                for idx, event in enumerate(events):
                    if event.status != "EXPIRED":
                        continue
                    if event.asset != asset or event.context_json != context:
                        continue
                    if event.entry_price is None or observed_at <= event.expires_at:
                        continue
                    if obs.observation_id == event.entry_observation_id:
                        continue
                    movement = float(exit_close - event.entry_price)
                    if movement == 0.0:
                        outcome = "TIE"
                    elif (event.direction == "CALL" and movement > 0.0) or (
                        event.direction == "PUT" and movement < 0.0
                    ):
                        outcome = "WIN"
                    else:
                        outcome = "LOSS"
                    events[idx] = replace(
                        event,
                        status="RESOLVED",
                        outcome=outcome,
                        exit_price=float(exit_close),
                        movement=movement,
                        resolved_at=observed_at,
                        source_observation_id=obs.observation_id,
                        source_captured_at=observed_at,
                        resolution_note=(
                            "Estimated calibrated close comparison from a later saved observation; not broker settlement."
                        ),
                    )

    return tuple(events)
