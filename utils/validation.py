"""Small, dependency-free validation helpers.

These are used by configuration loading, the capture engine and the UI so that
invalid values degrade safely instead of crashing the application.
"""

from __future__ import annotations

from typing import Any, Mapping

MIN_REGION_SIZE = 8
MAX_REGION_SIZE = 20000


def clamp_int(value: Any, low: int, high: int, default: int | None = None) -> int:
    """Clamp ``value`` into ``[low, high]``. Invalid input falls back to default/low."""
    if default is None:
        default = low
    try:
        result = int(value)
    except (TypeError, ValueError):
        result = int(default)
    return max(low, min(high, result))


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def coerce_region(value: Any, *, min_size: int = MIN_REGION_SIZE) -> dict[str, int] | None:
    """Validate a capture region ``{x, y, w, h}`` (physical pixels).

    Returns a normalized dict, or ``None`` when the region is absent/invalid.
    Regions are never silently resized: a bad region is rejected.
    """
    if not isinstance(value, Mapping):
        return None
    try:
        x = int(value["x"])
        y = int(value["y"])
        w = int(value["w"])
        h = int(value["h"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (min_size <= w <= MAX_REGION_SIZE and min_size <= h <= MAX_REGION_SIZE):
        return None
    return {"x": x, "y": y, "w": w, "h": h}


def region_is_valid(region: Any, *, min_size: int = MIN_REGION_SIZE) -> bool:
    return coerce_region(region, min_size=min_size) is not None


def format_region(region: Mapping[str, int] | None) -> str:
    if not region:
        return "No region selected"
    return f"{region['w']} x {region['h']} at ({region['x']}, {region['y']})"


def regions_intersect(a: Mapping[str, int], b: Mapping[str, int]) -> bool:
    """True when two {x,y,w,h} rectangles overlap (touching edges do not)."""
    try:
        ax, ay, aw, ah = int(a["x"]), int(a["y"]), int(a["w"]), int(a["h"])
        bx, by, bw, bh = int(b["x"]), int(b["y"]), int(b["w"]), int(b["h"])
    except (KeyError, TypeError, ValueError):
        return False
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def region_within(region: Mapping[str, int], bounds: Mapping[str, int]) -> bool:
    """True when ``region`` lies fully inside ``bounds`` (both physical pixels)."""
    try:
        left, top = int(bounds["left"]), int(bounds["top"])
        right, bottom = left + int(bounds["width"]), top + int(bounds["height"])
        x, y = int(region["x"]), int(region["y"])
        w, h = int(region["w"]), int(region["h"])
    except (KeyError, TypeError, ValueError):
        return False
    return w > 0 and h > 0 and x >= left and y >= top and x + w <= right and y + h <= bottom
