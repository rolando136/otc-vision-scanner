"""Render the dashboard widget tree to a PNG for visual verification."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from ui.dashboard import Dashboard  # noqa: E402
from ui.theme import apply_theme  # noqa: E402
from ui.widgets import make_app_icon  # noqa: E402
from utils.configuration import ConfigStore  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)
    apply_theme(app)
    app.setWindowIcon(make_app_icon())

    preview_dir = Path(tempfile.gettempdir()) / "otc_vision_preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    store = ConfigStore(preview_dir / "config.json")
    config = store.load()
    config.capture.region = {"x": 0, "y": 0, "w": 1280, "h": 720}
    config.signals.asset = "EUR/USD OTC"
    store.save(config)

    dashboard = Dashboard(store)
    dashboard.resize(1440, 900)
    dashboard.show()

    deadline = time.time() + 1.5
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)

    path = preview_dir / "dashboard.png"
    if not dashboard.grab().save(str(path), "PNG"):
        print("Could not save dashboard render")
        return 1
    print(path)

    from ui.settings import SettingsDialog

    settings = SettingsDialog(config.signals)
    settings.show()
    deadline = time.time() + 0.5
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)
    settings_path = preview_dir / "settings.png"
    if not settings.grab().save(str(settings_path), "PNG"):
        print("Could not save settings render")
        return 1
    print(settings_path)
    settings.close()

    dashboard.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
