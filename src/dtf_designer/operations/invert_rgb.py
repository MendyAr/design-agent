"""invert_rgb: invert the colour channels, keep alpha.

Pure white (255,255,255) -> pure black (0,0,0). Every other channel value maps
to 255 - value, so a non-pure-white pixel lands at its mirror value and never
collapses to pure black. Alpha is untouched.

This is the original DTF Designer operation: turning a black-on-transparent
mark into a white-on-transparent mark (and vice versa) for light vs dark films.
"""
from __future__ import annotations

import numpy as np

from ..core import with_rgb
from ..registry import register


@register(
    name="invert_rgb",
    summary="Invert RGB channels (255 - value) while preserving alpha; white<->black.",
)
def invert_rgb(arr: np.ndarray) -> np.ndarray:
    return with_rgb(arr, 255 - arr[..., :3])
