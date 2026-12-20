"""autocrop: trim fully transparent margins around the artwork.

DTF layout wants the design tight to its bounding box. This crops away rows and
columns whose alpha is entirely (<= threshold) transparent, optionally leaving a
uniform padding border.
"""
from __future__ import annotations

import numpy as np

from ..core import pad
from ..registry import Param, register


@register(
    name="autocrop",
    summary="Crop away transparent margins to the artwork's alpha bounding box.",
    preserves_alpha=False,  # dimensions change; alpha values within the crop are kept
    params=[
        Param("alpha_threshold", "int", "Alpha at/below this counts as empty (0-255).", default=0),
        Param("padding", "int", "Transparent border to re-add on every side, in px.", default=15),
    ],
)
def autocrop(arr: np.ndarray, alpha_threshold: int = 0, padding: int = 15) -> np.ndarray:
    alpha = arr[..., 3]
    nonempty = alpha > alpha_threshold
    if not nonempty.any():
        return arr  # nothing to crop; fully transparent image
    rows = np.any(nonempty, axis=1)
    cols = np.any(nonempty, axis=0)
    r0, r1 = np.where(rows)[0][[0, -1]]
    c0, c1 = np.where(cols)[0][[0, -1]]
    return pad(arr[r0 : r1 + 1, c0 : c1 + 1], padding)
