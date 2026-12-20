"""flatten_bg: composite the artwork onto a solid background colour.

Transparent areas become the background colour, partially transparent edges are
blended with it, and the result is fully opaque.
"""
from __future__ import annotations

import numpy as np

from ..core import parse_hex_color
from ..registry import Param, register


@register(
    name="flatten_bg",
    summary="Composite onto a solid background colour (default white); output is fully opaque.",
    preserves_alpha=False,
    params=[
        Param("color", "color", "Background colour, #RRGGBB.", default="#FFFFFF"),
    ],
)
def flatten_bg(arr: np.ndarray, color: str = "#FFFFFF") -> np.ndarray:
    bg = np.array(parse_hex_color(color), dtype=np.float32)
    a = arr[..., 3:4].astype(np.float32) / 255.0
    rgb = arr[..., :3].astype(np.float32) * a + bg * (1.0 - a)
    out = np.empty_like(arr)
    out[..., :3] = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
    out[..., 3] = 255
    return out
