"""Dashboard wiring tests for Phase 4 observations and persistence."""

from __future__ import annotations

import time
from datetime import datetime, timezone

import numpy as np

from data.observations import ObservationStore
from tests.observation_helpers import healthy_stats
from tests.synthetic import make_chart
from ui.dashboard import Dashboard
from utils.configuration import ConfigStore
from vision.screen_capture import FramePacket

REGION = {"x": 0, "y": 0, "w": 640, "h": 400}


def _store(tmp_path) -> ConfigStore:
    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.price_top = 1.1
    config.analysis.price_bottom = 1.09
    config.analysis.region = REGION
    config.analysis.store_observations = True
    store.save(config)
    return store


def _packet(frame, index: int) -> FramePacket:
    return FramePacket(
        frame=frame,
        index=index,
        monotonic_ts=time.perf_counter(),
        wall_time=datetime.now(timezone.utc),
        capture_ms=2.0,
        region=dict(REGION),
    )


def test_dashboard_stores_usable_observation_and_suppresses_duplicate(
    qtbot, tmp_path
) -> None:
    db_path = tmp_path / "observations.sqlite3"
    window = Dashboard(_store(tmp_path), observation_path=db_path)
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window._stats = healthy_stats()

    frame, _ = make_chart()
    window._on_frame(_packet(frame, 1))
    qtbot.waitUntil(lambda: window._stored_count == 1, timeout=6000)

    assert db_path.exists()
    assert window.observation_panel.stored_tile.value.text() == "1"
    assert window.observation_panel.quality_tile.value.text() != "\u2014"
    assert window.observation_panel.continuity_tile.value.text() == "new"

    window._on_frame(_packet(frame, 2))
    qtbot.waitUntil(
        lambda: window.observation_panel.continuity_tile.value.text() == "duplicate",
        timeout=6000,
    )
    assert window._stored_count == 1

    session_id = window._session_id
    window.close()
    check = ObservationStore(db_path)
    assert check.count(session_id) == 1
    check.close()


def test_dashboard_does_not_store_poor_frame(qtbot, tmp_path) -> None:
    db_path = tmp_path / "observations.sqlite3"
    window = Dashboard(_store(tmp_path), observation_path=db_path)
    qtbot.addWidget(window)
    window._stats = healthy_stats()

    blank = np.full((400, 640, 3), 18, dtype=np.uint8)
    window._on_frame(_packet(blank, 1))
    qtbot.waitUntil(
        lambda: "Not stored" in window.observation_panel.detail_label.text(),
        timeout=6000,
    )

    assert window._stored_count == 0
    assert window.observation_panel.stored_tile.value.text() == "0"
    assert not db_path.exists()
    window.close()


def test_store_toggle_persists_and_stops_writes(qtbot, tmp_path) -> None:
    db_path = tmp_path / "observations.sqlite3"
    config_store = _store(tmp_path)
    window = Dashboard(config_store, observation_path=db_path)
    qtbot.addWidget(window)
    window._stats = healthy_stats()

    frame, _ = make_chart()
    window._on_frame(_packet(frame, 1))
    qtbot.waitUntil(lambda: window._stored_count == 1, timeout=6000)

    window.observation_panel.store_box.setChecked(False)
    assert window.config.analysis.store_observations is False
    window._save_config()
    assert config_store.load().analysis.store_observations is False

    window._on_frame(_packet(frame, 2))
    qtbot.waitUntil(
        lambda: "storage is off" in window.observation_panel.detail_label.text(),
        timeout=6000,
    )
    assert window._stored_count == 1

    window.observation_panel.store_box.setChecked(True)
    assert window.config.analysis.store_observations is True
    assert window.observation_panel.stored_tile.value.text() == "1"
    window.close()
