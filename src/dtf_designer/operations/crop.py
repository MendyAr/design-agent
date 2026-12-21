"""crop: cut out a rectangle given in percent of the picture.

Used to keep only the design from a photo or a video frame (e.g. the print on
the back of a shirt) before an AI redraw. Percent works at any resolution, so
a box judged on a small preview applies to the full-size file.
"""
from __future__ import annotations

import numpy as np

from ..registry import Param, register


@register(
    name="crop",
    summary="Cut out a rectangle given in percent of the width/height (left, top, right, bottom edges).",
    preserves_alpha=False,  # dimensions change; alpha values inside the box are kept
    params=[
        Param("left", "float", "Left edge, % of the width from the left (0-100).", default=0.0),
        Param("top", "float", "Top edge, % of the height from the top (0-100).", default=0.0),
        Param("right", "float", "Right edge, % of the width from the left (0-100).", default=100.0),
        Param("bottom", "float", "Bottom edge, % of the height from the top (0-100).", default=100.0),
    ],
)
def crop(arr: np.ndarray, left: float = 0.0, top: float = 0.0,
         right: float = 100.0, bottom: float = 100.0) -> np.ndarray:
    h, w = arr.shape[:2]
    vals = [left, top, right, bottom]
    if any(v < 0 or v > 100 for v in vals):
        raise ValueError("crop: left/top/right/bottom must be between 0 and 100")
    if right <= left or bottom <= top:
        raise ValueError("crop: right must be more than left and bottom more than top")
    x0, x1 = int(round(w * left / 100)), int(round(w * right / 100))
    y0, y1 = int(round(h * top / 100)), int(round(h * bottom / 100))
    x1, y1 = max(x1, x0 + 1), max(y1, y0 + 1)
    return arr[y0:y1, x0:x1].copy()
