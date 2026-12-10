"""Signal-history persistence and strictly eligible snapshot outcomes."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from analysis.observations import build_observation
from analysis.pipeline import CalibrationSpec, analyze_frame
from analysis.quality import assess_quality
from analysis.reconstruction import compare_reconstruction
from backtesting.validation import (
    outcome_metrics,
    replay_observations,
    resolve_from_observations,
    walk_forward,
)
from data.observations import ObservationStore
from data.signal_history import (
    HISTORY_SCHEMA_VERSION,
    SignalEvent,
    SignalHistoryStore,
    context_fingerprint,
)
from tests.observation_helpers import healthy_stats
from tests.synthetic import SynthCandle, make_chart

BASE = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
REGION = {"x": 1, "y": 2, "w": 640, "h": 400}
CALIBRATION = {
    "y_top": 10.0,
    "price_top": 1.2,
    "y_bottom": 390.0,
    "price_bottom": 1.1,
    "source": "manual-axis",
}


def _context(asset: str = "EUR/USD OTC", region=REGION, calibration=CALIBRATION) -> str:
    return context_fingerprint(
        asset=asset, capture_region=region, calibration=calibration
    )


def _event(
    *,
    signal_id: str = "signal-1",
    direction: str = "CALL",
    entry_price: float | None = 1.15,
    status: str = "ACTIVE",
    created_at: datetime = BASE,
    seconds: int = 60,
    expires_at: datetime | None = None,
) -> SignalEvent:
    return SignalEvent(
        signal_id=signal_id,
        session_id="session-1",
        asset="EUR/USD OTC",
        direction=direction,
        score=90.0,
        bull_score=90.0,
        bear_score=0.0,
        quality_score=97.0,
        expiration_seconds=seconds,
        created_at=created_at,
        expires_at=expires_at or created_at + timedelta(seconds=seconds),
        frame_index=4,
        entry_observation_id="entry-observation",
        entry_price=entry_price,
        price_basis="estimated calibrated price" if entry_price else "relative pixels",
        context_json=_context(),
        status=status,
    )


def test_initialize_schema_roundtrip_and_duplicate_suppression(tmp_path) -> None:
    path = tmp_path / "nested" / "history.sqlite3"
    store = SignalHistoryStore(path)
    assert store.initialize()
    event = _event()

    assert store.save(event)
    assert not store.save(event)
    loaded = store.recent()[0]
    assert loaded == event
    assert loaded.entry_observation_id == "entry-observation"
    assert loaded.created_at == BASE

    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == HISTORY_SCHEMA_VERSION
    store.close()

    reopened = SignalHistoryStore(path)
    assert reopened.initialize()
    assert reopened.recent()[0].signal_id == event.signal_id
    reopened.close()


def test_save_validates_direction_expiry_and_context(tmp_path) -> None:
    store = SignalHistoryStore(tmp_path / "history.sqlite3")
    assert store.initialize()
    with pytest.raises(ValueError, match="CALL/PUT"):
        store.save(_event(direction="WAIT"))
    with pytest.raises(ValueError, match="expiration"):
        store.save(_event(seconds=0))
    with pytest.raises(ValueError, match="precede"):
        store.save(_event(expires_at=BASE - timedelta(seconds=1)))
    bad = _event()
    with pytest.raises(ValueError, match="context asset"):
        store.save(
            SignalEvent(
                **{
                    **bad.__dict__,
                    "context_json": json.dumps({"asset": "different"}),
                }
            )
        )
    store.close()


def test_lifecycle_transitions_are_idempotent_and_only_active_changes(tmp_path) -> None:
    store = SignalHistoryStore(tmp_path / "history.sqlite3")
    assert store.initialize()
    assert store.save(_event())
    assert store.transition("signal-1", status="EXPIRED", resolution_note="elapsed")
    assert not store.transition("signal-1", status="EXPIRED")
    event = store.recent()[0]
    assert event.status == "EXPIRED"
    assert event.resolution_note == "elapsed"
    store.close()


@pytest.mark.parametrize(
    ("direction", "exit_price", "expected"),
    [("CALL", 1.16, "WIN"), ("CALL", 1.14, "LOSS"), ("CALL", 1.15, "TIE"),
     ("PUT", 1.14, "WIN"), ("PUT", 1.16, "LOSS")],
)
def test_resolves_proxy_direction_with_provenance(
    tmp_path, direction: str, exit_price: float, expected: str
) -> None:
    store = SignalHistoryStore(tmp_path / "history.sqlite3")
    assert store.initialize()
    assert store.save(_event(direction=direction))
    assert store.transition("signal-1", status="EXPIRED")

    assert store.resolve_due(
        captured_at=BASE + timedelta(seconds=61),
        asset="EUR/USD OTC",
        context_json=_context(),
        exit_price=exit_price,
        observation_id="later-observation",
        usable=True,
        calibrated=True,
    ) == 1
    event = store.recent()[0]
    assert event.status == "RESOLVED"
    assert event.outcome == expected
    assert event.movement == pytest.approx(exit_price - 1.15)
    assert event.source_observation_id == "later-observation"
    assert event.source_captured_at == BASE + timedelta(seconds=61)
    assert "not broker settlement" in event.resolution_note
    store.close()


def test_resolution_requires_strictly_later_expiry_and_matching_context(tmp_path) -> None:
    store = SignalHistoryStore(tmp_path / "history.sqlite3")
    assert store.initialize()
    assert store.save(_event())
    assert store.transition("signal-1", status="EXPIRED")
    expiry = BASE + timedelta(seconds=60)

    common = {
        "asset": "EUR/USD OTC",
        "exit_price": 1.16,
        "observation_id": "later-observation",
        "usable": True,
        "calibrated": True,
    }
    assert store.resolve_due(
        captured_at=expiry,
        context_json=_context(),
        **common,
    ) == 0
    assert store.resolve_due(
        captured_at=expiry + timedelta(seconds=1),
        context_json=_context(region={**REGION, "x": 9}),
        **common,
    ) == 0
    assert store.resolve_due(
        captured_at=expiry + timedelta(seconds=1),
        asset="GBP/USD OTC",
        context_json=_context("GBP/USD OTC"),
        exit_price=1.16,
        observation_id="other-asset-observation",
        usable=True,
        calibrated=True,
    ) == 0
    assert store.recent()[0].status == "EXPIRED"
    store.close()


def test_no_entry_unusable_uncalibrated_or_invalid_estimate_stays_unresolved(tmp_path) -> None:
    store = SignalHistoryStore(tmp_path / "history.sqlite3")
    assert store.initialize()
    no_entry = _event(entry_price=None)
    assert store.save(no_entry)
    assert store.transition(no_entry.signal_id, status="EXPIRED")
    kwargs = {
        "captured_at": BASE + timedelta(seconds=61),
        "asset": "EUR/USD OTC",
        "context_json": _context(),
        "exit_price": 1.16,
        "observation_id": "later-observation",
    }
    assert store.resolve_due(**kwargs, usable=False, calibrated=True) == 0
    assert store.resolve_due(**kwargs, usable=True, calibrated=False) == 0
    assert store.resolve_due(
        **{**kwargs, "exit_price": float("nan")}, usable=True, calibrated=True
    ) == 0
    assert store.resolve_due(**kwargs, usable=True, calibrated=True) == 0
    assert store.recent()[0].status == "EXPIRED"
    store.close()


def test_only_expired_events_are_resolved_and_context_key_is_canonical() -> None:
    assert _context() == context_fingerprint(
        asset=" EUR/USD OTC ", capture_region=dict(REGION), calibration=dict(CALIBRATION)
    )
    assert _context() != _context(calibration={**CALIBRATION, "price_top": 1.21})


def test_backtest_and_walk_forward_use_resolved_records_only(tmp_path) -> None:
    store = SignalHistoryStore(tmp_path / "history.sqlite3")
    assert store.initialize()
    expected = ["WIN", "LOSS", "TIE", "WIN", "LOSS", "WIN", "LOSS"]
    for index, outcome in enumerate(expected):
        created = BASE + timedelta(minutes=index)
        event = _event(
            signal_id=f"signal-{index}",
            created_at=created,
            seconds=1,
            entry_price=1.15,
        )
        assert store.save(event)
        assert store.transition(event.signal_id, status="EXPIRED")
        close = {"WIN": 1.16, "LOSS": 1.14, "TIE": 1.15}[outcome]
        assert store.resolve_due(
            captured_at=created + timedelta(seconds=2),
            asset=event.asset,
            context_json=event.context_json,
            exit_price=close,
            observation_id=f"observation-{index}",
            usable=True,
            calibrated=True,
        ) == 1
    events = store.all_events()
    metrics = outcome_metrics(events)
    assert (metrics.resolved, metrics.favorable, metrics.adverse, metrics.unchanged) == (
        7, 3, 3, 1
    )
    folds = walk_forward(events, min_train=3, test_size=2)
    assert len(folds) == 2
    assert folds[0].train.resolved == 3
    assert folds[0].test.resolved == 2
    assert folds[0].train_end < folds[0].test_start
    store.close()


def test_walk_forward_excludes_unresolved_and_prevents_overlap_leakage(tmp_path) -> None:
    store = SignalHistoryStore(tmp_path / "history.sqlite3")
    assert store.initialize()
    # Two overlapping resolved events plus one unresolved event.
    first = _event(signal_id="s1", created_at=BASE, seconds=60, entry_price=1.15)
    second = _event(
        signal_id="s2",
        created_at=BASE + timedelta(seconds=10),
        seconds=5,
        entry_price=1.15,
    )
    third = _event(
        signal_id="s3",
        created_at=BASE + timedelta(seconds=70),
        seconds=5,
        entry_price=1.15,
    )
    unresolved = _event(
        signal_id="s4",
        created_at=BASE + timedelta(seconds=80),
        seconds=5,
        entry_price=1.15,
    )
    for item in (first, second, third, unresolved):
        assert store.save(item)
    assert store.transition("s1", status="EXPIRED")
    assert store.transition("s2", status="EXPIRED")
    assert store.transition("s3", status="EXPIRED")
    assert store.transition("s4", status="INVALIDATED")

    assert store.resolve_due(
        captured_at=BASE + timedelta(seconds=65),
        asset="EUR/USD OTC",
        context_json=_context(),
        exit_price=1.16,
        observation_id="obs-1",
        usable=True,
        calibrated=True,
    ) == 2
    assert store.resolve_due(
        captured_at=BASE + timedelta(seconds=76),
        asset="EUR/USD OTC",
        context_json=_context(),
        exit_price=1.15,
        observation_id="obs-2",
        usable=True,
        calibrated=True,
    ) == 1

    events = store.all_events()
    metrics = outcome_metrics(events)
    assert (metrics.resolved, metrics.unresolved, metrics.favorable, metrics.unchanged) == (
        3, 1, 2, 1
    )
    folds = walk_forward(events, min_train=1, test_size=2)
    assert len(folds) == 1
    assert folds[0].train.resolved == 1
    assert folds[0].test.resolved == 1
    assert folds[0].train_end < folds[0].test_start
    assert outcome_metrics([third]).favorable_share is None
    with pytest.raises(ValueError, match="positive"):
        walk_forward(events, min_train=0)
    store.close()


def test_bad_history_path_disables_store_without_raising(tmp_path) -> None:
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("blocked", encoding="utf-8")
    store = SignalHistoryStore(blocker / "history.sqlite3")
    assert not store.initialize()
    assert not store.available
    assert store.last_error
    assert store.recent() == ()
    assert store.all_events() == ()
    store.close()


def _trend_candles(last_lift: int = 0) -> list[SynthCandle]:
    candles: list[SynthCandle] = []
    for index in range(18):
        base = 300 - index * 13
        direction = "bear" if index in {5, 11, 15} else "bull"
        lift = last_lift if index == 17 else 0
        candles.append(
            SynthCandle(
                center=70 + index * 30,
                width=9,
                high=base - 26 - lift,
                low=base + 26,
                body_top=base - 16 - lift,
                body_bottom=base + 16,
                direction=direction,
            )
        )
    return candles


def test_replay_and_resolve_from_chronological_observations(tmp_path) -> None:
    obs_store = ObservationStore(tmp_path / "observations.sqlite3")
    spec = CalibrationSpec(
        price_top=1.0862,
        price_bottom=1.0842,
        expected_size=(640, 400),
    )
    stats = healthy_stats()
    for idx in range(1, 4):
        frame, _ = make_chart(candles=_trend_candles())
        analysis = analyze_frame(frame, spec=spec)
        report = compare_reconstruction(frame, analysis)
        quality = assess_quality(analysis, report=report, stats=stats)
        obs = build_observation(
            analysis,
            session_id="replay-session",
            captured_at=BASE + timedelta(seconds=idx),
            quality=quality,
            report=report,
            frame_index=idx,
            monotonic_ts=float(idx),
            region=REGION,
        )
        assert obs_store.save(obs)

    # Later observation strictly after 60s expiry with higher close (smaller y).
    later_frame, _ = make_chart(candles=_trend_candles(last_lift=20))
    later_analysis = analyze_frame(later_frame, spec=spec)
    later_report = compare_reconstruction(later_frame, later_analysis)
    later_quality = assess_quality(later_analysis, report=later_report, stats=stats)
    later_obs = build_observation(
        later_analysis,
        session_id="replay-session",
        captured_at=BASE + timedelta(seconds=70),
        quality=later_quality,
        report=later_report,
        frame_index=4,
        monotonic_ts=70.0,
        region=REGION,
    )
    assert obs_store.save(later_obs)

    chronological = obs_store.chronological()
    replayed = replay_observations(chronological, asset="EUR/USD OTC")
    assert len(replayed) == 1
    assert replayed[0].direction == "CALL"
    assert replayed[0].status == "RESOLVED"
    assert replayed[0].outcome == "WIN"
    assert replayed[0].source_observation_id == later_obs.observation_id

    # Also verify resolve_from_observations against an EXPIRED SignalHistoryStore row.
    history = SignalHistoryStore(tmp_path / "history.sqlite3")
    assert history.initialize()
    entry_obs = chronological[2]
    assert entry_obs.candles[-1].close is not None
    event = SignalEvent(
        signal_id="manual-expired",
        session_id="replay-session",
        asset="EUR/USD OTC",
        direction="CALL",
        score=90.0,
        bull_score=90.0,
        bear_score=0.0,
        quality_score=entry_obs.quality_score,
        expiration_seconds=60,
        created_at=entry_obs.captured_at,
        expires_at=entry_obs.captured_at + timedelta(seconds=60),
        frame_index=entry_obs.frame_index,
        entry_observation_id=entry_obs.observation_id,
        entry_price=float(entry_obs.candles[-1].close),
        price_basis="estimated calibrated price",
        context_json=context_fingerprint(
            asset="EUR/USD OTC",
            capture_region=entry_obs.region,
            calibration=entry_obs.calibration or {},
        ),
        status="ACTIVE",
    )
    assert history.save(event)
    assert history.transition(event.signal_id, status="EXPIRED")
    assert resolve_from_observations(history, chronological, asset="EUR/USD OTC") == 1
    assert history.recent()[0].status == "RESOLVED"
    assert history.recent()[0].source_observation_id == later_obs.observation_id
    history.close()
    obs_store.close()
