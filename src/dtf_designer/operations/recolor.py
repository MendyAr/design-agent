"""recolor: paint every pixel a single solid colour, keep alpha.

For DTF single-colour prints: take a black mark on transparency and turn the
mark any colour you like, with the shape defined entirely by the alpha channel.
"""
from __future__ import annotations

import numpy as np

from ..core import parse_hex_color, with_rgb
from ..registry import Param, register


@register(
    name="recolor",
    summary="Fill all pixels with one solid RGB colour; alpha (the shape) is kept.",
    params=[
        Param("color", "color", "Target colour as #RRGGBB.", default="#FFFFFF", required=True),
    ],
)
def recolor(arr: np.ndarray, color: str = "#FFFFFF") -> np.ndarray:
    r, g, b = parse_hex_color(color)
    rgb = np.empty_like(arr[..., :3])
    rgb[..., 0], rgb[..., 1], rgb[..., 2] = r, g, b
    return with_rgb(arr, rgb)
