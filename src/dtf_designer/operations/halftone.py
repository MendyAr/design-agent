"""halftone: turn soft, semi-transparent areas (fog, glow, smoke) into solid dots.

DTF cannot print partial opacity: a soft fog comes out as haze or a stiff patch
of film. This replaces the alpha gradient with fully opaque dots and fully
clear gaps, so the shirt shows between the dots and the fade is kept by dot
size (or dot density, for `stipple`).

How it works
- Density = the pixel's alpha, mapped so alpha <= `low` is empty and
  alpha >= `high` is solid (clip both ends so no unprintably tiny dots or
  near-solid speckle remain).
- `round` / `square` / `line`: a classic AM halftone on a grid of `cell`
  pixels rotated by `angle`; each dot grows until it covers exactly the local
  density, so dense areas merge into solid.
- `stipple`: random spray-like grains of about `cell` pixels whose coverage
  equals the local density (FM / stochastic look).
- Knocked-out shapes (lettering cut out of the fog) are detected as large,
  fully clear holes and stay clear with crisp edges (cut at alpha 128).
  Tiny transparent specks in the fog (noise) are filled so the core is solid.
- `fade` > 0: ignore the fog's own alpha for the dot size; the shape is solid
  everywhere except a band `fade` pixels wide along the OUTER edge, where the
  dots shrink to nothing. `fade` = 0: dot size follows the fog's alpha.
- `fade_pct` > 0: same, but the band width is a % of the distance from the
  edge to the art's deepest point (100 = the fade starts at the centre).
- `hold` >= 0: a solid envelope `hold` px around the cut-out art, then the
  dots fade from that envelope out to the outer edge.
- `color`: paint all ink one solid colour (e.g. #FFFFFF); empty keeps source.

Output alpha is only 0 or 255. Colour is kept from the source pixel; run
`recolor` afterwards for a single ink colour. Do this at final print size:
scaling a halftone afterwards softens the dots.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from ..core import parse_hex_color
from ..registry import Param, register

_SHAPES = ("round", "square", "line", "stipple")


def _round_threshold(r: np.ndarray) -> np.ndarray:
    """Fraction of a unit cell covered by a centred circle of radius r."""
    r = np.clip(r, 0.0, np.sqrt(0.5))
    area = np.pi * r * r
    big = r > 0.5
    rb = r[big]
    seg = rb * rb * np.arccos(0.5 / rb) - 0.5 * np.sqrt(rb * rb - 0.25)
    area[big] = area[big] - 4.0 * seg
    return np.clip(area, 0.0, 1.0)


def _blur(a: np.ndarray, radius: float) -> np.ndarray:
    if radius <= 0:
        return a
    im = Image.fromarray(np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8), "L")
    return np.asarray(im.filter(ImageFilter.GaussianBlur(radius)), dtype=np.float64) / 255.0


def _screen(h: int, w: int, cell: float, angle: float, shape: str, seed: int) -> np.ndarray:
    """Per-pixel threshold in [0, 1]: a pixel is inked where density > threshold."""
    if shape == "stipple":
        rng = np.random.default_rng(seed)
        noise = rng.random((h, w))
        noise = _blur(noise, max(cell / 3.0, 0.5))
        # rank-normalise to a uniform distribution so coverage == density
        flat = noise.ravel()
        ranks = np.empty(flat.size, dtype=np.float64)
        ranks[np.argsort(flat, kind="stable")] = np.arange(flat.size)
        return (ranks / max(flat.size - 1, 1)).reshape(h, w)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    t = np.deg2rad(angle)
    u = (xx * np.cos(t) + yy * np.sin(t)) / cell
    v = (-xx * np.sin(t) + yy * np.cos(t)) / cell
    fu = u - np.floor(u) - 0.5  # position inside the cell, -0.5..0.5
    fv = v - np.floor(v) - 0.5
    if shape == "round":
        return _round_threshold(np.hypot(fu, fv))
    if shape == "square":
        m = np.maximum(np.abs(fu), np.abs(fv))
        return np.clip((2.0 * m) ** 2, 0.0, 1.0)
    # line
    return np.clip(2.0 * np.abs(fv), 0.0, 1.0)


def _knockouts_and_shape(alpha: np.ndarray, low: int, min_hole: int):
    """Return (knockout mask, outside mask).

    knockout: cut-out shapes inside the art (e.g. lettering). Found as
              enclosed, (nearly) clear regions (alpha <= 30, 8-connected so thin lines hold together) of at least
              `min_hole` px, then grown a few px to their crisp alpha-128 edge.
              Works even when a letter sits right at the fog's outer edge.
    outside:  everything beyond the art's outer edge.
    Small clear specks in the fog belong to neither (they get filled).
    """
    import cv2  # local import: only this op needs OpenCV

    def border_labels(lab):
        e = np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])
        return e

    # 1) letter seeds: truly clear, not touching the image border, big enough
    seed_mask = (alpha <= 30).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(seed_mask, connectivity=8)
    keep = stats[:, cv2.CC_STAT_AREA] >= min_hole
    keep[0] = False
    keep[border_labels(lab)] = False
    knock = keep[lab]
    # 2) grow to the anti-aliased edge (alpha < 128), only a few px
    soft = alpha < 128
    k = np.ones((3, 3), np.uint8)
    for _ in range(3):
        knock = cv2.dilate(knock.astype(np.uint8), k).astype(bool) & soft

    # 3) outer silhouette: lightly smoothed alpha above `low`, holes filled
    sil = _blur(alpha / 255.0, 2.0) * 255.0 > low
    n, lab = cv2.connectedComponents((~sil).astype(np.uint8), connectivity=4)
    edge = border_labels(lab)
    edge = edge[edge != 0]  # 0 = the silhouette itself
    outside = np.isin(lab, edge) & ~sil & ~knock
    return knock, outside


@register(
    name="halftone",
    summary="Turn soft/semi-transparent areas (fog, glow) into solid printable dots; cut-out lettering stays crisp; alpha becomes 0/255.",
    preserves_alpha=False,  # the whole point is to replace partial alpha with dots
    params=[
        Param("cell", "float", "Dot spacing in pixels (bigger = bigger dots). At 300 PPI, 15 px ~ 20 LPI.", default=12.0),
        Param("angle", "float", "Screen angle in degrees (45 is the safe default).", default=45.0),
        Param("shape", "str", "Dot shape: round | square | line | stipple (random spray grains).", default="round"),
        Param("fade", "float", "Width in px of the dotted band along the outer edge; inside it is solid. 0 = dot size follows the fog's alpha.", default=0.0),
        Param("fade_pct", "float", "Fade band as % of the distance from the outer edge to the art's centre (100 = fade starts at the centre). Overrides fade when > 0.", default=0.0),
        Param("hold", "float", "Keep this many px of solid ink around the cut-out art, then fade from there to the outer edge. -1 = off. Overrides fade/fade_pct.", default=-1.0),
        Param("color", "str", "Paint all ink this colour (#RRGGBB, e.g. #FFFFFF for uniform white). Empty = keep source colours.", default=""),
        Param("low", "int", "Alpha at or below this counts as empty (outer edge of the art), 0-255.", default=20),
        Param("high", "int", "fade=0 only: alpha at or above this prints solid, 0-255.", default=230),
        Param("min_hole", "int", "Enclosed clear areas smaller than this (px) are fog noise and get filled; bigger ones are knocked-out art and stay clear.", default=30),
        Param("smooth", "float", "fade=0 only: blur radius (px) on the density before screening. 0 = off.", default=1.5),
        Param("seed", "int", "Random seed for stipple.", default=1),
    ],
)
def halftone(
    arr: np.ndarray,
    cell: float = 12.0,
    angle: float = 45.0,
    shape: str = "round",
    fade: float = 0.0,
    fade_pct: float = 0.0,
    hold: float = -1.0,
    color: str = "",
    low: int = 20,
    high: int = 230,
    min_hole: int = 30,
    smooth: float = 1.5,
    seed: int = 1,
) -> np.ndarray:
    import cv2

    shape = shape.lower()
    if shape not in _SHAPES:
        raise ValueError(f"shape must be one of {', '.join(_SHAPES)}; got {shape!r}")
    if cell < 2:
        raise ValueError("cell must be at least 2 pixels")
    if not 0 <= low < high <= 255:
        raise ValueError("need 0 <= low < high <= 255")
    if fade < 0 or fade_pct < 0:
        raise ValueError("fade and fade_pct must be >= 0")

    h, w = arr.shape[:2]
    alpha = arr[..., 3].astype(np.float64)
    knock, outside = _knockouts_and_shape(alpha, low, max(int(min_hole), 1))
    inside = ~outside  # the art's filled silhouette (letters included)

    dist_edge = None
    if hold >= 0 or fade_pct > 0 or fade > 0:
        # Distance from the outer edge, measured through the letters as if
        # they were filled, so the band only follows the outer silhouette.
        dist_edge = cv2.distanceTransform(inside.astype(np.uint8), cv2.DIST_L2, 5)

    if hold >= 0 and knock.any():
        # Solid "envelope" hugging the cut-out art, then a fade that reaches
        # zero exactly at the outer edge: t = a / (a + b), where a = distance
        # to the outer edge, b = distance beyond the envelope.
        dist_art = cv2.distanceTransform((~knock).astype(np.uint8), cv2.DIST_L2, 5)
        a = dist_edge
        b = np.maximum(dist_art - float(hold), 0.0)
        d = np.where(b <= 0, 1.0, a / np.maximum(a + b, 1e-6))
        solid = (b <= 0) & inside
    elif hold >= 0 or fade_pct > 0 or fade > 0:
        if hold >= 0 or fade_pct > 0:
            pct = fade_pct if fade_pct > 0 else 100.0
            band = max(float(dist_edge.max()) * min(pct, 100.0) / 100.0, 1.0)
        else:
            band = float(fade)
        d = np.clip(dist_edge / band, 0.0, 1.0)
        solid = d >= 1.0
    else:
        density = np.clip((alpha - low) / float(high - low), 0.0, 1.0)
        # fill the fog's tiny clear specks: treat them like their surroundings
        speck = inside & ~knock & (alpha < high)
        local = _blur(density, max(smooth, 3.0))
        density = np.where(speck & (local >= 0.999), 1.0, density)
        solid = (alpha >= high) | (inside & ~knock & (local >= 0.999))
        d = _blur(density, smooth)
        d[solid] = 1.0

    ink = ((d > _screen(h, w, cell, angle, shape, seed)) | solid) & inside
    ink &= ~knock  # cut-out lettering stays clear, edge at alpha 128

    out = arr.copy()
    if color:
        out[..., :3] = np.array(parse_hex_color(color), dtype=np.uint8)
    out[..., 3] = np.where(ink, 255, 0).astype(np.uint8)
    return out
