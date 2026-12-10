"""Launch the dashboard, capture its window, and close it gracefully.

Development verification helper (Phase 1). Not part of the product path.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vision.screen_capture import (  # noqa: E402
    list_monitors,
    save_frame_png,
    screenshot_once,
)
from vision.window_detection import enable_dpi_awareness, list_windows  # noqa: E402


def main() -> int:
    enable_dpi_awareness()
    process = subprocess.Popen([sys.executable, str(ROOT / "main.py")], cwd=str(ROOT))
    window = None
    try:
        deadline = time.time() + 25
        while time.time() < deadline:
            if process.poll() is not None:
                print(f"Application exited early with code {process.returncode}")
                return 1
            for candidate in list_windows():
                if candidate.pid == process.pid and "OTC Vision Scanner" in candidate.title:
                    window = candidate
                    break
            if window is not None:
                break
            time.sleep(0.5)

        if window is None:
            print("Dashboard window was not found")
            return 1

        time.sleep(1.5)
        if sys.platform == "win32":
            ctypes.windll.user32.SetForegroundWindow(window.handle)
            ctypes.windll.user32.ShowWindow(window.handle, 9)  # SW_RESTORE
        time.sleep(1.0)

        monitors = list_monitors()
        if not monitors:
            print("No monitors reported by mss")
            return 1
        virtual = monitors[0]
        base = window.client_rect or window.rect
        left = max(int(virtual["left"]), int(base["x"]))
        top = max(int(virtual["top"]), int(base["y"]))
        right = min(
            int(virtual["left"]) + int(virtual["width"]),
            int(base["x"]) + int(base["w"]),
        )
        bottom = min(
            int(virtual["top"]) + int(virtual["height"]),
            int(base["y"]) + int(base["h"]),
        )
        region = {"x": left, "y": top, "w": right - left, "h": bottom - top}

        packet = screenshot_once(region)
        destination = Path(tempfile.gettempdir()) / "otc_vision_phase1.png"
        save_frame_png(packet.frame, destination)
        print(f"WINDOW: {window.title}")
        print(f"RECT: {window.rect}")
        print(f"CLIENT: {window.client_rect}")
        print(f"SHOT: {destination} ({packet.width}x{packet.height})")
        print(f"PROCESS: {window.process_name} pid={window.pid}")
        return 0
    finally:
        if window is not None and sys.platform == "win32":
            ctypes.windll.user32.PostMessageW(window.handle, 0x0010, 0, 0)  # WM_CLOSE
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
