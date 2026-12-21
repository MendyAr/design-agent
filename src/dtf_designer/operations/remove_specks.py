"""remove_specks: drop small loose pieces (splash dots, drips, crumbs) around
the main artwork.

Pieces are measured on the solid art: pixels with alpha >= 128. With
`green_fringe` on, greenish/teal edge pixels left over from a green
background (after green_to_alpha) are not counted as art either, so dots
that only touch the design through that fringe come loose and are removed.
Every piece smaller than `min_pct` % of the biggest piece is dropped, the
kept pieces get back `grow` px of their soft edge, and with `green_fringe`
the kept fringe pixels take the colour of the nearest solid art pixel.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..registry import Param, register


def _green_fringe(arr: np.ndarray) -> np.ndarray:
    r, g, b = (arr[..., i].astype(np.int16) for i in range(3))
    return ((g - r) > 35) & ((b - g) < 110) & (r < 170)


@register(
    name="remove_specks",
    summary="Remove small loose pieces (dots, drips, crumbs) smaller than a % of the biggest piece; "
            "optionally also cut and recolour a green/teal fringe left by a green background.",
    preserves_alpha=False,  # removed pieces become transparent
    params=[
        Param("min_pct", "float", "Drop pieces smaller than this % of the biggest piece.", default=2.0),
        Param("grow", "int", "Px of soft edge kept around the kept pieces.", default=8),
        Param("green_fringe", "bool", "Treat greenish/teal edge pixels as fringe: they don't hold pieces "
              "together and are recoloured from the nearest art.", default=False),
    ],
)
def remove_specks(arr: np.ndarray, min_pct: float = 2.0, grow: int = 8,
                  green_fringe: bool = False) -> np.ndarray:
    alpha = arr[..., 3]
    visible = alpha > 32
    fringe = visible & _green_fringe(arr) if green_fringe else np.zeros_like(visible)
    core = ((alpha >= 128) & ~fringe).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(core, connectivity=8)
    if n <= 2:
        out = arr.copy()
    else:
        areas = stats[1:, cv2.CC_STAT_AREA]
        keep_ids = np.where(areas >= areas.max() * min_pct / 100.0)[0] + 1
        keep = np.isin(labels, keep_ids).astype(np.uint8)
        if grow > 0:
            k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1))
            zone = cv2.dilate(keep, k) > 0
        else:
            zone = keep > 0
        out = arr.copy()
        out[..., 3] = np.where(zone, alpha, 0)
        core = keep
    if green_fringe:
        recolour = fringe & (out[..., 3] > 0)
        if recolour.any() and core.any():
            # colour of the nearest solid art pixel
            _, idx = cv2.distanceTransformWithLabels((1 - core).astype(np.uint8), cv2.DIST_L2, 5,
                                                     labelType=cv2.DIST_LABEL_PIXEL)
            ys, xs = np.nonzero(core)
            lut = np.zeros((idx.max() + 1, 3), np.uint8)
            lut[idx[ys, xs]] = arr[ys, xs, :3]
            out[recolour, :3] = lut[idx[recolour]]
    return out
