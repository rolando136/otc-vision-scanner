"""Searchable OTC asset selector with manual confirmation."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QCompleter, QLabel, QWidget

from config import DEFAULT_ASSET, OTC_ASSETS
from ui.widgets import Card


class AssetSelector(Card):
    assetChanged = Signal(str)

    def __init__(self, asset: str = DEFAULT_ASSET, parent: QWidget | None = None) -> None:
        super().__init__("Asset", parent=parent)

        subtitle = QLabel("Search the list or type the OTC asset shown in Brave.")
        subtitle.setProperty("role", "muted")
        subtitle.setWordWrap(True)
        self.body.addWidget(subtitle)

        self.combo = QComboBox()
        self.combo.setEditable(True)
        self.combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.combo.setMaxVisibleItems(14)
        self.combo.addItems(list(OTC_ASSETS))
        self.combo.setCurrentText(asset or DEFAULT_ASSET)
        self.combo.setToolTip("Manual asset confirmation. The chart itself is never bound to a symbol automatically.")
        completer = self.combo.completer()
        if completer is not None:
            completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.body.addWidget(self.combo)

        note = QLabel("Verify the chart matches this label before scanning.")
        note.setProperty("role", "tiny")
        note.setWordWrap(True)
        self.body.addWidget(note)

        self._last_valid = self.combo.currentText().strip() or DEFAULT_ASSET
        self.combo.currentTextChanged.connect(self._on_text_changed)
        line_edit = self.combo.lineEdit()
        if line_edit is not None:
            line_edit.editingFinished.connect(self._on_editing_finished)

    def _on_text_changed(self, text: str) -> None:
        cleaned = " ".join(text.split())
        if cleaned:
            self._last_valid = cleaned
            self.assetChanged.emit(cleaned)

    def _on_editing_finished(self) -> None:
        text = self.combo.currentText().strip()
        if not text:
            self.combo.setCurrentText(self._last_valid)

    def asset(self) -> str:
        return self.combo.currentText().strip() or DEFAULT_ASSET

    def set_asset(self, asset: str) -> None:
        block = self.combo.blockSignals(True)
        self.combo.setCurrentText(asset or DEFAULT_ASSET)
        self.combo.blockSignals(block)
        self._last_valid = self.asset()
