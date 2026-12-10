"""Dark visual theme and palette for the desktop dashboard."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

COLORS = {
    "bg": "#0A0E13",
    "surface": "#0F161E",
    "card": "#101923",
    "card_alt": "#0D151D",
    "border": "#1E2C3A",
    "border_soft": "#182430",
    "text": "#E8EFF7",
    "text_dim": "#C2D0DE",
    "muted": "#8194A6",
    "faint": "#5C6E80",
    "accent": "#2ED3B7",
    "accent_dim": "#1B7F70",
    "bull": "#2FD27C",
    "bear": "#FF5F7E",
    "warn": "#F2B84B",
    "danger": "#FF6B6B",
    "info": "#5AA9FF",
    "grid": "#16222D",
}

QSS = """
QMainWindow, QDialog, QWidget#Root {
    background-color: #0A0E13;
}
QWidget {
    color: #E8EFF7;
    font-family: "Segoe UI";
    font-size: 13px;
}
QLabel {
    background: transparent;
}
QLabel[role="appTitle"] {
    font-size: 17px;
    font-weight: 700;
    color: #F2F8FD;
    letter-spacing: 0.4px;
}
QLabel[role="appSubtitle"] {
    font-size: 11px;
    color: #7E91A3;
    letter-spacing: 0.3px;
}
QLabel[role="cardTitle"] {
    font-size: 13px;
    font-weight: 700;
    color: #DCE8F4;
    letter-spacing: 0.3px;
}
QLabel[role="caption"] {
    font-size: 10px;
    font-weight: 600;
    color: #7E91A3;
    letter-spacing: 1.1px;
}
QLabel[role="muted"] {
    color: #8194A6;
    font-size: 11px;
}
QLabel[role="tiny"] {
    color: #6E8092;
    font-size: 10px;
}
QLabel[role="value"] {
    font-size: 13px;
    font-weight: 600;
    color: #DCE8F4;
}
QLabel[role="mono"] {
    font-family: "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 11px;
    color: #9FB2C4;
}
QLabel[role="warning"] {
    color: #F2B84B;
    font-size: 11px;
}
QLabel[role="readonly"] {
    color: #6F8295;
    font-size: 10px;
}
QLabel[role="direction"] {
    font-size: 30px;
    font-weight: 800;
    letter-spacing: 2px;
    color: #F2B84B;
}

QFrame[role="card"] {
    background-color: #101923;
    border: 1px solid #1E2C3A;
    border-radius: 14px;
}
QFrame[role="statTile"] {
    background-color: #0C141C;
    border: 1px solid #182531;
    border-radius: 9px;
}
QFrame[role="chip"] {
    background-color: #0D151D;
    border: 1px solid #22303E;
    border-radius: 12px;
}
QFrame[role="separator"] {
    background-color: #1A2733;
    border: none;
    max-height: 1px;
}
QFrame[role="banner"] {
    background-color: #1E180C;
    border: 1px solid #4A3A12;
    border-radius: 10px;
}
QFrame[role="pill"] {
    background-color: #0E1A22;
    border: 1px solid #1E3A38;
    border-radius: 10px;
}
QFrame[role="history"] {
    background-color: #0C141C;
    border: 1px solid #182531;
    border-radius: 10px;
}

QPushButton {
    background-color: #16212C;
    border: 1px solid #243444;
    border-radius: 9px;
    padding: 7px 13px;
    color: #DCE7F2;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #1B2A38;
    border-color: #31485C;
}
QPushButton:pressed {
    background-color: #111E2A;
}
QPushButton:disabled {
    color: #566B7E;
    border-color: #1A2733;
    background-color: #0F1720;
}
QPushButton[role="primary"] {
    background-color: #2ED3B7;
    color: #04211B;
    border: 1px solid #2ED3B7;
}
QPushButton[role="primary"]:hover {
    background-color: #4AE2C8;
    border-color: #4AE2C8;
}
QPushButton[role="primary"]:pressed {
    background-color: #24B79E;
}
QPushButton[role="primary"]:disabled {
    background-color: #17433D;
    border-color: #17433D;
    color: #6C938C;
}
QPushButton[role="danger"] {
    background-color: transparent;
    border: 1px solid #5A2938;
    color: #FF8AA0;
}
QPushButton[role="danger"]:hover {
    background-color: #24131B;
    border-color: #7A364A;
}
QPushButton[role="ghost"] {
    background-color: transparent;
    border: 1px solid #243444;
    color: #AFC0D0;
}
QPushButton[role="ghost"]:hover {
    background-color: #141F2A;
    border-color: #31485C;
}
QPushButton[role="pill"] {
    border-radius: 12px;
    padding: 5px 11px;
    font-size: 11px;
    font-weight: 700;
    background-color: #101A23;
    border: 1px solid #22313F;
    color: #93A6B7;
}
QPushButton[role="pill"]:hover {
    border-color: #33506A;
    color: #D6E4F1;
}
QPushButton[role="pill"]:checked {
    background-color: #123A34;
    border-color: #2ED3B7;
    color: #79F0DA;
}
QPushButton[role="pill"]:checked:disabled {
    background-color: #0F2A26;
    border-color: #1E6A5F;
    color: #57B7A7;
}
QPushButton[role="pill"]:disabled {
    color: #5A6B7C;
    border-color: #1A2733;
}

QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {
    background-color: #0C151E;
    border: 1px solid #223140;
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 20px;
    color: #DCE8F4;
    selection-background-color: #1B4A43;
    selection-color: #E9FFF9;
}
QComboBox:hover, QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover {
    border-color: #31485C;
}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #2ED3B7;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #0E1821;
    border: 1px solid #243444;
    border-radius: 8px;
    padding: 4px;
    selection-background-color: #173A36;
    selection-color: #E9FFF9;
    outline: none;
}
QComboBox QAbstractItemView::item {
    padding: 5px 8px;
    border-radius: 5px;
}
QSpinBox::up-button, QSpinBox::down-button {
    width: 16px;
    background-color: #131F2A;
    border-left: 1px solid #223140;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {
    background-color: #1B2A38;
}

QPlainTextEdit {
    background-color: #080E14;
    border: 1px solid #182531;
    border-radius: 8px;
    color: #9FB2C4;
    font-family: "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 11px;
    padding: 6px;
    selection-background-color: #1B4A43;
}
QTextEdit {
    background-color: #080E14;
    border: 1px solid #182531;
    border-radius: 8px;
    color: #C2D0DE;
    padding: 8px;
}

QScrollArea {
    border: none;
    background: transparent;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #243444;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #33506A;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
}
QScrollBar::handle:horizontal {
    background: #243444;
    border-radius: 4px;
    min-width: 24px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

QProgressBar {
    background-color: #0A1118;
    border: 1px solid #182531;
    border-radius: 5px;
    max-height: 8px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    background-color: #2ED3B7;
    border-radius: 4px;
}
QProgressBar[bull="true"]::chunk {
    background-color: #2FD27C;
}
QProgressBar[bear="true"]::chunk {
    background-color: #FF5F7E;
}
QProgressBar[quality="true"]::chunk {
    background-color: #5AA9FF;
}

QSlider::groove:horizontal {
    height: 5px;
    background: #16222D;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #2ED3B7;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #D9F7F0;
    border: 2px solid #2ED3B7;
    width: 14px;
    height: 14px;
    margin: -6px 0;
    border-radius: 8px;
}

QTabWidget::pane {
    border: 1px solid #1E2C3A;
    border-radius: 10px;
    top: -1px;
    background: #0E161E;
}
QTabBar::tab {
    background: transparent;
    color: #8194A6;
    padding: 7px 16px;
    margin-right: 4px;
    border: 1px solid transparent;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background: #101923;
    color: #DCE8F4;
    border-color: #1E2C3A;
}
QTabBar::tab:hover {
    color: #DCE8F4;
}

QSplitter::handle {
    background: transparent;
    width: 10px;
    height: 10px;
}
QSplitter::handle:hover {
    background: #16222D;
}

QStatusBar {
    background: #080D12;
    color: #6E8092;
    border-top: 1px solid #14202B;
    font-size: 10px;
}
QStatusBar QLabel {
    color: #6E8092;
    font-size: 10px;
    padding: 2px 6px;
}

QToolTip {
    background-color: #101923;
    color: #DCE8F4;
    border: 1px solid #2A3C4C;
    border-radius: 6px;
    padding: 5px 8px;
}

QMessageBox {
    background-color: #101923;
}
QCheckBox {
    color: #AFC0D0;
    font-size: 11px;
    spacing: 7px;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid #2A3B4A;
    background: #0C151E;
}
QCheckBox::indicator:checked {
    background: #2ED3B7;
    border-color: #2ED3B7;
}
QCheckBox::indicator:hover {
    border-color: #3E6075;
}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(COLORS["bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(COLORS["surface"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(COLORS["card"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(COLORS["card"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(COLORS["card"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.BrightText, QColor(COLORS["bear"]))
    palette.setColor(QPalette.ColorRole.Link, QColor(COLORS["accent"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#1B4A43"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(COLORS["faint"]))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(COLORS["faint"]))
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(COLORS["faint"])
    )
    app.setPalette(palette)
    app.setStyleSheet(QSS)
