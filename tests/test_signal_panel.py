"""Phase 6 signal-card and dashboard wiring tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from analysis.pipeline import CalibrationSpec, analyze_frame
from analysis.quality import DataQuality
from analysis.reconstruction import compare_reconstruction
from analysis.signals import CONFIRMED, WAIT, SignalEngine
from analysis.technical import technical_from_candles
from config import SignalConfig
from data.signal_history import SignalEvent, context_fingerprint
from tests.observation_helpers import healthy_stats
from tests.synthetic import SynthCandle, make_chart
from tests.test_indicators import _candles
from ui.dashboard import Dashboard
from ui.signal_history_panel import SignalHistoryPanel
from ui.signal_panel import SignalPanel
from utils.configuration import ConfigStore

REGION = {"x": 0, "y": 0, "w": 640, "h": 400}


def _snapshot(*, rising: bool = True):
    closes = [100.0]
    step = 2.0 if rising else -2.0
    pullback = -2.0 if rising else 2.0
    for index in range(1, 41):
        closes.append(closes[-1] + (step if index % 4 else pullback))
    return technical_from_candles(_candles(closes))


def _quality() -> DataQuality:
    return DataQuality(97.0, "good", (), True)


def _assessment(engine: SignalEngine, frame_id: int):
    return engine.evaluate(
        technical=_snapshot(),
        quality=_quality(),
        stats=healthy_stats(),
        processing_ms=5.0,
        signals=SignalConfig(),
        now=frame_id * 0.1,
        frame_id=frame_id,
    )


def test_signal_panel_shows_confirmation_and_wait_gates(qtbot) -> None:
    panel = SignalPanel()
    qtbot.addWidget(panel)
    engine = SignalEngine()
    first = _assessment(engine, 1)
    panel.update_signal(first)

    assert panel.direction.text() == "WAIT"
    assert panel.status_text.text() == "CONFIRMING CALL 1/3"
    assert panel.expiry_label.text().startswith("Candidate CALL")
    assert panel.gate_rows["score"]._state is True
    assert panel.gate_rows["agreement"]._state is True
    assert "capture" not in panel.gate_rows
    assert "not a win probability" in panel.explanation.text()

    panel.update_readiness(
        region_ok=True,
        capture_active=True,
        fresh=True,
        fps_ok=True,
        latency_ok=True,
    )
    assert panel.region_check._state is True
    assert panel.capture_check._state is True
    assert panel.fresh_check._state is True
    assert panel.fps_check._state is True
    assert panel.latency_check._state is True

    second = _assessment(engine, 2)
    third = _assessment(engine, 3)
    panel.update_signal(second)
    panel.update_signal(third)

    assert panel.direction.text() == "CALL"
    assert panel.status_text.text() == "CONFIRMED CALL"
    assert "expires in" in panel.expiry_label.text()


def test_signal_panel_clears_to_waiting_state(qtbot) -> None:
    panel = SignalPanel()
    qtbot.addWidget(panel)
    panel.update_signal(_assessment(SignalEngine(), 1))
    panel.update_signal(None)

    assert panel.direction.text() == "WAIT"
    assert panel.status_text.text() == "WAITING FOR ANALYSIS"
    assert panel.gate_rows["score"]._state is None


def test_dashboard_confirms_and_resets_the_signal_lifecycle(qtbot, tmp_path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.region = REGION
    config.analysis.store_observations = False
    store.save(config)

    dashboard = Dashboard(store, observation_path=tmp_path / "observations.sqlite3")
    qtbot.addWidget(dashboard)
    dashboard.resize(1440, 960)
    dashboard._stats = healthy_stats()
    dashboard.config.analysis.store_observations = True
    dashboard._session_id = "test-session"
    dashboard._latest_observation = SimpleNamespace(
        captured_at=datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
        region=REGION,
        calibration={"price_top": 1.2, "price_bottom": 1.1},
        calibrated=True,
        prices_available=True,
        usable=True,
        candles=(SimpleNamespace(close=1.15),),
        observation_id="entry-observation",
    )
    dashboard._latest_observation_saved = True
    snapshot = _snapshot()
    quality = _quality()

    for frame_id in range(1, 4):
        dashboard._technical = snapshot
        dashboard._data_quality = quality
        dashboard._last_analyzed_frame_id = frame_id
        dashboard._processing_ms = 5.0
        dashboard._evaluate_signal()

    assert dashboard._signal_assessment is not None
    assert dashboard._signal_assessment.state == CONFIRMED
    assert dashboard.signal_panel.direction.text() == "CALL"
    assert "v1.0.0" in dashboard.windowTitle()
    assert "v1.0.0" in dashboard._config_status.text()
    assert len(dashboard.signal_history.recent()) == 1
    assert dashboard.signal_history.recent()[0].status == "ACTIVE"

    dashboard._reset_chart()

    assert dashboard.signal_history.recent()[0].status == "INVALIDATED"

    assert dashboard._signal_assessment is None
    assert dashboard.signal_panel.direction.text() == WAIT
    assert dashboard.signal_panel.status_text.text() == "WAITING FOR ANALYSIS"
    assert dashboard._last_analyzed_frame_id is None
    dashboard.close()


def test_signal_history_panel_renders_proxy_counts_and_walk_forward(qtbot) -> None:
    panel = SignalHistoryPanel()
    qtbot.addWidget(panel)
    assert "No confirmed signals recorded" in panel.summary.text()
    assert "not broker settlement" in panel.disclaimer.text()

    base = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    context = context_fingerprint(
        asset="EUR/USD OTC",
        capture_region=REGION,
        calibration={"price_top": 1.2, "price_bottom": 1.1},
    )
    events: list[SignalEvent] = []
    for index, outcome in enumerate(("WIN", "LOSS", "TIE", "WIN", "LOSS", "WIN", "WIN")):
        created = base + timedelta(minutes=index * 2)
        resolved_at = created + timedelta(seconds=65)
        exit_price = {"WIN": 1.16, "LOSS": 1.14, "TIE": 1.15}[outcome]
        events.append(
            SignalEvent(
                signal_id=f"sig-{index}",
                session_id="sess-1",
                asset="EUR/USD OTC",
                direction="CALL",
                score=90.0,
                bull_score=90.0,
                bear_score=0.0,
                quality_score=97.0,
                expiration_seconds=60,
                created_at=created,
                expires_at=created + timedelta(seconds=60),
                frame_index=index + 1,
                entry_observation_id=f"obs-entry-{index}",
                entry_price=1.15,
                price_basis="estimated calibrated price",
                context_json=context,
                status="RESOLVED",
                outcome=outcome,
                exit_price=exit_price,
                movement=exit_price - 1.15,
                resolved_at=resolved_at,
                source_observation_id=f"obs-exit-{index}",
                source_captured_at=resolved_at,
            )
        )
    events.append(
        SignalEvent(
            signal_id="sig-pending",
            session_id="sess-1",
            asset="EUR/USD OTC",
            direction="PUT",
            score=88.0,
            bull_score=0.0,
            bear_score=88.0,
            quality_score=96.0,
            expiration_seconds=30,
            created_at=base + timedelta(minutes=20),
            expires_at=base + timedelta(minutes=20, seconds=30),
            frame_index=99,
            entry_observation_id="obs-pending",
            entry_price=1.15,
            price_basis="estimated calibrated price",
            context_json=context,
            status="EXPIRED",
        )
    )

    panel.update_history(tuple(events))
    assert "Recorded 8" in panel.summary.text()
    assert "4 favorable / 2 adverse / 1 unchanged" in panel.summary.text()
    assert "awaiting snapshot: 1" in panel.summary.text()
    assert "Walk-forward (descriptive, 1 fold(s))" in panel.validation.text()
    assert "FAVORABLE" in panel.rows.text()
    assert "ADVERSE" in panel.rows.text()
    assert "UNCHANGED" in panel.rows.text()
    assert "WIN" not in panel.rows.text()
    assert "LOSS" not in panel.rows.text()


def test_dashboard_does_not_record_signal_without_saved_observation(qtbot, tmp_path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.region = REGION
    config.analysis.store_observations = False
    store.save(config)

    dashboard = Dashboard(store, observation_path=tmp_path / "observations.sqlite3")
    qtbot.addWidget(dashboard)
    dashboard._stats = healthy_stats()
    snapshot = _snapshot()
    quality = _quality()

    for frame_id in range(1, 4):
        dashboard._technical = snapshot
        dashboard._data_quality = quality
        dashboard._last_analyzed_frame_id = frame_id
        dashboard._processing_ms = 5.0
        dashboard._evaluate_signal()

    assert dashboard._signal_assessment is not None
    assert dashboard._signal_assessment.state == CONFIRMED
    assert dashboard.signal_history.recent() == ()
    dashboard.close()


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


def test_dashboard_records_across_duplicates_expires_and_resolves(
    qtbot, tmp_path, monkeypatch
) -> None:
    clock = [100.0]
    monkeypatch.setattr("ui.dashboard.time.monotonic", lambda: clock[0])

    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.region = REGION
    config.analysis.price_top = 1.0862
    config.analysis.price_bottom = 1.0842
    config.analysis.store_observations = True
    store.save(config)

    dashboard = Dashboard(store, observation_path=tmp_path / "observations.sqlite3")
    qtbot.addWidget(dashboard)
    dashboard._stats = healthy_stats()
    spec = CalibrationSpec(
        price_top=1.0862,
        price_bottom=1.0842,
        expected_size=(640, 400),
    )
    base_time = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    frame, _ = make_chart(candles=_trend_candles())
    snapshot = _snapshot()

    # Frame 1 saves an observation; frames 2 and 3 are geometry duplicates.
    for frame_id in range(1, 4):
        clock[0] = 100.0 + frame_id * 0.5
        analysis = analyze_frame(frame, spec=spec)
        report = compare_reconstruction(frame, analysis)
        meta = {
            "frame_index": frame_id,
            "monotonic_ts": clock[0],
            "wall_time": base_time + timedelta(seconds=frame_id * 0.5),
            "region": REGION,
            "stats": dashboard._stats,
        }
        quality = dashboard._record_observation(analysis, report, meta)
        dashboard._technical = snapshot
        dashboard._data_quality = quality
        dashboard._last_analyzed_frame_id = frame_id
        dashboard._processing_ms = 5.0
        dashboard._evaluate_signal()

    assert dashboard._stored_count == 1
    assert dashboard._signal_assessment is not None
    assert dashboard._signal_assessment.state == CONFIRMED
    events = dashboard.signal_history.recent()
    assert len(events) == 1
    recorded = events[0]
    assert recorded.status == "ACTIVE"
    assert recorded.direction == "CALL"
    assert recorded.entry_observation_id is not None
    saved_obs = dashboard.observations.chronological()
    assert len(saved_obs) == 1
    assert recorded.entry_observation_id == saved_obs[0].observation_id

    # Advance past the 60s expiry and evaluate -> transitions ACTIVE -> EXPIRED.
    clock[0] = 165.0
    dashboard._evaluate_signal()
    expired = dashboard.signal_history.recent()[0]
    assert expired.status == "EXPIRED"
    assert dashboard._last_recorded_signal_id is None

    # Feed a later saved calibrated observation strictly after expiry with higher close.
    later_frame, _ = make_chart(candles=_trend_candles(last_lift=20))
    later_analysis = analyze_frame(later_frame, spec=spec)
    later_report = compare_reconstruction(later_frame, later_analysis)
    later_meta = {
        "frame_index": 4,
        "monotonic_ts": 166.0,
        "wall_time": base_time + timedelta(seconds=66),
        "region": REGION,
        "stats": dashboard._stats,
    }
    dashboard._record_observation(later_analysis, later_report, later_meta)

    resolved = dashboard.signal_history.recent()[0]
    assert resolved.status == "RESOLVED"
    assert resolved.outcome == "WIN"
    assert resolved.source_observation_id is not None
    assert resolved.source_observation_id != recorded.entry_observation_id
    assert "1 favorable" in dashboard.signal_history_panel.summary.text()
    assert "FAVORABLE" in dashboard.signal_history_panel.rows.text()
    dashboard.close()


def test_dashboard_invalidates_active_signal_on_opposing_read(
    qtbot, tmp_path, monkeypatch
) -> None:
    clock = [10.0]
    monkeypatch.setattr("ui.dashboard.time.monotonic", lambda: clock[0])

    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.region = REGION
    config.analysis.store_observations = True
    store.save(config)

    dashboard = Dashboard(store, observation_path=tmp_path / "observations.sqlite3")
    qtbot.addWidget(dashboard)
    dashboard._stats = healthy_stats()
    dashboard._latest_observation = SimpleNamespace(
        captured_at=datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
        region=REGION,
        calibration={"price_top": 1.2, "price_bottom": 1.1},
        calibrated=True,
        prices_available=True,
        usable=True,
        candles=(SimpleNamespace(close=1.15),),
        observation_id="entry-obs",
    )
    dashboard._latest_observation_saved = True

    bull = _snapshot(rising=True)
    bear = _snapshot(rising=False)
    quality = _quality()

    for frame_id in range(1, 4):
        clock[0] = float(frame_id)
        dashboard._technical = bull
        dashboard._data_quality = quality
        dashboard._last_analyzed_frame_id = frame_id
        dashboard._processing_ms = 5.0
        dashboard._evaluate_signal()

    assert dashboard.signal_history.recent()[0].status == "ACTIVE"

    # Opposing read retracts CALL into CONFIRMING PUT 1/3 and invalidates CALL in history.
    clock[0] = 4.0
    dashboard._technical = bear
    dashboard._last_analyzed_frame_id = 4
    dashboard._evaluate_signal()
    assert dashboard.signal_history.recent()[0].status == "INVALIDATED"
    assert dashboard._last_recorded_signal_id is None

    # Two more bearish frames confirm PUT and record a second history row.
    for frame_id in (5, 6):
        clock[0] = float(frame_id)
        dashboard._last_analyzed_frame_id = frame_id
        dashboard._evaluate_signal()

    events = dashboard.signal_history.all_events()
    assert len(events) == 2
    assert events[0].direction == "CALL"
    assert events[0].status == "INVALIDATED"
    assert events[1].direction == "PUT"
    assert events[1].status == "ACTIVE"
    dashboard.close()


def test_dashboard_close_invalidates_active_signal(qtbot, tmp_path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.region = REGION
    config.analysis.store_observations = True
    store.save(config)

    history_path = tmp_path / "signal_history.sqlite3"
    dashboard = Dashboard(
        store,
        observation_path=tmp_path / "observations.sqlite3",
        signal_history_path=history_path,
    )
    qtbot.addWidget(dashboard)
    dashboard._stats = healthy_stats()
    dashboard._latest_observation = SimpleNamespace(
        captured_at=datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
        region=REGION,
        calibration={"price_top": 1.2, "price_bottom": 1.1},
        calibrated=True,
        prices_available=True,
        usable=True,
        candles=(SimpleNamespace(close=1.15),),
        observation_id="entry-obs",
    )
    dashboard._latest_observation_saved = True
    snapshot = _snapshot()
    quality = _quality()

    for frame_id in range(1, 4):
        dashboard._technical = snapshot
        dashboard._data_quality = quality
        dashboard._last_analyzed_frame_id = frame_id
        dashboard._processing_ms = 5.0
        dashboard._evaluate_signal()

    assert dashboard.signal_history.recent()[0].status == "ACTIVE"
    dashboard.close()

    from data.signal_history import SignalHistoryStore

    reopened = SignalHistoryStore(history_path)
    assert reopened.initialize()
    assert reopened.recent()[0].status == "INVALIDATED"
    reopened.close()
