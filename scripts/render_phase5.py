"""Render the Phase 5 technical read inside the real dashboard.

Feeds one synthetic rising chart (drawing primitives, not market data), waits for
the background analyzer to validate it, then writes dashboard and technical-panel
PNGs for visual verification. The candles form a deliberate uptrend so the
indicator read is checkable by eye; the output is still a bias summary, never a
CALL/PUT instruction.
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

from tests.observation_helpers import healthy_stats
from tests.synthetic import SynthCandle, make_chart
from ui.dashboard import Dashboard
from ui.theme import apply_theme
from ui.widgets import make_app_icon
from utils.configuration import ConfigStore
from vision.screen_capture import FramePacket

REGION = {"x": 0, "y": 0, "w": 640, "h": 400}


def trend_candles() -> list[SynthCandle]:
    """A deliberate rising series with a few pullback candles."""
    candles: list[SynthCandle] = []
    for index in range(18):
        base = 300 - index * 13
        direction = "bear" if index in {5, 11, 15} else "bull"
        candles.append(
            SynthCandle(
                center=70 + index * 30,
                width=9,
                high=base - 26,
                low=base + 26,
                body_top=base - 16,
                body_bottom=base + 16,
                direction=direction,
            )
        )
    return candles


def _pump(app: QApplication, seconds: float) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)


def main() -> int:
    app = QApplication(sys.argv)
    apply_theme(app)
    app.setWindowIcon(make_app_icon())

    preview_dir = Path(tempfile.gettempdir()) / "otc_vision_preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    db_path = preview_dir / "observations_phase5.sqlite3"
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_path) + suffix)
        if candidate.exists():
            candidate.unlink()

    store = ConfigStore(preview_dir / "config.json")
    config = store.load()
    config.capture.region = REGION
    config.analysis.price_top = 1.0862
    config.analysis.price_bottom = 1.0842
    config.analysis.region = REGION
    config.analysis.store_observations = True
    config.analysis.compare_pixels = False
    store.save(config)

    frame, _ = make_chart(candles=trend_candles())
    packet = FramePacket(
        frame=frame,
        index=1,
        monotonic_ts=time.perf_counter(),
        wall_time=datetime.now(UTC),
        capture_ms=2.4,
        region=REGION,
    )

    dashboard = Dashboard(store, observation_path=db_path)
    dashboard.resize(1440, 1020)
    dashboard._stats = healthy_stats()
    dashboard.show()
    dashboard._on_frame(packet)

    deadline = time.time() + 6.0
    while time.time() < deadline and dashboard._technical is None:
        app.processEvents()
        time.sleep(0.03)
    _pump(app, 0.4)

    print("session:", dashboard._session_id)
    print("stored observations:", dashboard._stored_count)
    print("data quality:", dashboard.observation_panel.quality_tile.value.text())
    print("continuity:", dashboard.observation_panel.continuity_tile.value.text())
    print("database:", db_path)
    snapshot = dashboard._technical
    if snapshot is None:
        print("No technical read; check the data-quality gate output")
        dashboard.close()
        return 1

    print("visible candles:", snapshot.candle_count)
    print("price source:", snapshot.source_label)
    print("expiration agreement:", snapshot.agreement)
    print("signal direction (must stay WAIT):", dashboard.signal_panel.direction.text())
    for item in snapshot.strategies:
        print(
            f"  {item.seconds:>2}s  {item.direction:<8} "
            f"strength {item.strength:5.0f}/100  "
            f"window {item.window_used}/{item.window_preferred}"
        )

    dashboard_path = preview_dir / "dashboard_phase5.png"
    if not dashboard.grab().save(str(dashboard_path), "PNG"):
        print("Could not save dashboard render")
        dashboard.close()
        return 1
    print(dashboard_path)

    panel_path = preview_dir / "technical_panel.png"
    if not dashboard.technical_panel.grab().save(str(panel_path), "PNG"):
        print("Could not save technical panel render")
        dashboard.close()
        return 1
    print(panel_path)

    dashboard.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
