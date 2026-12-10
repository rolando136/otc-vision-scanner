"""Expiration strategy selector (MIXED all-five or FOCUSED single)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from config import EXPIRATIONS, SCANNING_MODES
from ui.widgets import Card

MODES = (
    ("MIXED \u00b7 all five strategies", "MIXED"),
    ("FOCUSED \u00b7 one expiration", "FOCUSED"),
)


class ExpirationSelector(Card):
    """Selects which expiration strategies are active.

    The selection is consumed by the technical read and the Phase 6 signal
    engine; the engine only emits advisory labels.
    """

    selectionChanged = Signal(str, list)

    def __init__(
        self,
        mode: str = "MIXED",
        expirations: list[int] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Expiration focus", parent=parent)
        self._mode = mode if mode in SCANNING_MODES else "MIXED"
        self._expirations = list(expirations or EXPIRATIONS)

        self.mode_combo = QComboBox()
        for label, value in MODES:
            self.mode_combo.addItem(label, value)
        index = self.mode_combo.findData(self._mode)
        self.mode_combo.setCurrentIndex(max(0, index))
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.body.addWidget(self.mode_combo)

        pill_row = QHBoxLayout()
        pill_row.setSpacing(5)
        self._group = QButtonGroup(self)
        self._group.setExclusive(False)
        self.pills: dict[int, QPushButton] = {}
        for seconds in EXPIRATIONS:
            button = QPushButton(f"{seconds}s")
            button.setProperty("role", "pill")
            button.setCheckable(True)
            button.clicked.connect(lambda _checked, s=seconds: self._on_pill_clicked(s))
            self._group.addButton(button)
            self.pills[seconds] = button
            pill_row.addWidget(button)
        pill_row.addStretch(1)
        self.body.addLayout(pill_row)

        self.hint = QLabel()
        self.hint.setProperty("role", "tiny")
        self.hint.setWordWrap(True)
        self.body.addWidget(self.hint)

        self._apply_state()

    def _on_mode_changed(self, _index: int) -> None:
        mode = self.mode_combo.currentData()
        self._mode = mode if mode in SCANNING_MODES else "MIXED"
        if self._mode == "MIXED":
            self._expirations = list(EXPIRATIONS)
        else:
            current = [s for s in EXPIRATIONS if s in self._expirations]
            self._expirations = [current[0]] if current else [10]
        self._apply_state()
        self.selectionChanged.emit(self._mode, list(self._expirations))

    def _apply_state(self) -> None:
        mixed = self._mode == "MIXED"
        for seconds, button in self.pills.items():
            button.blockSignals(True)
            button.setChecked(mixed or seconds in self._expirations)
            button.setEnabled(not mixed)
            button.blockSignals(False)
        if mixed:
            self.hint.setText(
                "All five expiration engines are evaluated independently. "
                "Each keeps its own thresholds and weights."
            )
        else:
            self.hint.setText(
                "Only the selected expiration is scored and eligible for a "
                "confirmed advisory signal."
            )

    def _on_pill_clicked(self, seconds: int) -> None:
        if self._mode != "FOCUSED":
            return
        self._expirations = [seconds]
        for value, button in self.pills.items():
            button.blockSignals(True)
            button.setChecked(value == seconds)
            button.blockSignals(False)
        self.selectionChanged.emit(self._mode, list(self._expirations))

    def set_selection(self, mode: str, expirations: list[int]) -> None:
        self._mode = mode if mode in SCANNING_MODES else "MIXED"
        self._expirations = list(expirations) or list(EXPIRATIONS)
        if self._mode == "MIXED":
            self._expirations = list(EXPIRATIONS)
        elif len(self._expirations) != 1:
            self._expirations = [self._expirations[0]]
        index = self.mode_combo.findData(self._mode)
        self.mode_combo.blockSignals(True)
        self.mode_combo.setCurrentIndex(max(0, index))
        self.mode_combo.blockSignals(False)
        self._apply_state()

    def mode(self) -> str:
        return self._mode

    def active_expirations(self) -> list[int]:
        return list(self._expirations)
