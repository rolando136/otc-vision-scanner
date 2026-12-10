"""Dialog for estimated price-axis calibration.

The user reads two axis values from the chart and enters them here. No OCR is
performed, so the mapping is always labeled estimated.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from analysis.chart_detection import ChartBounds
from config import AnalysisConfig


class CalibrationDialog(QDialog):
    def __init__(
        self,
        bounds: ChartBounds | None,
        current: AnalysisConfig,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Price calibration (estimated)")
        self.setMinimumWidth(430)
        self._bounds = bounds

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        intro = QLabel(
            "Read the two price labels shown on the chart's vertical axis and "
            "enter them below. The mapping between pixels and prices is linear "
            "and strictly estimated: it is not a broker quote and it does not "
            "guess values you cannot see."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        if bounds is not None:
            plot = QLabel(
                f"Detected plot: {bounds.w} \u00d7 {bounds.h} px at "
                f"({bounds.x}, {bounds.y}) \u00b7 {bounds.confidence * 100:.0f}% confidence"
            )
            plot.setWordWrap(True)
            layout.addWidget(plot)
        else:
            warning = QLabel(
                "No plot is currently detected. Start scanning so the chart is "
                "visible; the anchors are applied to the detected plot each frame."
            )
            warning.setWordWrap(True)
            warning.setStyleSheet("color: #E0A63A;")
            layout.addWidget(warning)

        form = QFormLayout()
        form.setSpacing(8)
        self.top_price = QLineEdit()
        self.top_price.setPlaceholderText("price at the top anchor, e.g. 1.08620")
        if current.price_top is not None:
            self.top_price.setText(f"{current.price_top:.8g}")
        form.addRow("Top-axis price", self.top_price)

        self.bottom_price = QLineEdit()
        self.bottom_price.setPlaceholderText("price at the bottom anchor, e.g. 1.08420")
        if current.price_bottom is not None:
            self.bottom_price.setText(f"{current.price_bottom:.8g}")
        form.addRow("Bottom-axis price", self.bottom_price)

        self.top_fraction = QDoubleSpinBox()
        self.top_fraction.setRange(0.0, 95.0)
        self.top_fraction.setDecimals(1)
        self.top_fraction.setSuffix(" %")
        self.top_fraction.setValue(float(current.top_fraction) * 100.0)
        self.top_fraction.setToolTip(
            "Vertical position of the top anchor inside the detected plot. "
            "0% is the top edge."
        )
        form.addRow("Top anchor position", self.top_fraction)

        self.bottom_fraction = QDoubleSpinBox()
        self.bottom_fraction.setRange(5.0, 100.0)
        self.bottom_fraction.setDecimals(1)
        self.bottom_fraction.setSuffix(" %")
        self.bottom_fraction.setValue(float(current.bottom_fraction) * 100.0)
        self.bottom_fraction.setToolTip(
            "Vertical position of the bottom anchor inside the detected plot. "
            "100% is the bottom edge."
        )
        form.addRow("Bottom anchor position", self.bottom_fraction)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._try_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _try_accept(self) -> None:
        try:
            values = self.values()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid calibration", str(exc))
            return
        if values["price_top"] <= values["price_bottom"]:
            QMessageBox.warning(
                self,
                "Invalid calibration",
                "The top price must be greater than the bottom price.",
            )
            return
        if values["bottom_fraction"] <= values["top_fraction"]:
            QMessageBox.warning(
                self,
                "Invalid calibration",
                "The bottom anchor must be positioned below the top anchor.",
            )
            return
        self.accept()

    def values(self) -> dict[str, float]:
        try:
            top = float(self.top_price.text().strip().replace(",", ""))
            bottom = float(self.bottom_price.text().strip().replace(",", ""))
        except ValueError as exc:
            raise ValueError("Enter both prices as plain numbers.") from exc
        if top <= 0 or bottom <= 0:
            raise ValueError("Prices must be positive numbers.")
        return {
            "price_top": top,
            "price_bottom": bottom,
            "top_fraction": self.top_fraction.value() / 100.0,
            "bottom_fraction": self.bottom_fraction.value() / 100.0,
        }
