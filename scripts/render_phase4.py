"""Render the Phase 4 observation engine inside the real dashboard.

Feeds one synthetic chart frame (drawing primitives, not market data), waits for
the background analyzer to validate and store it, then writes dashboard and
observation-panel PNGs for visual verification.
"""

from __future__ import annotations

import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests.observation_helpers import healthy_stats  # noqa: E402
from tests.synthetic import make_chart  # noqa: E402
from ui.dashboard import Dashboard  # noqa: E402
from ui.theme import apply_theme  # noqa: E402
from ui.widgets import make_app_icon  # noqa: E402
from utils.configuration import ConfigStore  # noqa: E402
from vision.screen_capture import FramePacket  # noqa: E402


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
    db_path = preview_dir / "observations_phase4.sqlite3"
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_path) + suffix)
        if candidate.exists():
            candidate.unlink()

    store = ConfigStore(preview_dir / "config.json")
    config = store.load()
    region = {"x": 0, "y": 0, "w": 640, "h": 400}
    config.capture.region = region
    config.analysis.price_top = 1.0862
    config.analysis.price_bottom = 1.0842
    config.analysis.region = region
    config.analysis.store_observations = True
    config.analysis.compare_pixels = False
    store.save(config)

    frame, _ = make_chart()
    packet = FramePacket(
        frame=frame,
        index=1,
        monotonic_ts=time.perf_counter(),
        wall_time=datetime.now(timezone.utc),
        capture_ms=2.4,
        region=region,
    )

    dashboard = Dashboard(store, observation_path=db_path)
    dashboard.resize(1440, 980)
    dashboard._stats = healthy_stats()
    dashboard.show()
    dashboard._on_frame(packet)

    deadline = time.time() + 6.0
    while time.time() < deadline and dashboard._stored_count < 1:
        app.processEvents()
        time.sleep(0.03)
    _pump(app, 0.4)

    print("session:", dashboard._session_id)
    print("stored observations:", dashboard._stored_count)
    print("data quality:", dashboard.observation_panel.quality_tile.value.text())
    print("continuity:", dashboard.observation_panel.continuity_tile.value.text())
    print("database:", db_path)
    if dashboard._stored_count < 1:
        print("Observation was not stored; check the quality gate output")
        dashboard.close()
        return 1

    dashboard_path = preview_dir / "dashboard_phase4.png"
    if not dashboard.grab().save(str(dashboard_path), "PNG"):
        print("Could not save dashboard render")
        dashboard.close()
        return 1
    print(dashboard_path)

    panel_path = preview_dir / "observation_panel.png"
    if not dashboard.observation_panel.grab().save(str(panel_path), "PNG"):
        print("Could not save observation panel render")
        dashboard.close()
        return 1
    print(panel_path)

    dashboard.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
