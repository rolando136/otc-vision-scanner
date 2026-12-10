"""Render the Phase 3 reconstruction view with synthetic pixels.

Produces the dashboard (reconstructed chart), the clean reconstruction and the
source-overlay comparison. The chart is synthetic drawing primitives, not market
data.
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

from analysis.pipeline import CalibrationSpec, analyze_frame  # noqa: E402
from analysis.reconstruction import compare_reconstruction  # noqa: E402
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
    store = ConfigStore(preview_dir / "config.json")
    config = store.load()
    region = {"x": 0, "y": 0, "w": 640, "h": 400}
    config.capture.region = region
    config.analysis.price_top = 1.0862
    config.analysis.price_bottom = 1.0842
    config.analysis.region = region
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

    dashboard = Dashboard(store)
    dashboard.resize(1440, 980)
    dashboard.show()
    dashboard._on_frame(packet)
    _pump(app, 2.0)

    analysis = analyze_frame(
        frame,
        spec=CalibrationSpec(
            price_top=1.0862,
            price_bottom=1.0842,
            expected_size=(640, 400),
        ),
    )
    report = compare_reconstruction(frame, analysis)
    print("analysis:", analysis.summary())
    print("reconstruction:", report.summary() if report else "none")
    if report:
        print("issues:", " | ".join(report.issues) or "none")

    dashboard_path = preview_dir / "dashboard_phase3.png"
    if not dashboard.grab().save(str(dashboard_path), "PNG"):
        print("Could not save dashboard render")
        return 1
    print(dashboard_path)

    dashboard.compare_box.setChecked(False)
    _pump(app, 0.3)
    clean_path = preview_dir / "chart_reconstructed.png"
    if not dashboard.chart_view.grab().save(str(clean_path), "PNG"):
        print("Could not save reconstructed chart")
        return 1
    print(clean_path)

    dashboard.compare_box.setChecked(True)
    _pump(app, 0.3)
    compare_path = preview_dir / "chart_compare.png"
    if not dashboard.chart_view.grab().save(str(compare_path), "PNG"):
        print("Could not save comparison chart")
        return 1
    print(compare_path)

    dashboard.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
