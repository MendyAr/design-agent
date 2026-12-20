"""make_fog: put a soft white fog / glow cloud around a logo, logo cut out.

Input: a logo (any colour) on transparency. Output: a white cloud that is
solid around the logo and fades out with a soft, slightly cloudy edge; the
logo itself becomes a clear knock-out (so the garment shows through), or stays
in its own colour with knockout=false. Run `halftone` next to turn the soft
fog into printable dots, and `pattern_color` for a colourway.

The canvas grows by `margin` on every side so the fog has room.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..core import parse_hex_color
from ..registry import Param, register
from .pattern_color import _noise


def _fill_holes(m: np.ndarray) -> np.ndarray:
    h, w = m.shape
    pad = np.pad(m.astype(np.uint8), 1)
    cv2.floodFill(pad, np.zeros((h + 4, w + 4), np.uint8), (0, 0), 2)
    return pad[1:-1, 1:-1] != 2


@register(
    name="make_fog",
    summary="Add a soft white fog/glow cloud around a logo (logo cut out); canvas grows by margin. Follow with halftone.",
    preserves_alpha=False,
    params=[
        Param("spread", "int", "Solid fog in px around the logo before it starts to fade.", default=60),
        Param("fade", "int", "Width in px of the soft fade to nothing.", default=250),
        Param("shape", "str", "follow (cloud hugs the logo's outer outline) | oval (round cloud around it).", default="follow"),
        Param("rough", "float", "Cloudiness of the outer edge, 0 = smooth, 1 = very ragged.", default=0.35),
        Param("margin", "int", "Transparent px added on every side (default spread+fade+20).", default=-1),
        Param("knockout", "bool", "Cut the logo out of the fog (true) or keep it in its own colour on top (false).", default=True),
        Param("color", "color", "Fog colour.", default="#FFFFFF"),
        Param("seed", "int", "Random seed for the cloudy edge.", default=1),
    ],
)
def make_fog(arr: np.ndarray, spread: int = 60, fade: int = 250, shape: str = "follow", rough: float = 0.35,
             margin: int = -1, knockout: bool = True, color: str = "#FFFFFF", seed: int = 1) -> np.ndarray:
    if margin < 0:
        margin = spread + fade + 20
    arr = np.pad(arr, ((margin, margin), (margin, margin), (0, 0)))
    h, w = arr.shape[:2]
    art = arr[..., 3] > 20
    if not art.any():
        raise ValueError("make_fog: the image has no artwork")
    if shape == "oval":
        ys, xs = np.nonzero(art)
        cy, cx = (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2
        ry, rx = (ys.max() - ys.min()) / 2 * 1.08, (xs.max() - xs.min()) / 2 * 1.08
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.sqrt(((yy - cy) / ry) ** 2 + ((xx - cx) / rx) ** 2)
        d = np.maximum(r - 1, 0) * min(rx, ry)          # px outside the oval
        d = np.minimum(d, cv2.distanceTransform((~art).astype(np.uint8), cv2.DIST_L2, 5))
    elif shape == "follow":
        # convex hull of the logo: bridges open letters (like the mouths of
        # a C) so the cloud has no pinches
        pts = cv2.findNonZero(art.astype(np.uint8))
        hull = cv2.convexHull(pts)
        sil = np.zeros((h, w), np.uint8)
        cv2.fillConvexPoly(sil, hull, 1)
        sil = sil.astype(bool) | art
        d = cv2.distanceTransform((~sil).astype(np.uint8), cv2.DIST_L2, 5)
    else:
        raise ValueError("shape must be follow or oval")
    rng = np.random.default_rng(seed)
    if rough > 0:
        n = 0.65 * _noise(h, w, max(8, fade * 0.6), rng) + 0.35 * _noise(h, w, max(4, fade * 0.2), rng)
        d = d + (n - 0.5) * 2 * rough * fade * 0.6
    t = np.clip((d - spread) / max(1, fade), 0, 1)
    fog = 1 - t * t * (3 - 2 * t)                       # smoothstep fade
    out = np.zeros_like(arr)
    out[..., :3] = parse_hex_color(color)
    out[..., 3] = np.clip(np.rint(fog * 255), 0, 255).astype(np.uint8)
    if knockout:
        a = arr[..., 3].astype(np.float32) / 255
        out[..., 3] = np.clip(np.rint(out[..., 3] * (1 - a)), 0, 255).astype(np.uint8)
    else:
        a = arr[..., 3:4].astype(np.float32) / 255
        out[..., :3] = np.rint(out[..., :3] * (1 - a) + arr[..., :3] * a).astype(np.uint8)
        out[..., 3] = np.maximum(out[..., 3], arr[..., 3])
    return out
