"""Render the Phase 6 confluence signal card inside the real dashboard.

Feeds the same synthetic uptrend (drawing primitives, not market data) through
three distinct analyzed frames. The first frame must stay in ``CONFIRMING`` and
the third must reach ``CONFIRMED``; the script writes dashboard, confirming and
confirmed signal-card PNGs so the lifecycle can be checked by eye.

The injected capture statistics and the display-only running worker are
fixtures, not market data. No trade is executed and no external state is read.
"""

from __future__ import annotations

import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from analysis.signals import CONFIRMED
from scripts.render_phase5 import trend_candles
from tests.observation_helpers import healthy_stats
from tests.synthetic import make_chart
from ui.dashboard import Dashboard
from ui.theme import apply_theme
from ui.widgets import make_app_icon
from utils.configuration import ConfigStore
from vision.screen_capture import FramePacket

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


def _packet(frame, index: int) -> FramePacket:
    return FramePacket(
        frame=frame,
        index=index,
        monotonic_ts=time.perf_counter(),
        wall_time=datetime.now(UTC),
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


def main() -> int:
    app = QApplication(sys.argv)
    apply_theme(app)
    app.setWindowIcon(make_app_icon())

    preview_dir = Path(tempfile.gettempdir()) / "otc_vision_preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    db_path = preview_dir / "observations_phase6.sqlite3"
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_path) + suffix)
        if candidate.exists():
            candidate.unlink()

    store = ConfigStore(preview_dir / "config.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.region = REGION
    config.analysis.price_top = 1.0862
    config.analysis.price_bottom = 1.0842
    config.analysis.store_observations = False
    config.analysis.compare_pixels = False
    config.signals.min_score = 85
    config.signals.min_score_difference = 20
    config.signals.data_quality_threshold = 90
    config.signals.latency_threshold_ms = 250
    store.save(config)

    frame, _ = make_chart(candles=trend_candles())

    dashboard = Dashboard(store, observation_path=db_path)
    dashboard.resize(1440, 1000)
    dashboard._stats = healthy_stats()
    dashboard._worker = _RunningWorker()
    dashboard.show()
    _pump(app, 0.4)
    dashboard._on_tick()
    app.processEvents()

    confirming_path = preview_dir / "signal_panel_confirming_phase6.png"
    for index in (1, 2, 3):
        dashboard._on_frame(_packet(frame, index))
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
        if index == 1:
            dashboard.signal_panel.grab().save(str(confirming_path), "PNG")
            print("confirming status:", dashboard.signal_panel.status_text.text())

    if not _wait_for(
        app,
        lambda: dashboard._signal_assessment is not None
        and dashboard._signal_assessment.state == CONFIRMED,
    ):
        print("signal did not reach CONFIRMED; check the gate output")
        dashboard._worker = None
        dashboard.close()
        return 1

    assessment = dashboard._signal_assessment
    print("session:", dashboard._session_id)
    print("visible candles:", dashboard._technical.candle_count if dashboard._technical else 0)
    print("data quality:", dashboard.observation_panel.quality_tile.value.text())
    print("expiration agreement:", assessment.agreement)
    print("direction:", assessment.direction)
    print("state:", assessment.state)
    print("status:", assessment.status)
    print("bull score:", f"{assessment.bull_score:.1f}/100")
    print("bear score:", f"{assessment.bear_score:.1f}/100")
    print("separation:", f"{assessment.separation:.0f}")
    print("expiration:", assessment.expiration)
    print("expires in:", f"{assessment.expires_in:.1f}s")
    for gate in assessment.gates:
        verdict = "PASS" if gate.passed else "FAIL"
        detail = f" \u00b7 {gate.detail}" if gate.detail else ""
        print(f"  {gate.key:14} {verdict}{detail}")

    dashboard_path = preview_dir / "dashboard_phase6.png"
    panel_path = preview_dir / "signal_panel_phase6.png"
    if not dashboard.grab().save(str(dashboard_path), "PNG"):
        print("could not save dashboard screenshot")
    if not dashboard.signal_panel.grab().save(str(panel_path), "PNG"):
        print("could not save signal-panel screenshot")
    print("confirming PNG:", confirming_path)
    print("dashboard PNG:", dashboard_path)
    print("panel PNG:", panel_path)

    dashboard._worker = None
    dashboard.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
