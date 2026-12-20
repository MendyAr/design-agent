"""color_to_alpha: make pixels near a target colour transparent.

The classic DTF background knockout: drop a solid white (or any) background to
full transparency so only the artwork prints. This one intentionally *does*
write alpha, so it is registered as preserves_alpha=False.
"""
from __future__ import annotations

import numpy as np

from ..core import parse_hex_color
from ..registry import Param, register


@register(
    name="color_to_alpha",
    summary="Make pixels within tolerance of a target colour fully transparent.",
    preserves_alpha=False,
    params=[
        Param("color", "color", "Colour to knock out, #RRGGBB.", default="#FFFFFF"),
        Param("tolerance", "int", "Max per-channel distance to still match (0-255).", default=10),
        Param(
            "feather",
            "int",
            "Extra distance beyond tolerance over which alpha ramps 0->255 and "
            "edge pixels are decontaminated of the knocked-out colour, so "
            "anti-aliased / JPEG-blurred edges don't leave a thin outline in "
            "the target colour. 0 restores the old hard-edge cutoff.",
            default=24,
        ),
        Param(
            "defringe",
            "bool",
            "Also sweep up leftover halo pixels (JPEG ringing) that sit right "
            "against the knocked-out area but fall outside tolerance+feather, "
            "so a thin dark outline doesn't survive around the artwork. Only "
            "pixels touching the removed region are eligible, so real dark "
            "artwork elsewhere is left alone.",
            default=True,
        ),
    ],
)
def color_to_alpha(
    arr: np.ndarray,
    color: str = "#FFFFFF",
    tolerance: int = 10,
    feather: int = 24,
    defringe: bool = True,
) -> np.ndarray:
    r, g, b = parse_hex_color(color)
    target = np.array([r, g, b], dtype=np.float32)
    rgb = arr[..., :3].astype(np.float32)
    orig_alpha = arr[..., 3].astype(np.float32)
    dist = np.max(np.abs(rgb - target), axis=2)  # Chebyshev distance per pixel
    out = arr.copy()

    if feather <= 0:
        match = dist <= tolerance
        out[match, 3] = 0
        return out

    # 0 at/inside tolerance, ramps linearly to 1 over the next `feather` units
    # of distance, then stays 1 (unaffected) further out.
    alpha_scale = np.clip((dist - tolerance) / float(feather), 0.0, 1.0)

    if defringe:
        # JPEG blocking / ringing can leave a thin band of pixels whose
        # colour sits well outside the tolerance+feather band (so stage one
        # leaves them fully opaque) but which are still sandwiched right
        # against the just-removed background. Left alone, that band prints
        # as a thin dark outline around the artwork. Sweep it in too, with a
        # wider but still colour-gated reach - but only where it actually
        # touches the removed area, so real dark artwork elsewhere in the
        # image is never touched.
        removed = alpha_scale <= 0.0
        near_removed = removed.copy()
        h, w = removed.shape
        for dy in (-2, -1, 0, 1, 2):
            for dx in (-2, -1, 0, 1, 2):
                if dy == 0 and dx == 0:
                    continue
                dst_y = slice(max(dy, 0), h + min(dy, 0))
                dst_x = slice(max(dx, 0), w + min(dx, 0))
                src_y = slice(max(-dy, 0), h + min(-dy, 0))
                src_x = slice(max(-dx, 0), w + min(-dx, 0))
                near_removed[dst_y, dst_x] |= removed[src_y, src_x]

        reach = max(feather * 3, 1)
        extended_scale = np.clip((dist - (tolerance + feather)) / float(reach), 0.0, 1.0)
        ring = near_removed & (alpha_scale >= 1.0) & (extended_scale < 1.0)
        alpha_scale = np.where(ring, extended_scale, alpha_scale)

    orig_alpha_arr = orig_alpha
    new_alpha = orig_alpha_arr * alpha_scale

    # Edge pixels partway through the ramp are a blend of the true artwork
    # colour and the knocked-out background colour (anti-aliasing / JPEG
    # blur). Un-blend ("decontaminate") them so their remaining colour isn't
    # tinted toward the removed colour, which is what shows up as a thin
    # outline once composited over a different background.
    ramp = (alpha_scale > 0) & (alpha_scale < 1)
    if np.any(ramp):
        scale = alpha_scale[ramp][..., None]
        decontam = target[None, :] + (rgb[ramp] - target[None, :]) / scale
        out_rgb = out[..., :3].copy()
        out_rgb[ramp] = np.clip(decontam, 0, 255)
        out[..., :3] = out_rgb

    out[..., 3] = np.clip(np.round(new_alpha), 0, 255).astype(np.uint8)
    return out
