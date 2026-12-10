"""Compact, read-only Phase 7 signal history and outcome summary."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel

from backtesting.validation import outcome_metrics, walk_forward
from data.signal_history import SignalEvent
from ui.theme import COLORS
from ui.widgets import Card

_OUTCOME_LABELS = {
    "WIN": "FAVORABLE",
    "LOSS": "ADVERSE",
    "TIE": "UNCHANGED",
}


class SignalHistoryPanel(Card):
    """Shows recent lifecycle events and snapshot-proxy outcome counts."""

    def __init__(self, parent=None) -> None:
        super().__init__("Signal history", parent=parent, spacing=7)
        badge = QLabel("PHASE 7 · HISTORY")
        badge.setProperty("role", "tiny")
        badge.setStyleSheet(f"color: {COLORS['accent_dim']}; font-size: 9px;")
        self.add_header_widget(badge)

        self.disclaimer = QLabel(
            "Observed calibrated price-direction proxy only · not broker settlement, "
            "trade P/L or a win probability."
        )
        self.disclaimer.setProperty("role", "tiny")
        self.disclaimer.setWordWrap(True)
        self.body.addWidget(self.disclaimer)

        self.summary = QLabel("No confirmed signals recorded")
        self.summary.setProperty("role", "muted")
        self.summary.setWordWrap(True)
        self.body.addWidget(self.summary)

        self.validation = QLabel(
            "Walk-forward (descriptive): awaiting 6+ resolved proxies"
        )
        self.validation.setProperty("role", "tiny")
        self.validation.setWordWrap(True)
        self.body.addWidget(self.validation)

        self.rows = QLabel("History is local to this device.")
        self.rows.setProperty("role", "mono")
        self.rows.setWordWrap(True)
        self.body.addWidget(self.rows)

    def update_history(self, events: tuple[SignalEvent, ...]) -> None:
        if not events:
            self.summary.setText("No confirmed signals recorded")
            self.validation.setText(
                "Walk-forward (descriptive): awaiting 6+ resolved proxies"
            )
            self.rows.setText("No confirmed signal history yet.")
            return

        metrics = outcome_metrics(events)
        folds = walk_forward(events)
        pending = sum(event.status in ("ACTIVE", "EXPIRED") for event in events)
        invalidated = sum(event.status == "INVALIDATED" for event in events)
        self.summary.setText(
            f"Recorded {len(events)} · resolved proxy: {metrics.resolved} "
            f"({metrics.favorable} favorable / {metrics.adverse} adverse / "
            f"{metrics.unchanged} unchanged) · awaiting snapshot: {pending} "
            f"· invalidated: {invalidated}"
        )
        if folds:
            latest = folds[-1]
            self.validation.setText(
                f"Walk-forward (descriptive, {len(folds)} fold(s)): latest holdout "
                f"{latest.test.favorable}/{latest.test.resolved} favorable "
                f"({latest.test.adverse} adverse, {latest.test.unchanged} unchanged)"
            )
        elif metrics.resolved > 0:
            self.validation.setText(
                f"Walk-forward (descriptive): {metrics.resolved}/6 resolved proxies "
                "before first holdout fold"
            )
        else:
            self.validation.setText(
                "Walk-forward (descriptive): awaiting 6+ resolved proxies"
            )

        ordered = sorted(
            events,
            key=lambda event: (event.created_at, event.signal_id),
            reverse=True,
        )
        lines: list[str] = []
        for event in ordered[:8]:
            created = event.created_at.astimezone().strftime("%m-%d %H:%M:%S")
            outcome = _OUTCOME_LABELS.get(event.outcome or "", event.status)
            if event.entry_price is not None and event.exit_price is not None:
                price = f" · {event.entry_price:.6g} → {event.exit_price:.6g}"
            elif event.entry_price is not None:
                price = f" · entry~{event.entry_price:.6g}"
            else:
                price = " · relative pixels; no price outcome"
            lines.append(
                f"{created} · {event.asset} {event.direction} {event.score:.0f}/100"
                f" · {event.expiration_seconds}s · {outcome}{price}"
            )
        self.rows.setText("\n".join(lines))
