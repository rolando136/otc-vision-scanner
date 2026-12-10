"""Phase 8 About dialog with version, safety contract, and credits."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from config import APP_NAME, APP_TAGLINE, APP_VERSION
from ui.theme import COLORS


class AboutDialog(QDialog):
    """About dialog with version, safety contract, credits, and local data paths."""

    def __init__(
        self,
        *,
        config_path: Path | None = None,
        observation_path: Path | None = None,
        signal_history_path: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        self.setModal(True)
        self.setMinimumSize(620, 540)
        self.setMaximumSize(820, 640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header with app name and version
        header = QWidget()
        header.setStyleSheet(f"background-color: {COLORS['surface']}; padding: 20px;")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(24, 20, 24, 16)
        header_layout.setSpacing(6)

        title = QLabel(APP_NAME)
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #F0F7FD;")
        header_layout.addWidget(title)

        tagline = QLabel(APP_TAGLINE)
        tagline.setProperty("role", "muted")
        header_layout.addWidget(tagline)

        version_label = QLabel(f"Version {APP_VERSION}")
        version_label.setStyleSheet("font-size: 11px; color: #8FA3B6; margin-top: 4px;")
        header_layout.addWidget(version_label)

        layout.addWidget(header)

        # Scrollable content area
        content = QTextBrowser()
        content.setOpenExternalLinks(True)
        content.setStyleSheet(
            f"""
            QTextBrowser {{
                background-color: {COLORS['background']};
                border: none;
                padding: 20px 24px;
                color: #D4E2ED;
            }}
            """
        )
        content.setHtml(self._build_content(config_path, observation_path, signal_history_path))
        layout.addWidget(content, 1)

        # Footer with close button
        footer = QWidget()
        footer.setStyleSheet(f"background-color: {COLORS['surface']};")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(22, 12, 22, 12)
        footer_layout.addStretch(1)

        close_btn = QPushButton("Close")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        footer_layout.addWidget(close_btn)

        layout.addWidget(footer)

    def _build_content(
        self,
        config_path: Path | None,
        observation_path: Path | None,
        signal_history_path: Path | None,
    ) -> str:
        config_line = ""
        if config_path:
            config_line = f"<p><strong>Configuration:</strong><br><code>{config_path}</code></p>"

        obs_line = ""
        if observation_path:
            obs_line = f"<p><strong>Observations:</strong><br><code>{observation_path}</code></p>"

        history_line = ""
        if signal_history_path:
            history_line = f"<p><strong>Signal history:</strong><br><code>{signal_history_path}</code></p>"

        local_data_section = ""
        if config_line or obs_line or history_line:
            local_data_section = f"""
            <h3 style="color: #F0F7FD; margin-top: 24px;">Local data</h3>
            {config_line}
            {obs_line}
            {history_line}
            <p style="font-size: 11px; color: #7E91A3; margin-top: 8px;">
            All data is stored locally on this device. No information is transmitted to external servers.
            </p>
            """

        return f"""
        <style>
            h3 {{ color: #F0F7FD; font-size: 14px; font-weight: 700; margin-bottom: 10px; }}
            p {{ margin: 8px 0; line-height: 1.5; }}
            code {{ background-color: #0D1419; padding: 2px 6px; border-radius: 3px; font-size: 11px; }}
            ul {{ margin: 8px 0; padding-left: 20px; }}
            li {{ margin: 4px 0; }}
            strong {{ color: #B8D0E3; }}
        </style>

        <h3>Safety contract</h3>
        <p>
        OTC Vision Scanner is a <strong>read-only</strong> desktop tool. It observes screen pixels
        and provides technical confluence scores based on visible chart data.
        </p>
        <ul>
            <li>Never executes trades or clicks trading buttons</li>
            <li>Never accesses account credentials or cookies</li>
            <li>Only reads screen pixels from your selected region</li>
            <li>Confluence scores are technical checklists, not win probabilities</li>
            <li>No market data is fabricated; estimated prices inherit pixel resolution</li>
            <li>Snapshot-based outcomes are price-direction proxies, not trade P/L</li>
        </ul>
        <p style="font-weight: 600; color: #EAA869; margin-top: 12px;">
        Not financial advice. Use at your own risk.
        </p>

        <h3 style="margin-top: 24px;">What it does</h3>
        <p>
        The scanner detects chart boundaries, extracts visible candles, optionally calibrates
        estimated prices from axis labels, computes technical indicators (EMA, RSI, MACD), and
        applies a fixed multi-stage confirmation engine. Advisory CALL/PUT signals appear only
        when every hard gate passes across three distinct analyzed frames.
        </p>
        <p>
        Phase 7 adds local signal history: confirmed advisories are recorded in SQLite,
        lifecycle events are tracked (active → expired/invalidated → resolved), and outcomes
        are resolved strictly from later saved calibrated observations with matching context.
        Walk-forward validation provides descriptive chronological holdout summaries of the
        fixed recorded cohort; unresolved events are excluded and counted separately.
        </p>

        <h3 style="margin-top: 24px;">Credits</h3>
        <p>
        Built with PySide6 (Qt), OpenCV, NumPy, and mss for screen capture.
        Developed as a phased read-only vision scanner with deterministic tests
        and strict safety guardrails.
        </p>

        {local_data_section}
        """
