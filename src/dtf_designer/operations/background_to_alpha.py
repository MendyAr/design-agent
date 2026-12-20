"""background_to_alpha: remove a solid background that touches the image border.

Unlike color_to_alpha (which keys the colour out *everywhere*), this only
removes background-coloured pixels that are connected to the outer edge of the
image. Same-coloured highlights, reflections or details *inside* the artwork
(e.g. a pale-blue sheen on a jacket, white-blue frost on a snowflake) are left
alone. Edges get a short soft ramp and are decontaminated of the background
colour, exactly like color_to_alpha. Pure numpy - no extra dependencies.
"""
from __future__ import annotations

import numpy as np

from ..core import parse_hex_color
from ..registry import Param, register


def _propagate_rows(mask: np.ndarray, seeds: np.ndarray) -> np.ndarray:
    """Spread seeds along horizontal runs of `mask`."""
    h, w = mask.shape
    prev = np.zeros_like(mask)
    prev[:, 1:] = mask[:, :-1]
    starts = mask & ~prev
    run_id = np.cumsum(starts.ravel()).reshape(h, w) * mask
    hit = np.zeros(int(run_id.max()) + 1, dtype=bool)
    hit[run_id[seeds & mask]] = True
    hit[0] = False
    return hit[run_id] & mask


def _flood_from_border(mask: np.ndarray, edges: str = "tblr") -> np.ndarray:
    """4-connected region of `mask` reachable from the chosen image edges."""
    seeds = np.zeros_like(mask)
    edges = edges.lower()
    if "t" in edges:
        seeds[0, :] = True
    if "b" in edges:
        seeds[-1, :] = True
    if "l" in edges:
        seeds[:, 0] = True
    if "r" in edges:
        seeds[:, -1] = True
    seeds &= mask
    count = -1
    for _ in range(2000):
        seeds = _propagate_rows(mask, seeds)
        seeds = _propagate_rows(mask.T, seeds.T).T
        n = int(seeds.sum())
        if n == count:
            break
        count = n
    return seeds


def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    """Square (Chebyshev) dilation by `radius` px, separable."""
    out = mask.copy()
    h, w = mask.shape
    for d in range(1, radius + 1):
        out[:, d:] |= mask[:, : w - d]
        out[:, : w - d] |= mask[:, d:]
    tmp = out.copy()
    for d in range(1, radius + 1):
        out[d:, :] |= tmp[: h - d, :]
        out[: h - d, :] |= tmp[d:, :]
    return out


@register(
    name="background_to_alpha",
    summary="Remove a solid background colour only where it connects to the image border; "
    "same-coloured details inside the artwork are kept.",
    preserves_alpha=False,
    params=[
        Param("color", "color", "Background colour to remove, #RRGGBB.", default="#FFFFFF"),
        Param("tolerance", "int", "Max per-channel distance to count as background (0-255).", default=12),
        Param(
            "feather",
            "int",
            "Extra distance beyond tolerance over which alpha ramps 0->255 along the "
            "artwork's edge, with background-colour decontamination. 0 = hard edge.",
            default=20,
        ),
        Param(
            "edge_reach",
            "int",
            "How many px from the removed background the soft ramp may reach into the artwork.",
            default=3,
        ),
        Param(
            "seed_edges",
            "str",
            "Which image edges the background removal may start from, as letters "
            "t(op) b(ottom) l(eft) r(ight). Use e.g. 't' when the artwork is cropped "
            "by the other edges and has background-coloured pixels touching them.",
            default="tblr",
        ),
    ],
)
def background_to_alpha(
    arr: np.ndarray,
    color: str = "#FFFFFF",
    tolerance: int = 12,
    feather: int = 20,
    edge_reach: int = 3,
    seed_edges: str = "tblr",
) -> np.ndarray:
    r, g, b = parse_hex_color(color)
    target = np.array([r, g, b], dtype=np.float32)
    rgb = arr[..., :3].astype(np.float32)
    dist = np.max(np.abs(rgb - target), axis=2)

    core = _flood_from_border(dist <= tolerance, seed_edges)
    scale = np.ones(dist.shape, dtype=np.float32)
    scale[core] = 0.0

    if feather > 0 and edge_reach > 0:
        zone = _dilate(core, int(edge_reach)) & ~core
        ramp = np.clip((dist - tolerance) / float(feather), 0.0, 1.0)
        scale[zone] = ramp[zone]

    out = arr.copy()
    partial = (scale > 0) & (scale < 1)
    if np.any(partial):
        s = scale[partial][..., None]
        un = target[None, :] + (rgb[partial] - target[None, :]) / s
        out_rgb = out[..., :3].copy()
        out_rgb[partial] = np.clip(un, 0, 255)
        out[..., :3] = out_rgb
    out[..., 3] = np.clip(np.round(arr[..., 3].astype(np.float32) * scale), 0, 255).astype(np.uint8)
    return out
