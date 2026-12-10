"""Confluence scoring, hard gates and signal lifecycle tests (Phase 6)."""

from __future__ import annotations

from analysis.quality import DataQuality
from analysis.signals import (
    BLOCKED,
    CONFIRMED,
    CONFIRMING,
    EXPIRED,
    IDLE,
    INVALIDATED,
    SignalEngine,
)
from analysis.technical import technical_from_candles
from config import SignalConfig
from tests.observation_helpers import healthy_stats
from tests.test_indicators import _candles


def _wave_closes(*, rising: bool = True, count: int = 40) -> list[float]:
    """A rising or falling series with smaller pullback candles.

    A strictly monotonic series is deliberately *not* used: stretched RSI and a
    near-zero MACD histogram correctly earn no checklist credit for it.
    """
    closes = [100.0]
    step = 2.0 if rising else -2.0
    pullback = -2.0 if rising else 2.0
    for index in range(1, count + 1):
        closes.append(closes[-1] + (step if index % 4 else pullback))
    return closes


def _snapshot(*, rising: bool = True):
    return technical_from_candles(_candles(_wave_closes(rising=rising)))


def _quality(
    score: float = 97.0,
    *,
    usable: bool = True,
    reasons: tuple[str, ...] = (),
) -> DataQuality:
    return DataQuality(
        score=score,
        level="good" if usable else "poor",
        checks=(),
        usable=usable,
        reasons=reasons,
    )


def _signals(**overrides) -> SignalConfig:
    values = {
        "min_score": 85,
        "min_score_difference": 20,
        "data_quality_threshold": 90,
        "latency_threshold_ms": 250,
        "scanning_mode": "MIXED",
        "expirations": [5, 10, 15, 30, 60],
    }
    values.update(overrides)
    return SignalConfig(**values)


def _evaluate(
    engine: SignalEngine,
    *,
    snapshot=None,
    quality=None,
    stats=None,
    processing_ms: float = 5.0,
    signals: SignalConfig | None = None,
    now: float = 0.0,
    frame_id: int | None = 1,
):
    return engine.evaluate(
        technical=snapshot,
        quality=quality,
        stats=stats if stats is not None else healthy_stats(),
        processing_ms=processing_ms,
        signals=signals or _signals(),
        now=now,
        frame_id=frame_id,
    )


def test_checklist_score_favours_the_measured_side() -> None:
    assessment = _evaluate(
        SignalEngine(), snapshot=_snapshot(), quality=_quality()
    )

    assert assessment.bull_score >= 85.0
    assert assessment.bear_score <= 20.0
    assert assessment.score == assessment.bull_score
    assert assessment.separation >= 20.0
    assert assessment.gate_map["score"].passed
    assert assessment.gate_map["separation"].passed


def test_strict_gates_keep_wait_for_flat_or_stretched_history() -> None:
    flat = technical_from_candles(_candles([10.0] * 24))
    assessment = _evaluate(SignalEngine(), snapshot=flat, quality=_quality())

    assert assessment.state == BLOCKED
    assert assessment.direction == "WAIT"
    assert not assessment.gate_map["agreement"].passed
    assert not assessment.gate_map["expiration"].passed


def test_quality_capture_freshness_and_latency_are_independent_gates() -> None:
    snapshot = _snapshot()
    base = _evaluate(SignalEngine(), snapshot=snapshot, quality=_quality())
    assert all(gate.passed for gate in base.gates)

    low_quality = _evaluate(
        SignalEngine(), snapshot=snapshot, quality=_quality(score=88.0)
    )
    assert not low_quality.gate_map["quality_score"].passed
    assert low_quality.state == BLOCKED

    unusable = _evaluate(
        SignalEngine(),
        snapshot=snapshot,
        quality=_quality(usable=False, reasons=("candle extraction failed",)),
    )
    assert not unusable.gate_map["quality"].passed
    assert unusable.reasons[0] == "candle extraction failed"

    stale = _evaluate(
        SignalEngine(),
        snapshot=snapshot,
        quality=_quality(),
        stats=healthy_stats(last_frame_age_s=2.5),
    )
    assert not stale.gate_map["freshness"].passed

    slow_capture = _evaluate(
        SignalEngine(),
        snapshot=snapshot,
        quality=_quality(),
        stats=healthy_stats(measured_fps=3.0),
    )
    assert not slow_capture.gate_map["capture"].passed

    slow_analysis = _evaluate(
        SignalEngine(),
        snapshot=snapshot,
        quality=_quality(),
        processing_ms=400.0,
    )
    assert not slow_analysis.gate_map["latency"].passed


