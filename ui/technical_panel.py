"""Phase 5 technical-indicator and strategy-read card."""

from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from analysis.technical import TechnicalSnapshot
from config import EXPIRATIONS
from ui.theme import COLORS
from ui.widgets import Card, StatTile


class TechnicalPanel(Card):
    """Explains indicator alignment without presenting a trade direction."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Technical analysis", parent=parent, spacing=8)
        badge = QLabel("PHASE 5 · INDICATORS")
        badge.setProperty("role", "tiny")
        badge.setStyleSheet(f"color: {COLORS['accent_dim']}; font-size: 9px;")
        self.add_header_widget(badge)

        self.mode_label = QLabel("Waiting for a measurable chart")
        self.mode_label.setProperty("role", "muted")
        self.mode_label.setWordWrap(True)
        self.body.addWidget(self.mode_label)

        metrics = QGridLayout()
        metrics.setSpacing(6)
        self.ema_tile = StatTile("EMA alignment")
        self.rsi_tile = StatTile("RSI")
        self.macd_tile = StatTile("MACD")
        self.structure_tile = StatTile("Swing structure")
        metrics.addWidget(self.ema_tile, 0, 0)
        metrics.addWidget(self.rsi_tile, 0, 1)
        metrics.addWidget(self.macd_tile, 1, 0)
        metrics.addWidget(self.structure_tile, 1, 1)
        self.body.addLayout(metrics)

        self.horizon_label = QLabel("Visible-candle horizons: short / medium / long")
        self.horizon_label.setProperty("role", "tiny")
        self.horizon_label.setWordWrap(True)
        self.body.addWidget(self.horizon_label)

        self.strategy_rows: dict[int, QLabel] = {}
        for seconds in EXPIRATIONS:
            row = QLabel(f"{seconds:>2}s  \u00b7  \u2014")
            row.setProperty("role", "mono")
            row.setWordWrap(True)
            row.setToolTip(
                "Technical bias only. This is not a CALL/PUT instruction, "
                "forecast, or probability."
            )
            self.strategy_rows[seconds] = row
            self.body.addWidget(row)

        self.detail_label = QLabel(
            "Indicator values will appear after at least four visible candles."
        )
        self.detail_label.setProperty("role", "muted")
        self.detail_label.setWordWrap(True)
        self.body.addWidget(self.detail_label)

        self.disclaimer = QLabel(
            "BIASES ARE EVIDENCE SUMMARIES, NOT CALL/PUT SIGNALS OR WIN PROBABILITIES."
        )
        self.disclaimer.setWordWrap(True)
        self.disclaimer.setStyleSheet(
            f"color: {COLORS['warn']}; font-size: 9px; font-weight: 700;"
        )
        self.body.addWidget(self.disclaimer)

    def set_snapshot(
        self, snapshot: TechnicalSnapshot | None, *, status: str = ""
    ) -> None:
        if snapshot is None:
            self.mode_label.setText(status or "Waiting for a measurable chart")
            self.ema_tile.set_value("\u2014")
            self.rsi_tile.set_value("\u2014")
            self.macd_tile.set_value("\u2014")
            self.structure_tile.set_value("\u2014")
            self.horizon_label.setText("Visible-candle horizons: short / medium / long")
            for seconds, row in self.strategy_rows.items():
                row.setText(f"{seconds:>2}s  \u00b7  \u2014")
                row.setStyleSheet("")
                row.setToolTip("No technical read is available for the current frame.")
            self.detail_label.setText(
                "Indicator values will appear after at least four visible candles."
            )
            return

        primary = snapshot.primary
        source = (
            "estimated axis prices"
            if snapshot.source_label == "estimated prices"
            else "relative pixel units"
        )
        self.mode_label.setText(
            f"{snapshot.candle_count} visible candles \u00b7 {source} \u00b7 "
            f"expiration profiles {snapshot.agreement}"
        )
        self.ema_tile.set_value(primary.ema_state)
        self.rsi_tile.set_value(
            f"{primary.rsi:.1f} \u00b7 {primary.rsi_state}"
            if primary.rsi is not None
            else "insufficient history"
        )
        self.macd_tile.set_value(primary.macd_state)
        self.structure_tile.set_value(primary.structure.label)

        horizon_parts: list[str] = []
        for horizon in snapshot.horizons:
            if horizon.available:
                horizon_parts.append(
                    f"{horizon.label}: {horizon.direction} {horizon.strength:.0f}/100"
                )
            else:
                horizon_parts.append(f"{horizon.label}: insufficient")
        self.horizon_label.setText(
            "Visible-candle horizons \u00b7 " + "  |  ".join(horizon_parts)
        )

        by_seconds = {item.seconds: item for item in snapshot.strategies}
        for seconds, row in self.strategy_rows.items():
            item = by_seconds.get(seconds)
            if item is None:
                row.setText(f"{seconds:>2}s  \u00b7  not selected")
                row.setStyleSheet(f"color: {COLORS['faint']};")
                row.setToolTip("This expiration is not in the selected analysis set.")
                continue
            if not item.available:
                row.setText(f"{seconds:>2}s  \u00b7  insufficient history")
                row.setStyleSheet(f"color: {COLORS['faint']};")
            else:
                color = {
                    "bullish": COLORS["bull"],
                    "bearish": COLORS["bear"],
                    "neutral": COLORS["warn"],
                }.get(item.direction, COLORS["muted"])
                row.setText(
                    f"{seconds:>2}s  \u00b7  {item.direction.upper()} \u00b7 "
                    f"strength {item.strength:.0f}/100 \u00b7 "
                    f"{item.window_used}/{item.window_preferred} candles"
                )
                row.setStyleSheet(f"color: {color};")
            row.setToolTip(
                f"{item.name}\nEvidence: {'; '.join(item.evidence)}\n{item.caveat}\n"
                "Technical bias only; not a CALL/PUT instruction, forecast, or probability. "
                "Strength is the magnitude of weighted technical evidence, not a probability."
            )

        primary_detail = (
            f"Indicators: {primary.periods.describe()}\n"
            f"ATR {primary.atr:.5g} ({primary.atr_pct:.3g}% of mean)"
            if primary.atr is not None and primary.atr_pct is not None
            else f"Indicators: {primary.periods.describe()}\nATR: insufficient history"
        )
        evidence = "\n".join(
            f"{item.seconds}s: {', '.join(item.evidence)}"
            for item in snapshot.strategies
            if item.available
        )
        notes = "\n".join(snapshot.notes)
        self.detail_label.setText(
            "\n".join(part for part in (primary_detail, evidence, notes) if part)
        )
