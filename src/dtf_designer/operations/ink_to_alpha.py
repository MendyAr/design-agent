"""ink_to_alpha: turn dark artwork on a light background (a scan, photo or
low-res JPG) into a clean, flat, single-colour shape on transparency, upscaled.

The ink coverage is measured against the page and ink brightness, upscaled
smoothly, denoised, cut at 50% on a supersampled grid and averaged down - giving
crisp anti-aliased edges with no JPEG noise, paper texture or specks.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from ..registry import Param, register

SS = 4  # internal supersampling on top of `scale`


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


@register(
    name="ink_to_alpha",
    summary="Dark art on light paper (scan / low-res JPG) -> clean flat single-colour shape on transparency, upscaled with crisp edges.",
    preserves_alpha=False,
    params=[
        Param("scale", "float", "Output size multiplier.", default=3.0),
        Param("color", "color", "Fill colour of the result, #RRGGBB.", default="#000000"),
        Param("level", "float", "Ink coverage (0-1) where the edge is cut; 0.5 = midway.", default=0.5),
        Param("denoise", "float", "Blur (in source px) applied before cutting, to remove JPEG noise.", default=0.8),
        Param("speck", "float", "Drop blobs smaller than this fraction of the largest one (0 = keep all).", default=0.005),
    ],
)
def ink_to_alpha(arr: np.ndarray, scale: float = 3.0, color: str = "#000000",
                 level: float = 0.5, denoise: float = 0.8, speck: float = 0.005) -> np.ndarray:
    import cv2

    rgb = arr[..., :3].astype(np.float32)
    a = arr[..., 3:4].astype(np.float32) / 255.0
    rgb = rgb * a + 255.0 * (1 - a)                 # transparent -> paper white
    lum = rgb @ np.array([0.299, 0.587, 0.114], np.float32)
    page, ink = np.percentile(lum, 97), np.percentile(lum, 3)
    if page - ink < 20:
        raise ValueError("not enough contrast between ink and page")
    cov = np.clip((page - lum) / (page - ink), 0, 1)

    h, w = cov.shape
    big = cv2.resize(cov, (round(w * scale * SS), round(h * scale * SS)), interpolation=cv2.INTER_CUBIC)
    if denoise > 0:
        big = cv2.GaussianBlur(big, (0, 0), denoise * scale * SS)
    mask = (big > level).astype(np.uint8)
    if speck > 0:
        n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        if n > 1:
            areas = stats[1:, cv2.CC_STAT_AREA]
            keep = np.r_[False, areas >= areas.max() * speck]
            mask = keep[lab].astype(np.uint8)
    out_w, out_h = round(w * scale), round(h * scale)
    a8 = cv2.resize(mask * 255, (out_w, out_h), interpolation=cv2.INTER_AREA)

    out = np.zeros((out_h, out_w, 4), np.uint8)
    out[..., 0], out[..., 1], out[..., 2] = _hex(color)
    out[..., 3] = a8
    return out
