"""erase_shape: remove one separate shape (e.g. a divider line) by pointing at it.

Finds the connected shape (alpha > 0, 8-connected) that contains pixel (x, y)
and makes it fully transparent. Everything else is untouched.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..registry import Param, register


@register(
    name="erase_shape",
    summary="Erase the single separate shape that contains pixel (x, y), e.g. a divider line; everything else untouched.",
    preserves_alpha=False,
    params=[
        Param("x", "int", "Column of a pixel inside the shape.", required=True),
        Param("y", "int", "Row of a pixel inside the shape.", required=True),
    ],
)
def erase_shape(arr: np.ndarray, x: int = 0, y: int = 0) -> np.ndarray:
    h, w = arr.shape[:2]
    if not (0 <= x < w and 0 <= y < h) or arr[y, x, 3] == 0:
        raise ValueError(f"pixel ({x}, {y}) is not inside a shape")
    _, lab = cv2.connectedComponents((arr[..., 3] > 0).astype(np.uint8), connectivity=8)
    out = arr.copy()
    out[lab == lab[y, x]] = 0
    return out
