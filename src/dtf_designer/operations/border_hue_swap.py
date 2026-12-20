"""border_hue_swap: recolour only the outer edge of a design (e.g. a patch's stitched frame).

Runs hue_swap, but only on pixels within `width` px of the design's outside edge
(measured from the transparent surround), with a `feather` px soft blend inward.
Shading/texture of the edge is kept; everything inside and the alpha are untouched.
"""
from __future__ import annotations

import numpy as np

from ..core import with_rgb
from ..registry import Param, register
from .hue_swap import hue_swap


def _erode(m: np.ndarray) -> np.ndarray:
    p = np.pad(m, 1, constant_values=False)
    return (p[1:-1, 1:-1] & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
            & p[:-2, :-2] & p[:-2, 2:] & p[2:, :-2] & p[2:, 2:])


@register(
    name="border_hue_swap",
    summary="Recolour only the outer edge band (e.g. stitched patch frame) to a target colour, keeping its texture; inside and alpha untouched.",
    params=[
        Param("color", "color", "Target colour for the edge band.", default="#212A38"),
        Param("width", "int", "Edge band width in px, measured in from the design's outside edge.", default=13),
        Param("feather", "int", "Soft blend width (px) at the band's inner side.", default=2),
        Param("hue_low", "float", "Lower hue (deg) of the edge colour family.", default=185.0),
        Param("hue_high", "float", "Upper hue (deg) of the edge colour family.", default=275.0),
        Param("anchor", "float", "Brightness percentile that lands on the target (see hue_swap).", default=50.0),
        Param("solid", "bool", "true = paint the whole edge band in the colour whatever its hue (no light stitches/highlights).", default=False),
        Param("texture", "int", "With solid: keep the stitch/texture pattern as a dark variation up to this many levels above the colour (0 = flat). Highlights are clipped, so nothing turns light.", default=0),
    ],
)
def border_hue_swap(arr: np.ndarray, color: str = "#212A38", width: int = 13, feather: int = 2,
                    hue_low: float = 185.0, hue_high: float = 275.0, anchor: float = 50.0,
                    solid: bool = False, texture: int = 0) -> np.ndarray:
    inside = arr[..., 3] > 0
    dist = np.zeros(inside.shape, dtype=np.int32)
    m = inside.copy()
    for _ in range(width + feather + 1):
        dist += m
        m = _erode(m)
        if not m.any():
            break
    w = np.clip((width + feather - dist) / max(feather, 1), 0, 1) * inside
    if solid:
        c = np.array([int(color.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4)], dtype=float)
        paint = np.broadcast_to(c, arr[..., :3].shape).astype(float)
        if texture > 0:
            lum = arr[..., :3].astype(float) @ np.array([0.299, 0.587, 0.114])
            sel = lum[(w > 0.5) & (arr[..., 3] > 200)]
            lo, hi = (np.percentile(sel, 5), np.percentile(sel, 95)) if sel.size else (0.0, 1.0)
            t = np.clip((lum - lo) / max(hi - lo, 1e-3), 0, 1)
            paint = np.clip(paint + (t * texture)[..., None], 0, 255)
        out = arr[..., :3] * (1 - w[..., None]) + paint * w[..., None]
        return with_rgb(arr, np.round(out))
    # measure the colour on the band only, so the target lands on the frame's own shade
    band = arr.copy()
    band[..., 3] = np.where(w > 0, arr[..., 3], 0)
    swapped = hue_swap(band, color=color, hue_low=hue_low, hue_high=hue_high, anchor=anchor)
    out = arr[..., :3] * (1 - w[..., None]) + swapped[..., :3].astype(float) * w[..., None]
    return with_rgb(arr, np.round(out))
