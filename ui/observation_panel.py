"""Phase 4 observation panel: validated snapshots and local persistence.

The panel reports *how trustworthy the current frame is* and *what has been
stored*, never a win probability. Storage only receives observations that pass
the data-quality gate; this card is the visible audit trail for that rule.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QLabel,
    QWidget,
)

from analysis.observations import Observation
from analysis.quality import DataQuality
from ui.theme import COLORS
from ui.widgets import Card, StatTile

_CONTINUITY_TEXT = {
    "new": "new",
    "continuing": "continuing",
    "jump": "jump",
    "same": "duplicate",
}
_CONTINUITY_COLOR = {
    "new": "info",
    "continuing": "bull",
    "jump": "warn",
    "same": "faint",
}


class ObservationPanel(Card):
    """Stored-count, quality verdict, continuity and storage controls."""

    storeToggled = Signal(bool)

    def __init__(
        self,
        store_enabled: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Observations", parent=parent)
        badge = QLabel("PHASE 4")
        badge.setProperty("role", "tiny")
        badge.setStyleSheet(f"color: {COLORS['accent_dim']}; font-size: 9px;")
        self.add_header_widget(badge)

        grid = QGridLayout()
        grid.setSpacing(6)
        self.stored_tile = StatTile("Stored", "0")
        self.quality_tile = StatTile("Data quality")
        self.continuity_tile = StatTile("Continuity")
        self.last_tile = StatTile("Last frame")
        grid.addWidget(self.stored_tile, 0, 0)
        grid.addWidget(self.quality_tile, 0, 1)
        grid.addWidget(self.continuity_tile, 1, 0)
        grid.addWidget(self.last_tile, 1, 1)
        self.body.addLayout(grid)

        self.detail_label = QLabel(
            "Validated frames become timestamped observations. Frames that "
            "fail the quality gate are never written."
        )
        self.detail_label.setProperty("role", "muted")
        self.detail_label.setWordWrap(True)
        self.body.addWidget(self.detail_label)

        self.session_label = QLabel()
        self.session_label.setProperty("role", "mono")
        self.session_label.setWordWrap(True)
        self.body.addWidget(self.session_label)

        self.path_label = QLabel()
        self.path_label.setProperty("role", "muted")
        self.path_label.setWordWrap(True)
        self.body.addWidget(self.path_label)

        self.store_box = QCheckBox("Store validated observations")
        self.store_box.setChecked(bool(store_enabled))
        self.store_box.setStyleSheet("font-size: 11px; color: #9CAFC1;")
        self.store_box.setToolTip(
            "When enabled, frames that pass the data-quality gate are written "
            "to the local observation database. Poor frames are never stored."
        )
        self.body.addWidget(self.store_box)
        self.store_box.toggled.connect(self.storeToggled)

        self.set_store_path(None)
        self.set_store_enabled(store_enabled)
        self.reset_frame()

    # -- configuration ----------------------------------------------------
    def set_store_enabled(self, enabled: bool) -> None:
        self.store_box.blockSignals(True)
        self.store_box.setChecked(bool(enabled))
        self.store_box.blockSignals(False)

    def set_store_path(self, path: str | Path | None) -> None:
        if path is None:
            self.path_label.setText("Observation database: not configured")
            self.path_label.setToolTip("")
            return
        text = str(path)
        self.path_label.setText(f"Observation database: {_elide_path(text, 54)}")
        self.path_label.setToolTip(text)

    def begin_session(self, session_id: str, path: str | Path | None = None) -> None:
        self.session_label.setText(f"Session {session_id}")
        if path is not None:
            self.set_store_path(path)
        self.set_stored(0)

    def set_stored(self, count: int) -> None:
        self.stored_tile.set_value(str(max(0, int(count))))

    # -- live state -------------------------------------------------------
    def reset_frame(self) -> None:
        self.quality_tile.set_value("\u2014")
        self.continuity_tile.set_value("\u2014")
        self.last_tile.set_value("\u2014")
        self.detail_label.setText(
            "Validated frames become timestamped observations. Frames that "
            "fail the quality gate are never written."
        )
        self.detail_label.setStyleSheet("")

    def set_quality(self, quality: DataQuality | None) -> None:
        if quality is None:
            self.quality_tile.set_value("\u2014")
            return
        color = {
            "good": COLORS["bull"],
            "degraded": COLORS["warn"],
            "poor": COLORS["danger"],
        }.get(quality.level, COLORS["faint"])
        self.quality_tile.set_value(f"{quality.score:.0f}", color)

    def set_notice(self, text: str, level: str = "muted") -> None:
        colors = {
            "muted": COLORS["muted"],
            "good": COLORS["bull"],
            "warn": COLORS["warn"],
            "danger": COLORS["danger"],
        }
        self.detail_label.setText(text)
        self.detail_label.setStyleSheet(
            f"font-size: 10px; color: {colors.get(level, COLORS['muted'])};"
        )

    def update_observation(
        self,
        observation: Observation,
        *,
        stored_count: int,
        saved: bool,
        duplicate: bool,
    ) -> None:
        self.set_stored(stored_count)
        continuity = observation.continuity
        self.continuity_tile.set_value(
            _CONTINUITY_TEXT.get(continuity, continuity),
            COLORS[_CONTINUITY_COLOR.get(continuity, "faint")],
        )
        stamp = observation.captured_at.astimezone().strftime("%H:%M:%S")
        self.last_tile.set_value(stamp)
        self.last_tile.setToolTip(
            f"{observation.captured_at.astimezone().strftime('%Y-%m-%d %H:%M:%S')} local"
        )

        count = observation.candle_count
        level = observation.quality_level.upper()
        if duplicate:
            self.set_notice(
                f"Duplicate frame suppressed \u00b7 {count} candles \u00b7 "
                f"quality {observation.quality_score:.0f} ({level})",
                "muted",
            )
        elif saved:
            delta = observation.count_delta
            delta_text = f"{delta:+d}" if delta else "0"
            self.set_notice(
                f"Stored \u00b7 {count} candles \u00b7 \u0394 {delta_text} \u00b7 "
                f"quality {observation.quality_score:.0f} ({level}) \u00b7 "
                f"continuity {continuity}",
                "good",
            )
        else:
            self.set_notice(
                f"Not stored \u00b7 {count} candles \u00b7 quality "
                f"{observation.quality_score:.0f} ({level})",
                "warn",
            )


def _elide_path(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return "\u2026" + text[-(limit - 1):]
