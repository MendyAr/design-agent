"""alpha_mask: select pixels by opacity and paint them one solid colour.

Folded in from the old `alpha_split.py` script (its opaque / reluctant / partial
outputs). Selected pixels become opaque `color` (white by default, i.e. a DTF
white-ink underbase); everything else becomes fully transparent.

Modes
  opaque   alpha == 255                (only fully opaque pixels)
  any      alpha > 0                   (every pixel with any opacity; was "reluctant")
  partial  alpha >= cutoff             (the reasonably opaque part)
"""
from __future__ import annotations

import numpy as np

from ..core import paint_mask, parse_hex_color
from ..registry import Param, register

MODES = ("opaque", "any", "partial")


def select(alpha: np.ndarray, mode: str, cutoff: int = 128) -> np.ndarray:
    """Boolean mask of the pixels a given mode selects."""
    if mode == "opaque":
        return alpha == 255
    if mode == "any":
        return alpha > 0
    if mode == "partial":
        return alpha >= cutoff
    raise ValueError(f"Unknown mode {mode!r}. Choose one of: {', '.join(MODES)}")


@register(
    name="alpha_mask",
    summary="Paint pixels selected by opacity (opaque | any | partial) one solid colour; rest transparent.",
    preserves_alpha=False,
    params=[
        Param("mode", "str", "opaque (a==255) | any (a>0) | partial (a>=cutoff).", default="partial"),
        Param("cutoff", "int", "Alpha threshold for mode=partial (1-254).", default=128),
        Param("color", "color", "Paint colour for selected pixels, #RRGGBB.", default="#FFFFFF"),
    ],
)
def alpha_mask(
    arr: np.ndarray, mode: str = "partial", cutoff: int = 128, color: str = "#FFFFFF"
) -> np.ndarray:
    mask = select(arr[..., 3], mode, cutoff)
    return paint_mask(arr.shape[:2], mask, parse_hex_color(color))
