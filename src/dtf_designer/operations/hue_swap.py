"""hue_swap: change one colour family (e.g. olive/green) to another colour,
keeping the light/dark variation inside it.

Pixels whose hue falls in [hue_low, hue_high] (with a soft ramp of `soft`
degrees on each side, and only if saturated enough) are moved to the target
colour's hue. Their saturation and brightness are scaled by
target / median-of-the-selected-pixels, so a light olive becomes a light
burgundy and a dark olive a dark burgundy - the internal ratios stay.
Every other colour (brown, black, white, tan...) and the alpha are untouched.
"""
from __future__ import annotations

import numpy as np

from ..core import with_rgb
from ..registry import Param, register


def _rgb_to_hsv(rgb: np.ndarray):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = rgb.max(-1)
    mn = rgb.min(-1)
    d = mx - mn
    h = np.zeros_like(mx)
    nz = d > 1e-6
    rm = nz & (mx == r)
    gm = nz & (mx == g) & ~rm
    bm = nz & ~rm & ~gm
    h[rm] = ((g - b)[rm] / d[rm]) % 6
    h[gm] = (b - r)[gm] / d[gm] + 2
    h[bm] = (r - g)[bm] / d[bm] + 4
    h = h * 60.0
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    return h, s, mx


def _hsv_to_rgb(h, s, v):
    h6 = (h % 360.0) / 60.0
    i = np.floor(h6).astype(int) % 6
    f = h6 - np.floor(h6)
    p = v * (1 - s)
    q = v * (1 - s * f)
    t = v * (1 - s * (1 - f))
    choices_r = [v, q, p, p, t, v]
    choices_g = [t, v, v, q, p, p]
    choices_b = [p, p, t, v, v, q]
    r = np.choose(i, choices_r)
    g = np.choose(i, choices_g)
    b = np.choose(i, choices_b)
    return np.stack([r, g, b], -1)


def _hex(c: str):
    c = c.lstrip("#")
    return np.array([int(c[k:k + 2], 16) for k in (0, 2, 4)], dtype=np.float64) / 255.0


@register(
    name="hue_swap",
    summary="Change one colour family (default olive/green) to a target colour, keeping its light/dark ratios; other colours and alpha untouched.",
    params=[
        Param("color", "color", "Target colour (the median of the selected pixels lands on it).", default="#7B1E2E"),
        Param("hue_low", "float", "Lower hue (deg) of the family to replace. Olive/green ~ 48.", default=48.0),
        Param("hue_high", "float", "Upper hue (deg) of the family to replace. Green/teal ~ 175.", default=175.0),
        Param("soft", "float", "Soft ramp width in degrees at each hue edge.", default=8.0),
        Param("sat_min", "float", "Minimum saturation (0-1) for a pixel to count as coloured (greys stay).", default=0.12),
        Param("anchor", "float", "Which shade of the old colour lands exactly on the target, as a brightness percentile (50 = middle shade; 80-90 = the light shades become the target and everything else goes deeper - use when the result looks too bright/pink).", default=50.0),
    ],
)
def hue_swap(arr: np.ndarray, color: str = "#7B1E2E", hue_low: float = 48.0,
             hue_high: float = 175.0, soft: float = 8.0, sat_min: float = 0.12,
             anchor: float = 50.0) -> np.ndarray:
    rgb = arr[..., :3].astype(np.float64) / 255.0
    h, s, v = _rgb_to_hsv(rgb)
    soft = max(soft, 1e-3)
    w_h = np.clip((h - (hue_low - soft)) / soft, 0, 1) * np.clip(((hue_high + soft) - h) / soft, 0, 1)
    w_s = np.clip((s - sat_min) / 0.08, 0, 1)
    w = w_h * w_s * (arr[..., 3] > 0)
    core = w > 0.5
    if not core.any():
        return arr.copy()
    a = float(np.clip(anchor, 0, 100))
    sel_v = v[core]
    ref_v = float(np.percentile(sel_v, a))
    near = core & (np.abs(v - ref_v) <= 0.08)
    ref_s = float(np.median(s[near])) if near.any() else float(np.median(s[core]))
    th, ts, tv = (x.item() for x in _rgb_to_hsv(_hex(color)[None, :]))
    ns = np.clip(s * (ts / max(ref_s, 1e-3)), 0, 1)
    nv = np.clip(v * (tv / max(ref_v, 1e-3)), 0, 1)
    new = _hsv_to_rgb(np.full_like(h, th), ns, nv)
    out = rgb * (1 - w[..., None]) + new * w[..., None]
    return with_rgb(arr, np.round(out * 255.0))
