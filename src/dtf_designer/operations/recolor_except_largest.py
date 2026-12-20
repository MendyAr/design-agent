"""recolor_except_largest: paint every shape except the biggest one a solid colour.

For designs with a photo/illustration plus separate text: e.g. make the text
white for a dark shirt while the main picture (the largest connected shape)
stays exactly as it is. Alpha is kept.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..core import parse_hex_color, with_rgb
from ..registry import Param, register


@register(
    name="recolor_except_largest",
    summary="Recolour every separate shape (e.g. text) to one solid colour, leaving the largest shape (the main picture) untouched; alpha kept.",
    params=[
        Param("color", "color", "Target colour as #RRGGBB.", default="#FFFFFF", required=True),
    ],
)
def recolor_except_largest(arr: np.ndarray, color: str = "#FFFFFF") -> np.ndarray:
    n, lab = cv2.connectedComponents((arr[..., 3] > 0).astype(np.uint8), connectivity=8)
    rgb = arr[..., :3].copy()
    if n <= 1:
        return with_rgb(arr, rgb)
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    others = (lab != sizes.argmax()) & (lab != 0)
    rgb[others] = parse_hex_color(color)
    return with_rgb(arr, rgb)
