"""replace_centre_art: swap the centre artwork of a [side | centre | side]
layout for another image, keeping the side blocks exactly as they are.

The new art is scaled (Lanczos, to fit inside the old centre art's bounding box)
and centred on it. Use after `mirror_dashed_bars` to put a clean wordmark between
the straightened dashes.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from ..core import load_rgba
from ..registry import Param, register


def _groups(alpha: np.ndarray, min_gap: int):
    col = alpha.max(0) > 8
    d = np.diff(np.r_[0, col.astype(np.int8), 0])
    st, en = np.where(d == 1)[0], np.where(d == -1)[0] - 1
    out = [[int(st[0]), int(en[0])]]
    for s, e in zip(st[1:], en[1:]):
        if s - out[-1][1] > min_gap:
            out.append([int(s), int(e)])
        else:
            out[-1][1] = int(e)
    return out


@register(
    name="replace_centre_art",
    summary="Replace the centre artwork (between two side blocks) with another image, scaled to fit the old bounding box; side blocks untouched.",
    preserves_alpha=False,
    params=[
        Param("art", "str", "Path to the replacement art (PNG with transparency, tight-cropped).", required=True),
        Param("min_gap", "int", "Min clear gap (px) separating the centre art from the side blocks.", default=80),
        Param("fit", "float", "Fraction of the old art's box the new art may fill (1.0 = full).", default=1.0),
    ],
)
def replace_centre_art(arr: np.ndarray, art: str = "", min_gap: int = 80, fit: float = 1.0) -> np.ndarray:
    if not art:
        raise ValueError("replace_centre_art needs --art <path to replacement image>")
    new = load_rgba(art)
    g = _groups(arr[..., 3], min_gap)
    if len(g) != 3:
        raise ValueError(f"expected 3 blocks (side | centre | side), found {len(g)}; adjust min_gap")
    c0, c1 = g[1]
    rows = np.where(arr[:, c0:c1 + 1, 3].max(1) > 8)[0]
    r0, r1 = int(rows[0]), int(rows[-1])
    bw, bh = (c1 - c0 + 1) * fit, (r1 - r0 + 1) * fit

    nh, nw = new.shape[:2]
    s = min(bw / nw, bh / nh)
    tw, th = max(1, round(nw * s)), max(1, round(nh * s))
    im = Image.fromarray(new, "RGBA").convert("RGBa").resize((tw, th), Image.LANCZOS).convert("RGBA")
    scaled = np.array(im)

    out = arr.copy()
    out[:, c0:c1 + 1] = 0
    cx, cy = (c0 + c1) / 2.0, (r0 + r1) / 2.0
    x0, y0 = round(cx - tw / 2.0), round(cy - th / 2.0)
    out[y0:y0 + th, x0:x0 + tw] = scaled
    return out
