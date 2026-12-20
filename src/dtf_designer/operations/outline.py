"""outline: add a solid contour (border) around the design's visible shape.

The border is drawn behind the art, so the art's own pixels are untouched. The
canvas grows by `width` on every side so the border is never cut off.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..core import parse_hex_color
from ..registry import Param, register


@register(
    name="outline",
    summary="Add a solid contour/border of a chosen colour and width around the design, behind the art; canvas grows so nothing is cut off.",
    preserves_alpha=False,  # alpha grows by the border
    params=[
        Param("width", "int", "Border thickness in pixels.", default=20),
        Param("color", "color", "Border colour.", default="#FFFFFF"),
        Param("inside", "str", "What happens inside holes of the design (inside a hollow heart, inside letters): none = border only around the outside, holes stay transparent; fill = holes filled with the border colour; outline = inner edges get a border too.", default="none"),
        Param("round", "bool", "Round corners (true) or keep them sharp (false).", default=True),
        Param("smooth", "int", "Blur radius after growing, to round off bumps in the border (0 = off).", default=8),
        Param("ignore_wisps", "int", "Ignore hairs/threads/specks thinner than this many px when tracing, so fringe doesn't make the border bumpy (0 = trace everything).", default=6),
        Param("alpha_threshold", "int", "Alpha at or below this counts as empty.", default=10),
    ],
)
def outline(arr: np.ndarray, width: int = 20, color: str = "#FFFFFF", inside: str = "none",
            round: bool = True, smooth: int = 8, ignore_wisps: int = 6, alpha_threshold: int = 10) -> np.ndarray:
    if width < 1:
        raise ValueError("width must be at least 1")
    h, w = arr.shape[:2]
    pad = int(width) + int(max(smooth, 0)) + 1
    src = np.zeros((h + 2 * pad, w + 2 * pad, 4), dtype=np.uint8)
    src[pad:pad + h, pad:pad + w] = arr

    mask = (src[..., 3] > alpha_threshold).astype(np.uint8) * 255
    if ignore_wisps > 0:
        o = 2 * int(ignore_wisps) + 1
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (o, o)))
    if inside not in ("none", "fill", "outline"):
        raise ValueError("inside must be none, fill or outline")
    holes = None
    if inside in ("none", "fill"):
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        filled = np.zeros_like(mask)
        cv2.drawContours(filled, contours, -1, 255, thickness=cv2.FILLED)
        if inside == "none":
            holes = (filled > 0) & (mask == 0)
        mask = filled

    k = 2 * int(width) + 1
    shape = cv2.MORPH_ELLIPSE if round else cv2.MORPH_RECT
    grown = cv2.dilate(mask, cv2.getStructuringElement(shape, (k, k)))
    if smooth > 0:
        s = 2 * int(smooth) + 1
        grown = cv2.GaussianBlur(grown, (s, s), 0)
        grown = np.where(grown >= 128, 255, 0).astype(np.uint8)

    if holes is not None:
        grown[holes] = 0          # outer border only: holes stay transparent
    r, g, b = parse_hex_color(color)
    border = np.zeros_like(src)
    border[..., 0], border[..., 1], border[..., 2] = r, g, b
    border[..., 3] = grown

    # composite art over border ("over" operator)
    a_art = src[..., 3:4].astype(np.float32) / 255.0
    a_bor = border[..., 3:4].astype(np.float32) / 255.0
    a_out = a_art + a_bor * (1 - a_art)
    rgb = (src[..., :3] * a_art + border[..., :3] * a_bor * (1 - a_art)) / np.maximum(a_out, 1e-6)
    out = np.dstack([np.clip(rgb + 0.5, 0, 255), np.clip(a_out * 255 + 0.5, 0, 255)]).astype(np.uint8)
    return out
