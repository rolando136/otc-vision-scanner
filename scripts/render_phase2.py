"""Render the Phase 2 vision pipeline inside the real dashboard.

Uses a synthetic, clearly labeled chart image (not market data) so the
detection overlay, vision panel and estimated calibration can be inspected
without exposing the user's screen. Also writes a standalone annotated frame.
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
from tests.synthetic import make_chart  # noqa: E402
from ui.dashboard import Dashboard  # noqa: E402
from ui.theme import apply_theme  # noqa: E402
from ui.widgets import make_app_icon  # noqa: E402
from utils.configuration import ConfigStore  # noqa: E402
from vision.screen_capture import FramePacket  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)
    apply_theme(app)
    app.setWindowIcon(make_app_icon())

    preview_dir = Path(tempfile.gettempdir()) / "otc_vision_preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    store = ConfigStore(preview_dir / "config.json")
    config = store.load()
    config.capture.region = {"x": 0, "y": 0, "w": 640, "h": 400}
    config.analysis.price_top = 1.0862
    config.analysis.price_bottom = 1.0842
    config.analysis.region = {"x": 0, "y": 0, "w": 640, "h": 400}
    store.save(config)

    frame, _ = make_chart()
    packet = FramePacket(
        frame=frame,
        index=1,
        monotonic_ts=time.perf_counter(),
        wall_time=datetime.now(timezone.utc),
        capture_ms=2.4,
        region=config.capture.region,
    )

    dashboard = Dashboard(store)
    dashboard.resize(1440, 980)
    dashboard.show()
    dashboard._on_frame(packet)

    deadline = time.time() + 2.5
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)

    analysis = analyze_frame(
        frame,
        spec=CalibrationSpec(
            price_top=1.0862,
            price_bottom=1.0842,
            expected_size=(640, 400),
        ),
    )
    print(
        "analysis:",
        analysis.summary(),
        "| method:",
        analysis.bounds.method if analysis.bounds else "none",
        "| calibration:",
        analysis.calibration_note,
    )

    path = preview_dir / "dashboard_phase2.png"
    if not dashboard.grab().save(str(path), "PNG"):
        print("Could not save dashboard render")
        return 1
    print(path)

    annotated = preview_dir / "phase2_annotated.png"
    image = dashboard.preview.grab()
    if not image.save(str(annotated), "PNG"):
        print("Could not save annotated preview")
        return 1
    print(annotated)

    from ui.calibration_dialog import CalibrationDialog

    dialog = CalibrationDialog(
        analysis.bounds,
        config.analysis,
        dashboard,
    )
    dialog.show()
    deadline = time.time() + 0.5
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)
    dialog_path = preview_dir / "calibration.png"
    if not dialog.grab().save(str(dialog_path), "PNG"):
        print("Could not save calibration dialog render")
        return 1
    print(dialog_path)
    dialog.close()

    dashboard.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
