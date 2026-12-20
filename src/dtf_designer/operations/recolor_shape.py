"""recolor_shape: paint one shape a solid colour by pointing at it.

Finds the connected shape (alpha > 0, 8-connected) that contains pixel (x, y)
and fills its RGB with one colour; alpha is kept. An optional box
(x0, y0, x1, y1) limits the search to that rectangle, so a shape that touches
another one (e.g. letters touching a picture) can be cut off at the box edge.
Typical use: clean grey/white JPEG fringes off solid letters.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..core import with_rgb
from ..registry import Param, register


def _hex(c: str):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


@register(
    name="recolor_shape",
    summary="Paint the single shape containing pixel (x, y) one solid colour (optionally only inside a box, to cut it off from touching art); alpha kept.",
    params=[
        Param("x", "int", "Column of a pixel inside the shape.", required=True),
        Param("y", "int", "Row of a pixel inside the shape.", required=True),
        Param("color", "color", "Fill colour, #RRGGBB.", default="#000000"),
        Param("x0", "int", "Box left (px); -1 = whole image.", default=-1),
        Param("y0", "int", "Box top (px); -1 = whole image.", default=-1),
        Param("x1", "int", "Box right, exclusive (px); -1 = image edge.", default=-1),
        Param("y1", "int", "Box bottom, exclusive (px); -1 = image edge.", default=-1),
    ],
)
def recolor_shape(arr: np.ndarray, x: int = 0, y: int = 0, color: str = "#000000",
                  x0: int = -1, y0: int = -1, x1: int = -1, y1: int = -1) -> np.ndarray:
    h, w = arr.shape[:2]
    bx0, by0 = max(0, x0), max(0, y0)
    bx1 = w if x1 < 0 else min(w, x1)
    by1 = h if y1 < 0 else min(h, y1)
    if not (bx0 <= x < bx1 and by0 <= y < by1) or arr[y, x, 3] == 0:
        raise ValueError(f"pixel ({x}, {y}) is not inside a shape (or outside the box)")
    sub = (arr[by0:by1, bx0:bx1, 3] > 0).astype(np.uint8)
    _, lab = cv2.connectedComponents(sub, connectivity=8)
    mask = np.zeros((h, w), bool)
    mask[by0:by1, bx0:bx1] = lab == lab[y - by0, x - bx0]
    rgb = arr[..., :3].copy()
    rgb[mask] = _hex(color)
    return with_rgb(arr, rgb)
