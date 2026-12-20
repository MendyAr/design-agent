"""fit_aspect: size the canvas to an exact aspect ratio (e.g. 55:4)."""
from __future__ import annotations

import numpy as np

from ..registry import Param, register


@register(
    name="fit_aspect",
    summary="Crop to the artwork, then centre it on a transparent canvas of an exact W:H aspect ratio (smallest canvas that fits).",
    preserves_alpha=False,  # dimensions change
    params=[
        Param("ratio_w", "int", "Aspect ratio width part (e.g. 55).", default=55),
        Param("ratio_h", "int", "Aspect ratio height part (e.g. 4).", default=4),
        Param("padding", "int", "Minimum transparent margin on every side, px.", default=0),
        Param("alpha_threshold", "int", "Alpha at/below this counts as empty when cropping.", default=0),
    ],
)
def fit_aspect(arr: np.ndarray, ratio_w: int = 55, ratio_h: int = 4,
               padding: int = 0, alpha_threshold: int = 0) -> np.ndarray:
    ne = arr[..., 3] > alpha_threshold
    if ne.any():
        r = np.where(ne.any(1))[0]; c = np.where(ne.any(0))[0]
        arr = arr[r[0]:r[-1] + 1, c[0]:c[-1] + 1]
    h, w = arr.shape[:2]
    need_w, need_h = w + 2 * padding, h + 2 * padding
    k = 1
    while ratio_w * k < need_w or ratio_h * k < need_h:
        k += 1
    cw, ch = ratio_w * k, ratio_h * k
    out = np.zeros((ch, cw, 4), dtype=np.uint8)
    y0, x0 = (ch - h) // 2, (cw - w) // 2
    out[y0:y0 + h, x0:x0 + w] = arr
    return out
