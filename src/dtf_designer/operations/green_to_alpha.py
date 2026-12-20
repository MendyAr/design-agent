"""green_to_alpha: hue-based green knockout (varying / shaded / textured green).

color_to_alpha matches distance to ONE colour, so a gradient or shaded green
needs a huge tolerance that also eats greys and blues. This operation instead
keys on "greenness" = G - max(R, B): grey, blue, yellow, red, white and black
all score <= ~0, only genuinely green pixels score high. Matching pixels get
alpha 0 (hard edge, everything else stays fully opaque); a despill pass then
removes the leftover green tint from the artwork pixels that touch the removed
area, without changing alpha.
"""
from __future__ import annotations

import numpy as np

from ..registry import Param, register


def _dilate(mask: np.ndarray, n: int) -> np.ndarray:
    out = mask.copy()
    for _ in range(max(0, n)):
        m = out.copy()
        m[1:, :] |= out[:-1, :]
        m[:-1, :] |= out[1:, :]
        m[:, 1:] |= out[:, :-1]
        m[:, :-1] |= out[:, 1:]
        out = m
    return out


@register(
    name="green_to_alpha",
    summary="Make every green pixel (any shade) transparent by hue; other colours stay opaque, edge green tint is despilled.",
    preserves_alpha=False,
    params=[
        Param("threshold", "int", "Greenness (G - max(R,B)) at/above which a pixel is removed (1-255). Lower = removes paler greens.", default=30),
        Param("despill_reach", "int", "Px next to removed green where leftover green tint is neutralised (0 = off).", default=6),
        Param("despill_threshold", "int", "Greenness above which a despill-zone pixel is tint-corrected (0-255).", default=4),
    ],
)
def green_to_alpha(
    arr: np.ndarray,
    threshold: int = 30,
    despill_reach: int = 6,
    despill_threshold: int = 4,
) -> np.ndarray:
    out = arr.copy()
    rgb = arr[..., :3].astype(np.int16)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    other = np.maximum(r, b)
    greenness = g - other
    remove = (greenness >= threshold) & (arr[..., 3] > 0)
    out[remove, 3] = 0

    if despill_reach > 0:
        zone = _dilate(remove, despill_reach) & ~remove & (greenness > despill_threshold)
        # clamp G down to the larger of R/B -> neutral instead of green tint
        new_g = np.where(zone, other, g)
        out[..., 1] = np.clip(new_g, 0, 255).astype(np.uint8)
    return out
