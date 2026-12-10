"""Window enumeration and Brave detection tests."""

from __future__ import annotations

import sys

from vision.window_detection import (
    WindowInfo,
    brave_candidates,
    enumeration_support,
    is_brave_window,
    list_windows,
    sort_windows,
)


def _window(
    title: str,
    process: str = "brave.exe",
    klass: str = "Chrome_WidgetWin_1",
    handle: int = 1,
) -> WindowInfo:
    return WindowInfo(
        handle=handle,
        title=title,
        class_name=klass,
        process_name=process,
        pid=100,
        rect={"x": 10, "y": 20, "w": 800, "h": 600},
        client_rect={"x": 12, "y": 60, "w": 780, "h": 520},
    )


def test_is_brave_window_by_process_title_or_class() -> None:
    assert is_brave_window(_window("Pocket Option"))
    assert is_brave_window(_window("Some chart", process="brave-browser"))
    assert is_brave_window(_window("Other", process="x", klass="Brave"))
    assert not is_brave_window(_window("Chrome tab", process="chrome.exe", klass="Chrome"))
    assert not is_brave_window(_window("Firefox", process="firefox", klass="firefox"))


def test_brave_candidates_filters_and_preserves_fields() -> None:
    windows = [
        _window("Pocket Option - Brave", handle=1),
        _window("Docs", process="chrome.exe", klass="Chrome", handle=2),
        _window("Other Brave", process="brave.exe", handle=3),
    ]
    candidates = brave_candidates(windows)
    assert [w.handle for w in candidates] == [1, 3]
    assert candidates[0].client_rect["w"] == 780
    assert candidates[0].capture_rect["y"] == 60


def test_sort_windows_puts_brave_first() -> None:
    windows = [
        _window("Zeta", process="chrome.exe", klass="Chrome", handle=1),
        _window("Alpha Brave", handle=2),
        _window("Beta", process="notepad.exe", klass="Notepad", handle=3),
    ]
    ordered = sort_windows(windows)
    assert ordered[0].handle == 2
    assert {w.handle for w in ordered} == {1, 2, 3}


def test_enumeration_support_matches_platform() -> None:
    supported, note = enumeration_support()
    assert isinstance(supported, bool)
    assert isinstance(note, str) and note
    if sys.platform == "win32":
        assert supported


def test_list_windows_never_raises_and_returns_typed_entries() -> None:
    windows = list_windows()
    assert isinstance(windows, list)
    for window in windows:
        assert isinstance(window.handle, int)
        assert isinstance(window.title, str)
        assert set(window.rect) == {"x", "y", "w", "h"}
        assert window.rect["w"] > 0 and window.rect["h"] > 0
