"""tint: recolour dark artwork while keeping its shading and texture; alpha kept.

Unlike `recolor` (one flat fill), this maps each pixel by its luminance:
black becomes the target colour, white stays white, and greys land in
between. Distressed textures, light specks and anti-aliased tones inside the
art therefore survive the colour change.
"""
from __future__ import annotations

import numpy as np

from ..core import parse_hex_color, with_rgb
from ..registry import Param, register


@register(
    name="tint",
    summary="Recolour dark art keeping its shading/texture: black -> colour, white stays white, greys in between; alpha kept.",
    params=[
        Param("color", "color", "Colour that black is mapped to, as #RRGGBB.", default="#000000", required=True),
    ],
)
def tint(arr: np.ndarray, color: str = "#000000") -> np.ndarray:
    target = np.array(parse_hex_color(color), dtype=np.float32)
    rgb = arr[..., :3].astype(np.float32)
    lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) / 255.0
    out = target + (255.0 - target) * lum[..., None]
    return with_rgb(arr, np.clip(np.rint(out), 0, 255).astype(np.uint8))
