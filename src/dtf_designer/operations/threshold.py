"""threshold: binarize colour to pure black or pure white by luminance, keep alpha.

Useful for cleaning up antialiased scans into crisp 1-bit-style art before
sending to film.
"""
from __future__ import annotations

import numpy as np

from ..core import luminance, with_rgb
from ..registry import Param, register


@register(
    name="threshold",
    summary="Binarize colour to pure black/white by a luminance cutoff; alpha kept.",
    params=[
        Param("level", "int", "Luminance cutoff 0-255; >= level becomes white.", default=128),
        Param("invert", "bool", "Swap which side becomes white.", default=False),
    ],
)
def threshold(arr: np.ndarray, level: int = 128, invert: bool = False) -> np.ndarray:
    lum = luminance(arr[..., :3])
    mask = lum >= level
    if invert:
        mask = ~mask
    value = np.where(mask, 255, 0).astype(np.uint8)  # (H, W)
    rgb = np.repeat(value[..., None], 3, axis=2)      # (H, W, 3)
    return with_rgb(arr, rgb)
