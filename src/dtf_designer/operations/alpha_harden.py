"""alpha_harden: snap semi-transparent pixels to fully opaque or fully clear.

DTF film and adhesive behave badly with soft partial alpha at edges. This snaps
every pixel's alpha to 0 or 255 based on a cutoff, giving clean printable edges.
Colour channels are left untouched.
"""
from __future__ import annotations

import numpy as np

from ..registry import Param, register


@register(
    name="alpha_harden",
    summary="Snap partial alpha to 0 or 255 at a cutoff for clean printable edges.",
    preserves_alpha=False,  # this op's whole job is to rewrite alpha
    params=[
        Param("cutoff", "int", "Alpha >= cutoff becomes 255, else 0 (0-255).", default=128),
    ],
)
def alpha_harden(arr: np.ndarray, cutoff: int = 128) -> np.ndarray:
    out = arr.copy()
    out[..., 3] = np.where(arr[..., 3] >= cutoff, 255, 0).astype(np.uint8)
    return out
