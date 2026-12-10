"""OTC Vision Scanner entry point.

Read-only trading analysis assistant. It never clicks trading buttons,
executes trades, or accesses broker credentials.
"""

from __future__ import annotations

import ctypes
import logging
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from config import APP_NAME, APP_VERSION
from ui.dashboard import Dashboard
from ui.theme import apply_theme
from ui.widgets import make_app_icon
from utils.configuration import ConfigStore, default_config_path
from utils.logging import configure_logging
from vision.window_detection import enable_dpi_awareness

log = logging.getLogger(__name__)


def main() -> int:
    # DPI awareness must be enabled before QApplication creates its platform plugin.
    enable_dpi_awareness()

    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "OTCVisionScanner.Phase1"
            )
        except (AttributeError, OSError):
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("OTCVisionScanner")
    app.setStyle("Fusion")

    log_path = configure_logging()
    apply_theme(app)
    app.setWindowIcon(make_app_icon())

    log.info("Starting %s %s", APP_NAME, APP_VERSION)
    log.info("Log file: %s", log_path)

    store = ConfigStore(default_config_path())
    dashboard = Dashboard(store)
    dashboard.show()

    def excepthook(exc_type, exc_value, tb) -> None:
        logging.getLogger("uncaught").critical(
            "Unhandled exception", exc_info=(exc_type, exc_value, tb)
        )
        QMessageBox.critical(
            dashboard,
            "Unexpected error",
            f"{exc_type.__name__}: {exc_value}\n\nDetails were written to:\n{log_path}",
        )

    sys.excepthook = excepthook
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
