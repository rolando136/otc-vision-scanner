"""Top-level window enumeration and Brave detection.

Windows uses the Win32 API directly (no pywin32 dependency). Linux uses
``wmctrl`` when available, which works on X11 and on XWayland sessions that
expose their windows. Unsupported environments return an empty list plus an
explanatory note instead of raising during startup.

Only window metadata is read. No browser automation, page content, cookies or
credentials are accessed.
"""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WindowInfo:
    """A capturable top-level window in physical screen pixels."""

    handle: int
    title: str
    class_name: str
    process_name: str
    pid: int
    rect: dict[str, int]  # outer window bounds
    client_rect: dict[str, int]  # browser content bounds (best effort)
    is_minimized: bool = False
    is_visible: bool = True

    @property
    def short_title(self) -> str:
        title = " ".join(self.title.split())
        return title if len(title) <= 64 else title[:61] + "..."

    @property
    def label(self) -> str:
        process = self.process_name or "unknown"
        return f"{self.short_title}  \u2014  {process}"

    @property
    def capture_rect(self) -> dict[str, int]:
        return dict(self.client_rect or self.rect)


def enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness so Win32/Qt/mss agree on pixels.

    Must run before QApplication is created. Safe to call more than once.
    """
    if sys.platform != "win32":
        return
    try:
        # PER_MONITOR_AWARE_V2
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        log.debug("DPI awareness could not be enabled", exc_info=True)


def is_brave_window(window: WindowInfo) -> bool:
    process = (window.process_name or "").lower()
    klass = (window.class_name or "").lower()
    title = (window.title or "").lower()
    return "brave" in process or "brave" in klass or "brave" in title


def brave_candidates(windows: list[WindowInfo]) -> list[WindowInfo]:
    return [w for w in windows if is_brave_window(w)]


def sort_windows(windows: list[WindowInfo]) -> list[WindowInfo]:
    """Brave windows first, then alphabetical by title."""
    return sorted(
        windows,
        key=lambda w: (not is_brave_window(w), w.title.lower(), w.handle),
    )


def enumeration_support() -> tuple[bool, str]:
    """Return (supported, human-readable note) for the current platform."""
    if sys.platform == "win32":
        return True, "Win32 EnumWindows"
    if sys.platform.startswith("linux"):
        if shutil.which("wmctrl"):
            return True, "wmctrl (X11/XWayland)"
        return (
            False,
            "wmctrl is not installed. Install it (e.g. 'sudo apt install wmctrl') "
            "to enumerate Brave windows, or select the chart region manually.",
        )
    return False, f"Window enumeration is not implemented on {sys.platform}."


def list_windows() -> list[WindowInfo]:
    """Enumerate capturable top-level windows. Never raises."""
    try:
        if sys.platform == "win32":
            return sort_windows(_list_windows_windows())
        if sys.platform.startswith("linux"):
            return sort_windows(_list_windows_linux())
        return []
    except Exception:
        log.exception("Window enumeration failed")
        return []


def window_screen_rect(handle: int) -> dict[str, int] | None:
    """Outer bounds of any window in physical pixels (Windows only)."""
    if sys.platform != "win32":
        return None
    try:
        rect = wintypes.RECT()
        if _user32.GetWindowRect(wintypes.HWND(int(handle)), ctypes.byref(rect)):
            return _rect_dict(rect)
    except Exception:
        log.debug("Could not read window rect for handle %s", handle, exc_info=True)
    return None


# ---------------------------------------------------------------------------
# Windows implementation
# ---------------------------------------------------------------------------
if sys.platform == "win32":  # pragma: no cover - platform specific
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        _dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:
        _dwmapi = None

    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
    _user32.EnumWindows.restype = wintypes.BOOL
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsIconic.restype = wintypes.BOOL
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.restype = ctypes.c_int
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetWindowRect.restype = wintypes.BOOL
    _user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetClientRect.restype = wintypes.BOOL
    _user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    _user32.ClientToScreen.restype = wintypes.BOOL
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = ctypes.c_long
    _user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _GWL_EXSTYLE = -20
    _WS_EX_TOOLWINDOW = 0x00000080
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _DWMWA_CLOAKED = 14

    def _window_title(hwnd: int) -> str:
        length = _user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buffer, length + 1)
        return buffer.value

    def _class_name(hwnd: int) -> str:
        buffer = ctypes.create_unicode_buffer(256)
        _user32.GetClassNameW(hwnd, buffer, 256)
        return buffer.value

    def _process_name(pid: int) -> str:
        if pid <= 0:
            return ""
        handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            buffer = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(buffer))
            if _kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return os.path.basename(buffer.value)
        finally:
            _kernel32.CloseHandle(handle)
        return ""

    def _is_cloaked(hwnd: int) -> bool:
        if _dwmapi is None:
            return False
        cloaked = ctypes.c_int(0)
        result = _dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd),
            wintypes.DWORD(_DWMWA_CLOAKED),
            ctypes.byref(cloaked),
            ctypes.sizeof(cloaked),
        )
        return result == 0 and cloaked.value != 0

    def _rect_dict(rect: wintypes.RECT) -> dict[str, int]:
        return {
            "x": int(rect.left),
            "y": int(rect.top),
            "w": int(rect.right - rect.left),
            "h": int(rect.bottom - rect.top),
        }

    def _list_windows_windows() -> list[WindowInfo]:
        windows: list[WindowInfo] = []

        def callback(hwnd: int, _lparam: int) -> bool:
            try:
                if not _user32.IsWindowVisible(hwnd):
                    return True
                title = _window_title(hwnd)
                if not title.strip():
                    return True
                exstyle = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
                if exstyle & _WS_EX_TOOLWINDOW:
                    return True
                if _is_cloaked(hwnd):
                    return True

                pid = wintypes.DWORD()
                _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

                outer = wintypes.RECT()
                if not _user32.GetWindowRect(hwnd, ctypes.byref(outer)):
                    return True
                rect = _rect_dict(outer)
                if rect["w"] <= 1 or rect["h"] <= 1:
                    return True

                client_widget = wintypes.RECT()
                client_rect = rect
                if _user32.GetClientRect(hwnd, ctypes.byref(client_widget)):
                    origin = wintypes.POINT(0, 0)
                    if _user32.ClientToScreen(hwnd, ctypes.byref(origin)):
                        cw = int(client_widget.right - client_widget.left)
                        ch = int(client_widget.bottom - client_widget.top)
                        if cw > 1 and ch > 1:
                            client_rect = {
                                "x": int(origin.x),
                                "y": int(origin.y),
                                "w": cw,
                                "h": ch,
                            }

                windows.append(
                    WindowInfo(
                        handle=int(hwnd),
                        title=title.strip(),
                        class_name=_class_name(hwnd),
                        process_name=_process_name(pid.value),
                        pid=int(pid.value),
                        rect=rect,
                        client_rect=client_rect,
                        is_minimized=bool(_user32.IsIconic(hwnd)),
                        is_visible=True,
                    )
                )
            except Exception:
                # A single unreadable window must never abort enumeration.
                log.debug("Skipping window during enumeration", exc_info=True)
            return True

        _user32.EnumWindows(_WNDENUMPROC(callback), 0)
        return windows


# ---------------------------------------------------------------------------
# Linux implementation
# ---------------------------------------------------------------------------
def _list_windows_linux() -> list[WindowInfo]:  # pragma: no cover - platform specific
    if not shutil.which("wmctrl"):
        log.warning("wmctrl is not installed; cannot enumerate windows")
        return []
    try:
        completed = subprocess.run(
            ["wmctrl", "-lGpx"],
            capture_output=True,
            text=True,
            timeout=4,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("wmctrl window enumeration failed: %s", exc)
        return []
    if completed.returncode != 0:
        log.warning("wmctrl returned %s: %s", completed.returncode, completed.stderr.strip())
        return []

    windows: list[WindowInfo] = []
    for line in completed.stdout.splitlines():
        parts = line.split(None, 9)
        if len(parts) < 9:
            continue
        try:
            handle = int(parts[0], 16)
            pid = int(parts[2])
            rect = {
                "x": int(parts[3]),
                "y": int(parts[4]),
                "w": int(parts[5]),
                "h": int(parts[6]),
            }
        except (TypeError, ValueError):
            continue
        class_name = parts[7]
        title = parts[9] if len(parts) > 9 else ""
        process_name = ""
        try:
            process_name = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
        except OSError:
            pass
        if rect["w"] <= 1 or rect["h"] <= 1:
            continue
        windows.append(
            WindowInfo(
                handle=handle,
                title=title.strip(),
                class_name=class_name,
                process_name=process_name,
                pid=pid,
                rect=rect,
                client_rect=dict(rect),
                is_minimized=False,
                is_visible=True,
            )
        )
    return windows
