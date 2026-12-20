"""shrink_middle_band: reach a target aspect ratio by shrinking the art in a patch's middle band.

Made for flag-style patches (text band / coloured blocks / text band): the top and
bottom bands stay exactly as they are, the middle band gets shorter, the art inside
it is scaled down proportionally and centred, and the freed space on its left and
right is filled with the band's own background (tiled from plain rows you name),
so stitched borders and fabric texture carry on.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from ..registry import Param, register


@register(
    name="shrink_middle_band",
    summary="Make a patch an exact W:H ratio by shortening its middle band: the band's art is scaled down and centred, the sides filled with the band background (tiled from plain rows). Top/bottom bands untouched.",
    preserves_alpha=False,  # dimensions change
    params=[
        Param("ratio_w", "int", "Target aspect ratio width part (e.g. 6).", default=2),
        Param("ratio_h", "int", "Target aspect ratio height part (e.g. 3).", default=1),
        Param("band_y0", "int", "First row of the middle-band art.", default=None, required=True),
        Param("band_y1", "int", "Last row of the middle-band art (inclusive).", default=None, required=True),
        Param("art_x0", "int", "First column of the middle-band art.", default=None, required=True),
        Param("art_x1", "int", "Last column of the middle-band art (inclusive).", default=None, required=True),
        Param("fill_y0", "int", "First of the plain background rows to tile as filler.", default=None, required=True),
        Param("fill_y1", "int", "Last of the plain background rows (inclusive).", default=None, required=True),
        Param("alpha_threshold", "int", "Alpha at/below this counts as empty when measuring the design.", default=10),
        Param("side_gap", "int", "If >= 0: stretch the art sideways so it ends this many px from the design's left/right edge (height still shrinks). -1 = keep proportions.", default=-1),
    ],
)
def shrink_middle_band(arr: np.ndarray, ratio_w: int = 2, ratio_h: int = 1,
                       band_y0: int = 0, band_y1: int = 0, art_x0: int = 0, art_x1: int = 0,
                       fill_y0: int = 0, fill_y1: int = 0, alpha_threshold: int = 10,
                       side_gap: int = -1) -> np.ndarray:
    h, w = arr.shape[:2]
    ne = arr[..., 3] > alpha_threshold
    rows = np.where(ne.any(1))[0]; cols = np.where(ne.any(0))[0]
    design_h = rows[-1] - rows[0] + 1
    design_w = cols[-1] - cols[0] + 1
    target_h = int(round(design_w * ratio_h / ratio_w))
    remove = design_h - target_h
    band_h = band_y1 - band_y0 + 1
    new_band = band_h - remove
    if remove <= 0:
        raise ValueError(f"design is already {design_w}x{design_h}; shrinking cannot reach {ratio_w}:{ratio_h}")
    if new_band < 2:
        raise ValueError("middle band would vanish; the ratio needs more than the band can give")

    # filler: tile the plain rows down to new_band rows, full width
    slab = arr[fill_y0:fill_y1 + 1]
    reps = -(-new_band // slab.shape[0])
    filler = np.concatenate([slab] * reps, axis=0)[:new_band].copy()

    # scale the band art proportionally and centre it in its old column span
    art = arr[band_y0:band_y1 + 1, art_x0:art_x1 + 1]
    s = new_band / band_h
    if side_gap >= 0:
        x = int(cols[0]) + side_gap
        new_w = int(design_w) - 2 * side_gap
    else:
        new_w = max(1, int(round(art.shape[1] * s)))
        x = art_x0 + (art_x1 - art_x0 + 1 - new_w) // 2
    small = np.asarray(Image.fromarray(art, "RGBA").resize((new_w, new_band), Image.LANCZOS))
    filler[:, x:x + new_w] = small

    return np.concatenate([arr[:band_y0], filler, arr[band_y1 + 1:]], axis=0)
