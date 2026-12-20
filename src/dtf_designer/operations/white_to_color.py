"""white_to_color: repaint only the white parts of a design, keep every other colour.

For designs that mix white with coloured art (e.g. white lettering over a pink
cup): turning the white into black for light garments without touching the
colours, which invert_rgb would flip (pink -> green).

Each pixel gets a "whiteness" weight from two soft ramps:
  * neutrality: chroma (max - min channel) at or below chroma_low counts as
    fully neutral, at or above chroma_high as fully coloured;
  * lightness: the darkest channel at or above light_high counts as fully
    light, at or below light_low as not white.
The pixel is blended toward the target colour by that weight, so anti-aliased
white-to-colour edges change smoothly. Alpha is untouched.
"""
from __future__ import annotations

import numpy as np

from ..core import parse_hex_color, with_rgb
from ..registry import Param, register


def _ramp(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    if hi <= lo:
        return (x >= hi).astype(np.float32)
    return np.clip((x - lo) / (hi - lo), 0.0, 1.0)


@register(
    name="white_to_color",
    summary="Repaint only white/near-white pixels with one colour (default black); other colours and alpha are kept.",
    params=[
        Param("color", "color", "Colour to paint the white parts, #RRGGBB.", default="#000000"),
        Param("chroma_low", "int", "Max channel spread still counted as fully white (0-255).", default=10),
        Param("chroma_high", "int", "Channel spread from which a pixel counts as coloured (0-255).", default=40),
        Param("light_low", "int", "Darkest-channel value at or below which a pixel is not white.", default=180),
        Param("light_high", "int", "Darkest-channel value from which a pixel counts as fully light.", default=230),
    ],
)
def white_to_color(
    arr: np.ndarray,
    color: str = "#000000",
    chroma_low: int = 10,
    chroma_high: int = 40,
    light_low: int = 180,
    light_high: int = 230,
) -> np.ndarray:
    rgb = arr[..., :3].astype(np.float32)
    mn = rgb.min(axis=-1)
    chroma = rgb.max(axis=-1) - mn
    w = (1.0 - _ramp(chroma, chroma_low, chroma_high)) * _ramp(mn, light_low, light_high)
    target = np.array(parse_hex_color(color), dtype=np.float32)
    out = rgb * (1.0 - w[..., None]) + target * w[..., None]
    return with_rgb(arr, np.clip(np.rint(out), 0, 255).astype(np.uint8))
