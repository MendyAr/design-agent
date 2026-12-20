"""strip_white / white_to_alpha: white-handling ops from the old `pdf2png.py`.

strip_white
    Illustrator exports sometimes carry a white vector watermark that is
    invisible on a white page but shows up as opaque blobs once the background
    is transparent. DTF palettes never contain pure white, so any drawn pixel
    with min(R,G,B) > cutoff is dropped to fully transparent.

white_to_alpha
    Turn a white *background* into alpha with a soft edge ramp (used for raster
    PDFs, whose embedded image has no transparency). max(R,G,B) > high becomes
    fully transparent; between low and high the alpha ramps linearly.
"""
from __future__ import annotations

import numpy as np

from ..registry import Param, register

WHITE_CUTOFF = 225


@register(
    name="strip_white",
    summary="Remove near-white drawn pixels (e.g. invisible white watermarks) to full transparency.",
    preserves_alpha=False,
    params=[
        Param("cutoff", "int", "Pixels with min(R,G,B) above this are removed (0-255).", default=WHITE_CUTOFF),
    ],
)
def strip_white(arr: np.ndarray, cutoff: int = WHITE_CUTOFF) -> np.ndarray:
    mask = (arr[..., 3] > 0) & (arr[..., :3].min(axis=2) > cutoff)
    out = arr.copy()
    out[mask] = 0
    return out


@register(
    name="white_to_alpha",
    summary="Knock a white background out to alpha with a soft anti-aliased edge ramp.",
    preserves_alpha=False,
    params=[
        Param("low", "int", "max(R,G,B) at/below this stays fully opaque.", default=WHITE_CUTOFF),
        Param("high", "int", "max(R,G,B) above this becomes fully transparent.", default=245),
    ],
)
def white_to_alpha(arr: np.ndarray, low: int = WHITE_CUTOFF, high: int = 245) -> np.ndarray:
    if not 0 <= low < high <= 255:
        raise ValueError("need 0 <= low < high <= 255")
    m = arr[..., :3].max(axis=2).astype(np.float32)
    drawn = arr[..., 3] > 0
    out = arr.copy()
    alpha = out[..., 3]
    alpha[drawn & (m > high)] = 0
    ramp = drawn & (m > low) & (m <= high)
    alpha[ramp] = ((high - m[ramp]) / (high - low) * 255).astype(np.uint8)
    return out
