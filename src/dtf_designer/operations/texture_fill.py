"""texture_fill: fill dark artwork with a fabric/photo texture; alpha kept.

The texture sample is spread over the whole image with randomly picked,
soft-blended patches, so even a small swatch covers a large design without
an obvious repeating grid. Like `tint`, each pixel is mapped by its
luminance: black areas become the texture, white stays white, and greys
land in between, so specks and distressing in the art survive.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from ..core import load_rgba, with_rgb
from ..registry import Param, register


def _fill(tex: np.ndarray, h: int, w: int, seed: int, tries: int = 40) -> np.ndarray:
    """Patch-based fill: each patch is the best of `tries` random candidates at
    matching what is already laid down in its overlap, then soft-blended, so
    weave lines carry on across patch borders instead of showing seams."""
    th, tw = tex.shape[:2]
    t = max(16, min(th, tw))                      # patch size
    ov = max(4, t // 5)                           # overlap
    step = t - ov
    rng = np.random.default_rng(seed)
    ramp = np.ones(t, np.float32)
    ramp[:ov] = np.linspace(0.05, 1, ov)
    ramp[-ov:] = np.linspace(1, 0.05, ov)
    wmask = np.outer(ramp, ramp)[..., None]
    acc = np.zeros((h + t, w + t, 3), np.float32)
    wsum = np.zeros((h + t, w + t, 1), np.float32)
    for y in range(0, h, step):
        for x in range(0, w, step):
            have = wsum[y:y + t, x:x + t] > 0
            best, best_err = None, np.inf
            cur = acc[y:y + t, x:x + t] / np.maximum(wsum[y:y + t, x:x + t], 1e-6)
            for _ in range(tries if have.any() else 1):
                oy = rng.integers(0, th - t + 1)
                ox = rng.integers(0, tw - t + 1)
                cand = tex[oy:oy + t, ox:ox + t]
                err = float((((cand - cur) ** 2) * have).sum()) if have.any() else 0.0
                if err < best_err:
                    best, best_err = cand, err
            acc[y:y + t, x:x + t] += best * wmask
            wsum[y:y + t, x:x + t] += wmask
    return (acc / np.maximum(wsum, 1e-6))[:h, :w]


@register(
    name="texture_fill",
    summary="Fill dark art with a texture image (e.g. denim): black -> texture, white stays white, greys in between; alpha kept.",
    params=[
        Param("texture", "str", "Path to the texture sample image (a clean, fully filled crop).", required=True),
        Param("scale", "float", "Resize the texture sample by this factor before filling.", default=1.0),
        Param("seed", "int", "Random seed for patch placement (change for a different layout).", default=1),
        Param("tries", "int", "Candidates tested per patch for the best seam match (higher = smoother, slower).", default=40),
    ],
)
def texture_fill(arr: np.ndarray, texture: str = "", scale: float = 1.0, seed: int = 1, tries: int = 40) -> np.ndarray:
    if not texture:
        raise ValueError("texture_fill needs --texture <path to texture image>")
    from ..settings import resolve_texture
    tex = load_rgba(resolve_texture(texture))[..., :3]
    if scale != 1.0:
        im = Image.fromarray(tex, "RGB")
        im = im.resize((max(16, round(im.width * scale)), max(16, round(im.height * scale))), Image.LANCZOS)
        tex = np.array(im)
    h, w = arr.shape[:2]
    fill = _fill(tex.astype(np.float32), h, w, seed, tries)
    rgb = arr[..., :3].astype(np.float32)
    lum = ((0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) / 255.0)[..., None]
    out = fill + (255.0 - fill) * lum
    return with_rgb(arr, np.clip(np.rint(out), 0, 255).astype(np.uint8))
