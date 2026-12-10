"""Reconstructed-chart rendering and dashboard wiring tests."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from PySide6.QtCore import QPoint
from PySide6.QtGui import QImage, QPainter

from analysis.pipeline import CalibrationSpec, analyze_frame
from analysis.reconstruction import compare_reconstruction
from analysis.worker import AnalysisWorker
from tests.synthetic import make_chart
from ui.chart_view import ChartView
from ui.dashboard import Dashboard
from utils.configuration import ConfigStore
from vision.screen_capture import FramePacket


def _qimage(frame) -> QImage:
    return QImage(
        frame.data,
        int(frame.shape[1]),
        int(frame.shape[0]),
        int(frame.strides[0]),
        QImage.Format.Format_BGR888,
    ).copy()


def _render(widget) -> QImage:
    image = QImage(widget.width(), widget.height(), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    widget.render(painter, QPoint(0, 0))
    painter.end()
    return image


def _has_content(image: QImage) -> bool:
    background = (8, 14, 20)
    for y in range(0, image.height(), 6):
        for x in range(0, image.width(), 6):
            color = image.pixelColor(x, y)
            if (color.red(), color.green(), color.blue()) != background:
                return True
    return False


def _analysis():
    frame, _ = make_chart()
    spec = CalibrationSpec(
        price_top=1.1, price_bottom=1.09, expected_size=(640, 400)
    )
    return frame, analyze_frame(frame, spec=spec)


def test_empty_state_paints_without_analysis(qtbot) -> None:
    view = ChartView()
    qtbot.addWidget(view)
    view.resize(640, 260)
    image = _render(view)
    assert _has_content(image)
    assert view.compare_mode is False


def test_reconstruction_paints_and_compare_toggles(qtbot) -> None:
    frame, analysis = _analysis()
    report = compare_reconstruction(frame, analysis)
    assert report is not None

    view = ChartView()
    qtbot.addWidget(view)
    view.resize(640, 260)
    view.set_analysis(analysis, report, _qimage(frame))
    assert _has_content(_render(view))

    view.set_compare(True)
    assert view.compare_mode is True
    assert _has_content(_render(view))

    view.clear()
    assert view._analysis is None
    assert view._source is None
    assert _has_content(_render(view))


def test_worker_pairs_analysis_with_exact_frame(qtbot) -> None:
    worker = AnalysisWorker()
    worker.start()
    try:
        frame, _ = make_chart()
        meta = {"frame_index": 3, "region": {"x": 0, "y": 0, "w": 640, "h": 400}}
        with qtbot.waitSignal(worker.analysis_ready, timeout=5000) as blocker:
            worker.submit(frame, None, 250, meta)
        analysis, echoed, echoed_meta = blocker.args
        assert analysis.candle_count == 8
        assert echoed is frame
        assert echoed_meta is meta
    finally:
        worker.stop()
        assert worker.wait(2000)


def test_worker_does_not_reanalyze_without_new_frame(qtbot) -> None:
    worker = AnalysisWorker()
    emissions: list[tuple] = []
    worker.analysis_ready.connect(lambda *args: emissions.append(args))
    worker.start()
    try:
        frame, _ = make_chart()
        worker.submit(frame, None, 250)
        qtbot.waitUntil(lambda: len(emissions) == 1, timeout=3000)
        qtbot.wait(900)
        assert len(emissions) == 1
        worker.submit(frame, None, 250)
        qtbot.waitUntil(lambda: len(emissions) == 2, timeout=3000)
    finally:
        worker.stop()
        assert worker.wait(2000)


def test_dashboard_wires_reconstruction_report(qtbot, tmp_path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    region = {"x": 0, "y": 0, "w": 640, "h": 400}
    config.capture.region = region
    config.analysis.price_top = 1.1
    config.analysis.price_bottom = 1.09
    config.analysis.region = region
    store.save(config)

    window = Dashboard(store, observation_path=tmp_path / "observations.sqlite3")
    qtbot.addWidget(window)
    window.resize(1440, 900)

    frame, _ = make_chart()
    packet = FramePacket(
        frame=frame,
        index=1,
        monotonic_ts=time.perf_counter(),
        wall_time=datetime.now(timezone.utc),
        capture_ms=2.0,
        region=region,
    )
    window._on_frame(packet)
    qtbot.waitUntil(lambda: window._analysis is not None, timeout=6000)

    report = window.chart_view._report
    assert report is not None
    assert report.usable
    assert report.score >= 90.0
    assert "fit" in window.match_label.text()
    assert window.chart_view._analysis is window._analysis

    window.compare_box.setChecked(True)
    assert window.chart_view.compare_mode is True
    assert window.config.analysis.compare_pixels is True
