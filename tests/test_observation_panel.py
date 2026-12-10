"""Observation panel rendering and storage-toggle tests."""

from __future__ import annotations

from analysis.quality import assess_quality
from tests.observation_helpers import (
    calibrated_analysis,
    healthy_stats,
    make_observation,
)
from ui.observation_panel import ObservationPanel


def test_panel_defaults_and_storage_controls(qtbot, tmp_path) -> None:
    panel = ObservationPanel(store_enabled=True)
    qtbot.addWidget(panel)

    assert panel.stored_tile.value.text() == "0"
    assert panel.quality_tile.value.text() == "\u2014"
    assert panel.store_box.isChecked()

    panel.set_store_enabled(False)
    assert not panel.store_box.isChecked()
    panel.set_store_enabled(True)
    assert panel.store_box.isChecked()

    path = tmp_path / "observations.sqlite3"
    panel.set_store_path(path)
    assert "observations.sqlite3" in panel.path_label.text()
    assert panel.path_label.toolTip() == str(path)

    panel.begin_session("20261209-120000", path)
    assert "20261209-120000" in panel.session_label.text()
    assert panel.stored_tile.value.text() == "0"


def test_panel_reports_quality_and_saved_observation(qtbot) -> None:
    panel = ObservationPanel()
    qtbot.addWidget(panel)
    analysis, report = calibrated_analysis()
    quality = assess_quality(analysis, report=report, stats=healthy_stats())
    observation = make_observation(analysis, report, quality=quality)

    panel.set_quality(quality)
    assert panel.quality_tile.value.text() == f"{quality.score:.0f}"

    panel.update_observation(
        observation, stored_count=1, saved=True, duplicate=False
    )
    assert panel.stored_tile.value.text() == "1"
    assert panel.continuity_tile.value.text() == "new"
    assert panel.last_tile.value.text()
    assert "Stored" in panel.detail_label.text()

    duplicate = make_observation(
        analysis,
        report,
        quality=quality,
        frame_index=2,
    )
    from dataclasses import replace

    duplicate = replace(
        duplicate,
        continuity="same",
        observation_id=observation.observation_id + "-dup",
    )
    panel.update_observation(
        duplicate, stored_count=1, saved=False, duplicate=True
    )
    assert panel.stored_tile.value.text() == "1"
    assert panel.continuity_tile.value.text() == "duplicate"
    assert "Duplicate" in panel.detail_label.text()


def test_panel_store_toggle_emits_and_reset_keeps_count(qtbot) -> None:
    panel = ObservationPanel()
    qtbot.addWidget(panel)
    panel.set_stored(4)

    with qtbot.waitSignal(panel.storeToggled, timeout=1000) as blocker:
        panel.store_box.setChecked(False)
    assert blocker.args == [False]

    panel.reset_frame()
    assert panel.quality_tile.value.text() == "\u2014"
    assert panel.stored_tile.value.text() == "4"
