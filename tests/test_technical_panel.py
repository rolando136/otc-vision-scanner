"""Technical panel rendering and dashboard wiring tests (Phase 5)."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from analysis.technical import technical_from_candles
from tests.observation_helpers import healthy_stats
from tests.synthetic import make_chart
from tests.test_indicators import _candles
from ui.dashboard import Dashboard
from ui.technical_panel import TechnicalPanel
from utils.configuration import ConfigStore
from vision.screen_capture import FramePacket

REGION = {"x": 0, "y": 0, "w": 640, "h": 400}


def _snapshot():
    closes = [float(item) for item in range(1, 21)]
    return technical_from_candles(_candles(closes))


def _packet(frame, index: int) -> FramePacket:
    return FramePacket(
        frame=frame,
        index=index,
        monotonic_ts=time.perf_counter(),
        wall_time=datetime.now(UTC),
        capture_ms=2.0,
        region=dict(REGION),
    )


def test_panel_shows_bias_rows_without_trade_instructions(qtbot) -> None:
    panel = TechnicalPanel()
    qtbot.addWidget(panel)
    snapshot = _snapshot()
    assert snapshot is not None
    panel.set_snapshot(snapshot)

    assert "visible candles" in panel.mode_label.text()
    assert "BULLISH" in panel.strategy_rows[5].text()
    for row in panel.strategy_rows.values():
        assert "CALL" not in row.text()
        assert "PUT" not in row.text()
        tooltip = row.toolTip()
        assert "not a CALL/PUT instruction" in tooltip
    assert "not call/put" in panel.disclaimer.text().lower()
    assert panel.horizon_label.text().startswith("Visible-candle horizons")


def test_panel_resets_to_waiting_state(qtbot) -> None:
    panel = TechnicalPanel()
    qtbot.addWidget(panel)
    snapshot = _snapshot()
    assert snapshot is not None
    panel.set_snapshot(snapshot)
    panel.set_snapshot(None, status="Analysis paused")

    assert "Analysis paused" in panel.mode_label.text()
    assert panel.ema_tile.value.text() == "\u2014"
    assert all("\u2014" in row.text() for row in panel.strategy_rows.values())


def test_dashboard_populates_technical_panel_from_a_usable_frame(qtbot, tmp_path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.region = REGION
    config.analysis.price_top = 1.1
    config.analysis.price_bottom = 1.09
    config.analysis.store_observations = False
    store.save(config)

    window = Dashboard(store, observation_path=tmp_path / "observations.sqlite3")
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window._stats = healthy_stats()

    frame, _ = make_chart()
    window._on_frame(_packet(frame, 1))
    qtbot.waitUntil(
        lambda: window.technical_panel.strategy_rows[5].text().find("strength") >= 0,
        timeout=6000,
    )

    assert window._technical is not None
    assert window._data_quality is not None
    assert window._data_quality.usable

    technical = window._technical
    profile = next(item for item in technical.strategies if item.seconds == 5)
    row_text = window.technical_panel.strategy_rows[5].text()
    # The synthetic chart is not a trend fixture, so assert a defensible read
    # rather than forcing a bullish direction the measurement does not support.
    assert profile.direction in {"bullish", "bearish", "neutral"}
    assert 0.0 <= profile.strength <= 100.0
    assert profile.direction.upper() in row_text
    assert f"strength {profile.strength:.0f}/100" in row_text
    assert window.signal_panel.direction.text() == "WAIT"
