"""sharpen: alpha-aware unsharp mask for crisp print edges."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from ..registry import Param, register


@register(
    name="sharpen",
    summary="Alpha-aware unsharp mask (works on premultiplied colour so edges don't halo); also crisps the alpha edge.",
    preserves_alpha=False,  # edge alpha is sharpened too
    params=[
        Param("radius", "float", "Blur radius in px.", default=1.6),
        Param("amount", "float", "Strength (1.0 = 100%).", default=1.2),
        Param("threshold", "int", "Ignore differences below this (0-255) to avoid amplifying noise.", default=0),
    ],
)
def sharpen(arr: np.ndarray, radius: float = 1.6, amount: float = 1.2, threshold: int = 0) -> np.ndarray:
    a = arr[..., 3:4].astype(np.float32) / 255.0
    pm = np.concatenate([arr[..., :3].astype(np.float32) * a, arr[..., 3:4].astype(np.float32)], axis=2)
    chans = []
    for i in range(4):
        base = pm[..., i]
        blur = np.asarray(Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(radius)), dtype=np.float32)
        diff = base - blur
        diff[np.abs(diff) < threshold] = 0
        chans.append(np.clip(base + amount * diff, 0, 255))
    pm = np.stack(chans, axis=2)
    alpha = np.clip(pm[..., 3], 0, 255)
    af = np.maximum(alpha / 255.0, 1e-6)
    rgb = np.clip(pm[..., :3] / af[..., None], 0, 255)
    rgb[alpha < 1] = 0
    return np.concatenate([np.round(rgb), np.round(alpha)[..., None]], axis=2).astype(np.uint8)
