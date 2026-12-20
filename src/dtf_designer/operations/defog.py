"""defog: remove a baked-in white fog fade from a cut-out subject.

Background-removal tools often keep the soft white "vignette" fade at the
bottom of a photo subject (e.g. a wolf's chest fading into white) as OPAQUE
light-grey/white pixels. On a dark shirt that prints as a white smudge.

This op finds that fog -- smooth (low local texture), light areas near the
subject's outer edge, below `from_y` -- and un-mixes the white out of it
(colour-to-alpha against white), so the dark fur stays and fades out to
transparency instead of to white. Areas away from the edge (white muzzle,
chin, cheeks) are textured or too far inside and are left untouched. Only
the largest shape (the subject) is processed; separate shapes such as text
are not changed.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..registry import Param, register


@register(
    name="defog",
    summary="Remove a baked-in white fog/vignette fade at the bottom of a cut-out subject; fur fades to transparent instead of white.",
    preserves_alpha=False,
    params=[
        Param("from_y", "int", "Only treat fog below this row (px); ramps in over 80px. Use ~just below the face.", default=0),
        Param("reach", "int", "How far inside the subject's outer edge the fog may be removed (px).", default=200),
        Param("white", "int", "Lightness counted as pure fog (0-255); lighter is removed fully.", default=225),
        Param("dark", "int", "Lightness counted as solid fur (0-255); darker is kept fully.", default=60),
        Param("edge_fade", "int", "Inside the fog area, fade the outer edge to transparent over this many px (removes a leftover grey band).", default=10),
    ],
)
def defog(arr: np.ndarray, from_y: int = 0, reach: int = 200, white: int = 225, dark: int = 60, edge_fade: int = 10) -> np.ndarray:
    im = arr.astype(np.float32) / 255.0
    rgb, a = im[..., :3], im[..., 3]
    h, w = a.shape
    lum = rgb.mean(axis=2) * 255.0

    # fog = smooth + light (local mean high, local std low)
    k = 31
    m = cv2.blur(lum, (k, k))
    s = np.sqrt(np.maximum(cv2.blur(lum * lum, (k, k)) - m * m, 0))
    fog = ((m > 110) & (s < 40) & (a > 0.3)).astype(np.float32)
    mask = np.clip(cv2.GaussianBlur(fog, (0, 0), 18) * 2.5, 0, 1)
    mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (61, 61)))

    # only the main subject (largest blob), not text or other shapes
    n, lab = cv2.connectedComponents(((a > 0.02) * 255).astype(np.uint8), connectivity=8)
    if n > 1:
        sizes = np.bincount(lab.ravel())
        sizes[0] = 0
        mask *= (lab == sizes.argmax())

    yy = np.arange(h, dtype=np.float32)[:, None]
    mask *= np.clip((yy - from_y) / 80.0, 0, 1)
    dist = cv2.distanceTransform(((a > 0.05) * 255).astype(np.uint8), cv2.DIST_L2, 5)
    mask *= np.clip((reach - dist) / 60.0, 0, 1)

    # colour-to-alpha against white inside the mask
    darkness = np.clip((white - lum) / max(white - dark, 1), 0, 1)
    edge = np.clip(dist / max(edge_fade, 1), 0, 1)
    # the edge fade only eats grey fog; solid-dark pixels (e.g. a letter touching
    # the subject) are kept whole
    keep = darkness ** 1.4 * (edge + (1 - edge) * darkness ** 4)
    safe = np.maximum(darkness, 1e-3)[..., None]
    unmixed = np.minimum(np.clip((rgb - (1 - safe)) / safe, 0, 1), rgb)

    new_a = a * ((1 - mask) + mask * keep)
    new_rgb = rgb * (1 - mask[..., None]) + unmixed * mask[..., None]
    out = np.dstack([new_rgb, new_a])
    return (out * 255 + 0.5).astype(np.uint8)
