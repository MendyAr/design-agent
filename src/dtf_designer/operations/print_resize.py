"""print_resize: scale artwork to a physical print size at a given DPI.

Converts any input format Pillow reads (webp, avif, jpg...) to a PNG sized so it
prints at `width_cm` x `height_cm` at `dpi`. Aspect ratio is kept: the art is
fitted inside the canvas and centred on transparent padding (pad=true) or the
output is sized to the art's aspect (pad=false).
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from ..registry import Param, register


@register(
    name="print_resize",
    summary="Scale to a physical print size at a given DPI (Lanczos), writing DPI metadata.",
    preserves_alpha=False,  # dimensions change
    sets_dpi=True,
    params=[
        Param("width_cm", "float", "Print width in cm.", default=35.0),
        Param("height_cm", "float", "Print height in cm.", default=35.0),
        Param("dpi", "int", "Output DPI.", default=300),
        Param("pad", "bool", "Pad to the exact W x H canvas with transparency; false = size to art aspect.", default=True),
    ],
)
def print_resize(arr: np.ndarray, width_cm: float = 35.0, height_cm: float = 35.0,
                 dpi: int = 300, pad: bool = True) -> np.ndarray:
    box_w = round(width_cm / 2.54 * dpi)
    box_h = round(height_cm / 2.54 * dpi)
    h, w = arr.shape[:2]
    scale = min(box_w / w, box_h / h)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    # premultiply so transparent pixels don't bleed colour into edges
    im = Image.fromarray(arr, "RGBA")
    scaled = np.array(im.convert("RGBa").resize((nw, nh), Image.LANCZOS).convert("RGBA"))
    if not pad:
        return scaled
    out = np.zeros((box_h, box_w, 4), dtype=np.uint8)
    y0, x0 = (box_h - nh) // 2, (box_w - nw) // 2
    out[y0:y0 + nh, x0:x0 + nw] = scaled
    return out
