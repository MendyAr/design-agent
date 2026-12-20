"""scale_main: resize the main picture in place, leaving text and other solid shapes.

The main picture is the largest connected shape plus every loose fragment that
is not "solid" (fewer than `solid_px` fully opaque pixels) -- e.g. stray fur
wisps around a photo cut-out. Solid shapes (letters, dots, lines) stay exactly
where they are. The picture is scaled around the bottom-centre (default, so it
keeps sitting on the text below it) or the centre of the largest shape's box.
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

from ..registry import Param, register


@register(
    name="scale_main",
    summary="Scale the main picture (largest shape + its loose wisps) by a factor in place; text and other solid shapes stay put.",
    preserves_alpha=False,
    params=[
        Param("factor", "float", "Scale factor, e.g. 0.9 = 10% smaller.", required=True),
        Param("anchor", "str", "Fixed point: 'bottom' (bottom-centre) or 'center'.", default="bottom"),
        Param("solid_px", "int", "A fragment with at least this many fully-opaque pixels counts as solid (text) and is not moved.", default=150),
    ],
)
def scale_main(arr: np.ndarray, factor: float = 0.9, anchor: str = "bottom", solid_px: int = 150) -> np.ndarray:
    if anchor not in ("bottom", "center"):
        raise ValueError("anchor must be 'bottom' or 'center'")
    if factor <= 0:
        raise ValueError("factor must be > 0")
    h, w = arr.shape[:2]
    a = arr[..., 3]
    n, lab, st, _ = cv2.connectedComponentsWithStats((a > 0).astype(np.uint8), connectivity=8)
    if n <= 1:
        return arr.copy()
    main_id = 1 + int(np.argmax(st[1:, 4]))
    solid_counts = np.bincount(lab[a == 255].ravel(), minlength=n)
    in_main = np.zeros(n, dtype=bool)
    in_main[main_id] = True
    for i in range(1, n):
        if i != main_id and solid_counts[i] < solid_px:
            in_main[i] = True
    main_mask = in_main[lab]

    layer = np.zeros_like(arr)
    layer[main_mask] = arr[main_mask]
    rest = arr.copy()
    rest[main_mask] = 0

    x, y, bw, bh, _ = st[main_id]
    cx = x + bw / 2.0
    cy = (y + bh) if anchor == "bottom" else (y + bh / 2.0)
    # scale the whole layer canvas about (cx, cy) with premultiplied alpha
    nw, nh = max(1, round(w * factor)), max(1, round(h * factor))
    small = Image.fromarray(layer, "RGBA").convert("RGBa").resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGBa", (w, h), (0, 0, 0, 0))
    ox, oy = round(cx - cx * factor), round(cy - cy * factor)
    canvas.paste(small, (ox, oy))
    scaled = np.array(canvas.convert("RGBA"))

    out = Image.fromarray(rest, "RGBA")
    out.alpha_composite(Image.fromarray(scaled, "RGBA"))
    return np.array(out)
