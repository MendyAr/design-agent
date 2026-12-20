"""surrounded: paint solid interior pixels white, drop nothing else.

Folded in from the old `alpha_split.py` script. A pixel is painted opaque
`color` only if EVERY pixel within `radius` (Chebyshev distance, centre
excluded) is non-background (alpha > 0). That is a binary erosion of the
artwork mask: it keeps solid interiors and skips thin edges, which is what you
want for an underbase that shouldn't peek out from under the colour layer.
All other pixels are left exactly as they were.

radius=1 -> 3x3 belt (8 neighbours), radius=2 -> 5x5 belt (24 neighbours).
"""
from __future__ import annotations

import numpy as np

from ..core import parse_hex_color
from ..registry import Param, register


def fully_surrounded(non_bg: np.ndarray, radius: int) -> np.ndarray:
    """True where every neighbour within `radius` is non-background.

    Image borders are padded with background, so edge pixels are never
    fully surrounded.
    """
    p = np.pad(non_bg, radius, constant_values=False)
    h, w = non_bg.shape
    result = np.ones_like(non_bg, dtype=bool)
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            if dy == 0 and dx == 0:
                continue
            result &= p[radius + dy : radius + dy + h, radius + dx : radius + dx + w]
    return result


@register(
    name="surrounded",
    summary="Paint pixels whose whole neighbourhood is non-transparent (eroded interior) solid white; others untouched.",
    preserves_alpha=False,  # painted pixels become fully opaque
    params=[
        Param("radius", "int", "Neighbourhood radius (1 = 3x3, 2 = 5x5).", default=2),
        Param("color", "color", "Paint colour for interior pixels, #RRGGBB.", default="#FFFFFF"),
    ],
)
def surrounded(arr: np.ndarray, radius: int = 2, color: str = "#FFFFFF") -> np.ndarray:
    mask = fully_surrounded(arr[..., 3] > 0, radius)
    out = arr.copy()
    out[mask, :3] = parse_hex_color(color)
    out[mask, 3] = 255
    return out
