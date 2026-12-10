"""UI construction smoke test (does not execute trades or open dialogs)."""

from __future__ import annotations

from config import AppConfig, CaptureConfig, SignalConfig
from ui.dashboard import Dashboard
from utils.configuration import ConfigStore


def test_dashboard_builds_and_persists(tmp_path, qtbot) -> None:
    store = ConfigStore(tmp_path / "config.json")
    store.save(
        AppConfig(
            capture=CaptureConfig(
                region={"x": 20, "y": 20, "w": 640, "h": 360},
                target_fps=18,
            ),
            signals=SignalConfig(asset="GBP/USD OTC", min_score=88),
        )
    )

    window = Dashboard(store, observation_path=tmp_path / "observations.sqlite3")
    qtbot.addWidget(window)

    assert "OTC Vision Scanner" in window.windowTitle()
    assert window.asset_label.text() == "GBP/USD OTC"
    assert window.capture_panel.fps() == 18
    assert window.config.signals.min_score == 88
    assert window.signal_panel.direction.text() == "WAIT"
    assert window.preview is not None

    # Closing must persist the config and release the log handler.
    window.close()
    assert store.path.exists()


def test_focused_expiration_is_single(qtbot) -> None:
    from ui.expiration_selector import ExpirationSelector

    selector = ExpirationSelector(mode="FOCUSED", expirations=[15])
    qtbot.addWidget(selector)
    assert selector.mode() == "FOCUSED"
    assert selector.active_expirations() == [15]

    selector.pills[30].click()
    assert selector.active_expirations() == [30]
    assert selector.pills[30].isChecked()
    assert not selector.pills[15].isChecked()

    selector.set_selection("MIXED", [30])
    assert selector.active_expirations() == [5, 10, 15, 30, 60]
    assert all(button.isChecked() for button in selector.pills.values())


def test_preview_stale_state(qtbot) -> None:
    from PySide6.QtGui import QColor, QImage
    from ui.preview_widget import PreviewWidget
    from ui.theme import COLORS

    preview = PreviewWidget()
    qtbot.addWidget(preview)
    preview.resize(320, 240)
    image = QImage(64, 48, QImage.Format.Format_ARGB32)
    image.fill(QColor("#102030"))
    preview.set_frame(image, resolution="64 x 48 px", meta="test")
    preview.set_live(True)
    preview.set_stale(True, 1.4)
    assert preview._stale is True
    assert preview._live is True
    rendered = preview.grab().toImage()
    center = rendered.pixelColor(rendered.width() // 2, rendered.height() // 2)
    assert center != QColor(COLORS["danger"])


def test_region_dialog_maps_scaled_selection_to_physical_pixels(qtbot) -> None:
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QImage
    from ui.region_selector import RegionSelectorDialog

    image = QImage(400, 200, QImage.Format.Format_ARGB32)
    dialog = RegionSelectorDialog(image, QPoint(-100, 50))
    qtbot.addWidget(dialog)
    dialog._scale = 0.5
    dialog.canvas._selection = QRect(20, 10, 100, 40)
    region = dialog.selected_region()
    assert region == {"x": -60, "y": 70, "w": 200, "h": 80}


def test_dashboard_capture_end_to_end(tmp_path, qtbot) -> None:
    from vision.screen_capture import probe_environment

    info = probe_environment()
    if not info.capture_ok or not info.monitors:
        import pytest

        pytest.skip("Screen capture unavailable in this environment")

    monitor = info.monitors[1]
    region = {
        "x": int(monitor["left"]) + 6,
        "y": int(monitor["top"]) + 6,
        "w": 96,
        "h": 64,
    }
    store = ConfigStore(tmp_path / "config.json")
    store.save(
        AppConfig(
            capture=CaptureConfig(region=region, target_fps=12),
            signals=SignalConfig(asset="EUR/USD OTC"),
        )
    )
    window = Dashboard(store, observation_path=tmp_path / "observations.sqlite3")
    qtbot.addWidget(window)
    try:
        window._start_capture()
        qtbot.waitUntil(
            lambda: window._stats is not None and window._stats.frames >= 2,
            timeout=6000,
        )
        qtbot.waitUntil(lambda: window.preview._image is not None, timeout=2000)
        assert window._is_capturing()
        assert "LIVE" in window.capture_chip.text.text().upper()
        assert window.config.capture.region == region
        qtbot.waitUntil(lambda: window._analysis is not None, timeout=6000)
        assert window.vision_panel.candles_tile.value.text() != ""
    finally:
        window._stop_capture(user=False)
        assert not window._is_capturing()
        window.close()


def test_snapshot_failure_restores_window_before_warning(tmp_path, qtbot, monkeypatch) -> None:
    """A failed snapshot while hidden must re-show the window before any dialog."""
    import ui.dashboard as dashboard_module
    from vision.screen_capture import CaptureError

    region = {"x": 0, "y": 0, "w": 40, "h": 40}
    store = ConfigStore(tmp_path / "config.json")
    store.save(AppConfig(capture=CaptureConfig(region=region)))
    window = Dashboard(store, observation_path=tmp_path / "observations.sqlite3")
    qtbot.addWidget(window)

    def boom(_region):
        raise CaptureError("simulated capture failure")

    warnings: list[bool] = []
    assert window._scanner_overlaps(region) is False
    monkeypatch.setattr(dashboard_module, "screenshot_once", boom)
    monkeypatch.setattr(
        dashboard_module.QMessageBox,
        "warning",
        lambda *args, **kwargs: warnings.append(window.isVisible()),
    )
    monkeypatch.setattr(window, "_scanner_overlaps", lambda _region: True)

    try:
        window.show()
        qtbot.waitExposed(window)
        window._take_snapshot(auto=False)
        assert window.isVisible()
        assert warnings == [True]

        warnings.clear()
        window._take_snapshot(auto=True)
        assert window.isVisible()
        assert warnings == []
    finally:
        window.close()