def test_candidate_needs_three_distinct_analyzed_frames() -> None:
    engine = SignalEngine()
    snapshot = _snapshot()
    quality = _quality()

    first = _evaluate(engine, snapshot=snapshot, quality=quality, frame_id=1)
    second = _evaluate(engine, snapshot=snapshot, quality=quality, frame_id=2)
    assert first.state == CONFIRMING
    assert second.state == CONFIRMING
    assert first.candidate_count == 1
    assert second.candidate_count == 2
    assert first.direction == "WAIT"
    assert second.direction == "WAIT"

    third = _evaluate(engine, snapshot=snapshot, quality=quality, frame_id=3)
    assert third.state == CONFIRMED
    assert third.direction == "CALL"
    assert third.expiration == 60
    assert third.expires_in == 60.0
    assert third.active


def test_repeating_the_same_frame_does_not_confirm() -> None:
    engine = SignalEngine()
    snapshot = _snapshot()
    quality = _quality()

    for _ in range(6):
        assessment = _evaluate(engine, snapshot=snapshot, quality=quality, frame_id=7)

    assert assessment.state == CONFIRMING
    assert assessment.candidate_count == 1
    assert assessment.direction == "WAIT"


def test_confirmed_signal_expires_then_holds_a_terminal_read() -> None:
    engine = SignalEngine()
    snapshot = _snapshot()
    quality = _quality()
    for frame_id in (1, 2, 3):
        _evaluate(
            engine,
            snapshot=snapshot,
            quality=quality,
            frame_id=frame_id,
            now=float(frame_id) * 0.1,
        )

    expired = _evaluate(
        engine, snapshot=snapshot, quality=quality, frame_id=4, now=61.0
    )
    assert expired.state == EXPIRED
    assert expired.direction == "WAIT"
    assert expired.candidate_direction is None

    still_expired = _evaluate(
        engine, snapshot=snapshot, quality=quality, frame_id=4, now=61.5
    )
    assert still_expired.state == EXPIRED

    resumed = _evaluate(
        engine, snapshot=snapshot, quality=quality, frame_id=5, now=63.5
    )
    assert resumed.state == CONFIRMING
    assert resumed.candidate_direction == "CALL"


def test_failed_gate_invalidates_a_live_signal_immediately() -> None:
    engine = SignalEngine()
    snapshot = _snapshot()
    for frame_id in (1, 2, 3):
        _evaluate(engine, snapshot=snapshot, quality=_quality(), frame_id=frame_id)
    assert engine._confirmed is not None

    invalid = _evaluate(
        engine,
        snapshot=snapshot,
        quality=_quality(usable=False),
        frame_id=4,
    )
    assert invalid.state == INVALIDATED
    assert invalid.direction == "WAIT"
    assert invalid.reasons == ("a hard filter failed or the read reversed",)
    assert engine._confirmed is None

    # A fresh invalidation starts a two-second terminal display hold.
    resumed = _evaluate(
        engine, snapshot=snapshot, quality=_quality(), frame_id=5, now=0.1
    )
    assert resumed.state == INVALIDATED

    # The terminal label holds, but cannot conceal another failed gate.
    still_invalid = _evaluate(
        engine,
        snapshot=snapshot,
        quality=_quality(usable=False),
        frame_id=6,
        now=0.5,
    )
    assert still_invalid.state == INVALIDATED
    assert not still_invalid.gate_map["quality"].passed

    after_hold = _evaluate(
        engine, snapshot=snapshot, quality=_quality(), frame_id=7, now=2.2
    )
    assert after_hold.state == CONFIRMING
    assert after_hold.candidate_count == 1


def test_opposing_read_retracts_and_restarts_confirmation() -> None:
    engine = SignalEngine()
    quality = _quality()
    for frame_id in (1, 2, 3):
        _evaluate(engine, snapshot=_snapshot(), quality=quality, frame_id=frame_id)

    opposing = _evaluate(
        engine, snapshot=_snapshot(rising=False), quality=quality, frame_id=4
    )
    assert opposing.state == CONFIRMING
    assert opposing.candidate_direction == "PUT"
    assert opposing.candidate_count == 1
    assert opposing.direction == "WAIT"


def test_focused_expiration_limits_the_confirmed_signal() -> None:
    engine = SignalEngine()
    snapshot = _snapshot()
    quality = _quality()
    signals = _signals(scanning_mode="FOCUSED", expirations=[5])
    for frame_id in (1, 2, 3):
        assessment = _evaluate(
            engine,
            snapshot=snapshot,
            quality=quality,
            signals=signals,
            frame_id=frame_id,
        )

    assert assessment.state == CONFIRMED
    assert assessment.expiration == 5
    assert assessment.expires_in == 5.0


def test_missing_analysis_reports_idle_without_a_direction() -> None:
    assessment = SignalEngine().evaluate(
        technical=None,
        quality=None,
        stats=None,
        processing_ms=0.0,
        signals=_signals(),
        now=0.0,
        frame_id=None,
    )
    assert assessment.state == IDLE
    assert assessment.direction == "WAIT"
    assert assessment.blocked
