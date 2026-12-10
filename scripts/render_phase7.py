"""Render the Phase 7 signal-history card inside the real dashboard.

Feeds synthetic rising chart frames (drawing primitives, not market data) through
the real dashboard pipeline with observation storage enabled, confirms a CALL
advisory, advances past expiry, and resolves the snapshot-proxy outcome from a
later saved calibrated observation. Writes dashboard and signal-history-panel
PNGs so the layout and wording can be checked by eye.
"""

from __future__ import annotations

import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from analysis.signals import CONFIRMED  # noqa: E402
from scripts.render_phase5 import trend_candles  # noqa: E402
from tests.observation_helpers import healthy_stats  # noqa: E402
from tests.synthetic import SynthCandle, make_chart  # noqa: E402
from ui.dashboard import Dashboard  # noqa: E402
from ui.theme import apply_theme  # noqa: E402
from ui.widgets import make_app_icon  # noqa: E402
from utils.configuration import ConfigStore  # noqa: E402
from vision.screen_capture import FramePacket  # noqa: E402

REGION = {"x": 0, "y": 0, "w": 640, "h": 400}


class _RunningWorker:
    """Display-only stand-in so readiness rows match the injected statistics."""

    state = "RUNNING"

    def stop(self) -> None:
        pass

    def wait(self, _timeout_ms: int = 0) -> bool:
        return True

    def deleteLater(self) -> None:
        pass


def _packet(frame, index: int, wall_time: datetime) -> FramePacket:
    return FramePacket(
        frame=frame,
        index=index,
        monotonic_ts=time.perf_counter(),
        wall_time=wall_time,
        capture_ms=2.2,
        region=dict(REGION),
    )


def _pump(app: QApplication, seconds: float) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)


def _wait_for(app: QApplication, predicate, *, timeout: float = 8.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.03)
    return False


def _later_candles() -> list[SynthCandle]:
    candles = list(trend_candles())
    last = candles[-1]
    candles[-1] = SynthCandle(
        center=last.center,
        width=last.width,
        high=last.high - 22,
        low=last.low,
        body_top=last.body_top - 18,
        body_bottom=last.body_bottom,
        direction=last.direction,
    )
    return candles


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    app = QApplication(sys.argv)
    apply_theme(app)
    app.setWindowIcon(make_app_icon())

    preview_dir = Path(tempfile.gettempdir()) / "otc_vision_preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    obs_path = preview_dir / "observations_phase7.sqlite3"
    hist_path = preview_dir / "signal_history_phase7.sqlite3"
    for base in (obs_path, hist_path):
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(base) + suffix)
            if candidate.exists():
                candidate.unlink()

    store = ConfigStore(preview_dir / "config_phase7.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.region = REGION
    config.analysis.price_top = 1.0862
    config.analysis.price_bottom = 1.0842
    config.analysis.store_observations = True
    config.analysis.compare_pixels = False
    config.signals.min_score = 85
    config.signals.min_score_difference = 20
    config.signals.data_quality_threshold = 90
    config.signals.latency_threshold_ms = 250
    store.save(config)

    frame, _ = make_chart(candles=trend_candles())
    base_time = datetime.now(UTC) - timedelta(seconds=90)

    dashboard = Dashboard(
        store,
        observation_path=obs_path,
        signal_history_path=hist_path,
    )
    dashboard.resize(1440, 1000)
    dashboard._stats = healthy_stats()
    dashboard._worker = _RunningWorker()
    dashboard.show()
    _pump(app, 0.4)
    dashboard._on_tick()
    app.processEvents()

    for index in (1, 2, 3):
        dashboard._on_frame(_packet(frame, index, base_time + timedelta(seconds=index)))
        if not _wait_for(
            app,
            lambda expected=index: dashboard._last_analyzed_frame_id == expected,
        ):
            print(f"analysis for frame {index} did not complete")
            dashboard._worker = None
            dashboard.close()
            return 1
        dashboard._on_tick()
        app.processEvents()

    if not _wait_for(
        app,
        lambda: dashboard._signal_assessment is not None
        and dashboard._signal_assessment.state == CONFIRMED,
    ):
        print("signal did not reach CONFIRMED")
        dashboard._worker = None
        dashboard.close()
        return 1

    # Advance the active advisory past its 60s expiry and resolve from a later saved frame.
    assert dashboard._signal_engine._confirmed is not None
    dashboard._signal_engine._confirmed.expires_at = time.monotonic() - 1.0
    dashboard._evaluate_signal()
    app.processEvents()

    later_frame, _ = make_chart(candles=_later_candles())
    dashboard._on_frame(_packet(later_frame, 4, base_time + timedelta(seconds=70)))
    if not _wait_for(
        app,
        lambda: dashboard._last_analyzed_frame_id == 4,
    ):
        print("analysis for frame 4 did not complete")
        dashboard._worker = None
        dashboard.close()
        return 1
    dashboard._on_tick()
    app.processEvents()
    _pump(app, 0.1)

    events = dashboard.signal_history.all_events()
    print("history count:", len(events))
    if events:
        print("latest status:", events[-1].status, "outcome:", events[-1].outcome)
    print("summary:", dashboard.signal_history_panel.summary.text())
    print("validation:", dashboard.signal_history_panel.validation.text())
    print("rows:", dashboard.signal_history_panel.rows.text())

    dashboard_path = preview_dir / "dashboard_phase7.png"
    panel_path = preview_dir / "signal_history_panel_phase7.png"
    if not dashboard.grab().save(str(dashboard_path), "PNG"):
        print("could not save dashboard screenshot")
    if not dashboard.signal_history_panel.grab().save(str(panel_path), "PNG"):
        print("could not save signal-history-panel screenshot")
    print("dashboard PNG:", dashboard_path)
    print("panel PNG:", panel_path)

    dashboard._worker = None
    dashboard.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
