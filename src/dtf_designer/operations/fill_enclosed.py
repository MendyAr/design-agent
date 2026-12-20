"""fill_enclosed: paint enclosed transparent areas solid white, keep the outside transparent.

Equivalent to "put every transparent pixel on white, then remove the white that
touches the image border": background connected to the outer edge stays
transparent, while background pockets closed in by artwork (letter counters,
gaps inside a badge, ...) become opaque white.

Only reasonably solid pixels count as walls: anything with alpha <= alpha_threshold
(including faint anti-aliasing haze) is passable background, so a wispy outline
can't trap a pocket. Pixels of the artwork itself are never lightened: wall
pixels touching a filled pocket keep their colour and just become opaque, and
background connected to the outside is left exactly as it was, so no white is
glued to the outer side of the outlines. Pure numpy.
"""
from __future__ import annotations

import numpy as np

from ..core import parse_hex_color
from ..registry import Param, register
from .background_to_alpha import _dilate, _flood_from_border


@register(
    name="fill_enclosed",
    summary="Fill background pockets closed in by solid artwork (not connected to the image border) "
    "with white; the outside background stays transparent and artwork edges are never whitened.",
    preserves_alpha=False,  # enclosed / adjacent pixels become fully opaque
    params=[
        Param("color", "color", "Fill colour for enclosed areas, #RRGGBB.", default="#FFFFFF"),
        Param(
            "alpha_threshold",
            "int",
            "Alpha at/below this is passable background; only pixels above it can enclose "
            "an area. Higher = only solid artwork walls (0-254).",
            default=160,
        ),
        Param(
            "edge_reach",
            "int",
            "Px of wall next to a filled area that are made fully opaque (colour kept) so "
            "no see-through seam is left.",
            default=1,
        ),
    ],
)
def fill_enclosed(
    arr: np.ndarray, color: str = "#FFFFFF", alpha_threshold: int = 160, edge_reach: int = 1
) -> np.ndarray:
    alpha = arr[..., 3]
    passable = alpha <= alpha_threshold
    holes = passable & ~_flood_from_border(passable)

    out = arr.copy()
    fill = np.array(parse_hex_color(color), dtype=np.float32)
    # Pocket pixels: whatever faint haze they hold is flattened onto the fill colour.
    a = alpha[holes].astype(np.float32)[:, None] / 255.0
    out[holes, :3] = np.clip(np.round(arr[holes, :3] * a + fill * (1.0 - a)), 0, 255).astype(np.uint8)
    out[holes, 3] = 255
    # Wall pixels hugging a pocket: keep colour, drop the see-through part.
    if edge_reach > 0 and holes.any():
        seam = _dilate(holes, int(edge_reach)) & ~holes & (alpha > 0)
        out[seam, 3] = 255
    return out
