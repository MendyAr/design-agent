"""grayscale: collapse colour to perceptual luminance, keep alpha."""
from __future__ import annotations

import numpy as np

from ..core import luminance, with_rgb
from ..registry import register


@register(
    name="grayscale",
    summary="Convert to perceptual (Rec.601) grayscale while preserving alpha.",
)
def grayscale(arr: np.ndarray) -> np.ndarray:
    lum = luminance(arr[..., :3])
    gray = np.repeat(lum[..., None], 3, axis=2)
    return with_rgb(arr, gray)
