"""overlay_art: place another RGBA image on top of this one (alpha "over").

Typical use: halftone a fog with the logo knocked out (so the dots can fade
all the way in to the art), then put the original full-colour logo back into
the hole so it prints solid and untouched.
"""
from __future__ import annotations

import numpy as np

from ..core import load_rgba
from ..registry import Param, register


@register(
    name="overlay_art",
    summary="Place another PNG on top (alpha over), centred or at x,y - e.g. put a colour logo back into a halftoned fog's knock-out.",
    params=[
        Param("art", "str", "Path to the RGBA image to place on top.", required=True),
        Param("x", "int", "Left position in px; -1 = centre horizontally.", default=-1),
        Param("y", "int", "Top position in px; -1 = centre vertically.", default=-1),
    ],
    preserves_alpha=False,
)
def overlay_art(arr: np.ndarray, art: str = "", x: int = -1, y: int = -1) -> np.ndarray:
    top = load_rgba(art)
    H, W = arr.shape[:2]
    h, w = top.shape[:2]
    x0 = (W - w) // 2 if x < 0 else x
    y0 = (H - h) // 2 if y < 0 else y
    # clip to canvas
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    cw, ch = min(w - sx0, W - dx0), min(h - sy0, H - dy0)
    out = arr.copy()
    if cw <= 0 or ch <= 0:
        return out
    src = top[sy0:sy0 + ch, sx0:sx0 + cw].astype(np.float32) / 255
    dst = out[dy0:dy0 + ch, dx0:dx0 + cw].astype(np.float32) / 255
    sa, da = src[..., 3:4], dst[..., 3:4]
    oa = sa + da * (1 - sa)
    rgb = (src[..., :3] * sa + dst[..., :3] * da * (1 - sa)) / np.maximum(oa, 1e-6)
    out[dy0:dy0 + ch, dx0:dx0 + cw] = np.round(np.concatenate([rgb, oa], -1) * 255).clip(0, 255).astype(np.uint8)
    return out
