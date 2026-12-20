"""pattern_color: colour the artwork with a pattern instead of one flat colour.

Built for halftone fog (white dots) that has to come in a themed colourway,
but works on any shape: the alpha (the dots, the lettering) is never touched,
only the colour inside it changes.

Styles
------
winter       smooth flowing blend through a cold palette (ice blue, glacier
             teal, lilac, frost white) - neighbouring dots share a colour family.
winter_dots  colour spreads evenly from the heart of the design out to its
             edge, following the silhouette (rings of the palette, first colour
             in the centre, last at the edge); transparent areas are skipped.
leopard      leopard / cheetah print: camel base, dark broken rosettes with a
             warm brown centre. Dots take the colour of the print under them.
stripes / swirl / marble / patches / rings
             palette-driven patterns (soft diagonal bands, spiral around the
             centre, veined marble, hard-edged camo patches, ripples).
leopard_real dense fashion leopard (packed broken rosettes, rust centres,
             cream-to-orange base); palette = cream,tan,orange,rust,black.
image        fill with a pattern image (--texture), e.g. a real leopard swatch.
solid        one flat colour (--color), e.g. off-white #F3EBDC.

Presets are muted on purpose: DTF prints neon/over-saturated colours poorly.

--palette overrides the colours ("#hex,#hex,..."): for winter/winter_dots the
stops of the blend, for leopard "base,centre,spot". Presets by name:
winter, winter_out, aurora, icy_pastel, frost, nordic, berry_frost, pine,
leopard, snow_leopard, leopard_real, snow_leopard_real.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..core import parse_hex_color, with_rgb
from ..registry import Param, register

WINTER = ["#E3F1F8", "#A3CDE6", "#5E93C6", "#34568F", "#8484C0", "#C9BEE8", "#7CBDBA"]
LEOPARD = ["#D9A15A", "#A8642A", "#17110C"]  # base, rosette centre, spots
PRESETS = {
    "winter": WINTER,
    # centre -> edge order for winter_dots
    "winter_out": ["#F4F9FC", "#CFE6F3", "#9DC7E3", "#6F9DCB", "#8686C2", "#4F5F9E", "#2E3D72"],
    # muted, DTF-friendly (no neon): saturation kept moderate
    "aurora": ["#EAF4F0", "#A8D5C8", "#5FA8A0", "#4F78A8", "#7C6AA8", "#B07AA6", "#D9A0B5"],
    "icy_pastel": ["#F7F9FA", "#DCE8F0", "#B8CFE0", "#C4BAD9", "#E2BCCD", "#A9C9D6", "#8FA8C9"],
    "frost": ["#EEF3F7", "#BFD3E0", "#8FAAC2", "#6C7FA6", "#9A8FB8", "#C9BFD8"],
    "nordic": ["#F1ECE4", "#A9C2C9", "#5E8A94", "#3F5C78", "#8E6F8E", "#C79BA6"],
    "berry_frost": ["#F3E9EE", "#D7B8C8", "#A77B9A", "#6E5A8A", "#8FA3C4", "#C8D6E6"],
    "pine": ["#EEF1EA", "#B5C8B8", "#6F9283", "#3E5E58", "#8BA6B8", "#D6C7B0"],
    "leopard": LEOPARD,
    "snow_leopard": ["#E9E6E1", "#C9C4BE", "#3B3836"],
    # leopard_real: cream, tan, orange, rust, black
    "leopard_real": ["#FBE9D6", "#E2A46A", "#C8692C", "#5A2614", "#120A06"],
    "snow_leopard_real": ["#F4F2EE", "#D8D4CE", "#B9B2AA", "#6E6862", "#1E1C1B"],
}


def _palette(spec: str, default: list[str]) -> np.ndarray:
    if spec in PRESETS:
        spec = ",".join(PRESETS[spec])
    cols = [c.strip() for c in spec.split(",") if c.strip()] if spec else default
    return np.array([parse_hex_color(c) for c in cols], np.float32)


def _noise(h: int, w: int, cell: float, rng: np.random.Generator) -> np.ndarray:
    """Smooth value noise in [0, 1]: a random grid, bicubic-upsampled."""
    gh, gw = max(2, int(h / cell) + 3), max(2, int(w / cell) + 3)
    grid = rng.random((gh, gw)).astype(np.float32)
    big = cv2.resize(grid, (int(gw * cell), int(gh * cell)), interpolation=cv2.INTER_CUBIC)
    n = big[:h, :w]
    return (n - n.min()) / max(1e-6, float(n.max() - n.min()))


def _ramp(t: np.ndarray, pal: np.ndarray) -> np.ndarray:
    """Map t in [0,1] along the palette stops (linear between neighbours)."""
    k = len(pal) - 1
    x = np.clip(t, 0, 1) * k
    i = np.minimum(x.astype(int), k - 1) if k else np.zeros_like(x, int)
    f = (x - i)[..., None]
    return pal[i] * (1 - f) + pal[np.minimum(i + 1, k)] * f


def _winter(h, w, size, rng, pal):
    a = _noise(h, w, size, rng)
    b = _noise(h, w, size / 2.5, rng)
    t = 0.75 * a + 0.25 * b
    # equalise so every palette colour actually shows up
    t = np.argsort(np.argsort(t.ravel())).reshape(h, w) / max(1, h * w - 1)
    return _ramp(t.astype(np.float32), pal)


def _outward(arr, size):
    """0 at the heart of the design -> 1 at its outer edge, following the
    overall silhouette (the dots are merged into one envelope first)."""
    a = (arr[..., 3] > 0).astype(np.float32)
    h, w = a.shape
    sig = max(3.0, size / 3)
    env = (cv2.GaussianBlur(a, (0, 0), sig) > 0.12).astype(np.uint8)
    # fill holes (knocked-out lettering) so they don't create false edges
    pad = np.pad(env, 1)
    cv2.floodFill(pad, np.zeros((h + 4, w + 4), np.uint8), (0, 0), 2)
    env = (pad[1:-1, 1:-1] != 2).astype(np.uint8)
    d = cv2.distanceTransform(env, cv2.DIST_L2, 5)
    d = cv2.GaussianBlur(d, (0, 0), sig)
    t = 1.0 - d / max(1e-6, float(d.max()))
    return np.clip(t, 0, 1)


def _winter_dots(arr, size, pal):
    return _ramp(_outward(arr, size).astype(np.float32), pal)


def _poisson(h, w, rmin, rng, existing=(), tries=30, margin=0.0):
    """Dart-throwing blue-noise points (min distance rmin)."""
    cell = rmin / np.sqrt(2)
    pts = list(existing)
    n = int((h + 2 * margin) * (w + 2 * margin) / (rmin * rmin) * 1.6)
    grid = {}
    for p in pts:
        grid.setdefault((int(p[0] // cell), int(p[1] // cell)), []).append(p)
    out = []
    fails = 0
    while fails < tries * 40 and len(out) < n:
        y = rng.uniform(-margin, h + margin); x = rng.uniform(-margin, w + margin)
        gy, gx = int(y // cell), int(x // cell)
        ok = True
        for yy in range(gy - 2, gy + 3):
            for xx in range(gx - 2, gx + 3):
                for q in grid.get((yy, xx), ()):
                    if (q[0] - y) ** 2 + (q[1] - x) ** 2 < rmin * rmin:
                        ok = False; break
                if not ok: break
            if not ok: break
        if ok:
            grid.setdefault((gy, gx), []).append((y, x)); out.append((y, x)); fails = 0
        else:
            fails += 1
    return out


def _wobble(theta, rng, amp):
    """Irregular outline: 1 + a few random harmonics."""
    r = np.ones_like(theta)
    for k in (2, 3, 5):
        r += rng.uniform(0, amp / k) * np.sin(k * theta + rng.uniform(0, 2 * np.pi))
    return r


def _leopard(h, w, size, rng, pal):
    base, centre, spot = pal[0], pal[1], pal[2]
    R = size / 2                                  # rosette radius
    # golden base with soft light/dark drift, like printed fabric
    drift = _noise(h, w, size * 4, rng)[..., None]
    grain = _noise(h, w, max(4, size / 6), rng)[..., None]
    out = base * (0.88 + 0.2 * drift + 0.04 * grain)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    marg = 2 * R
    ros = _poisson(h, w, 2.4 * R, rng, margin=marg)
    black = []  # spot masks painted after every centre, so no centre covers a ring
    for (py, px) in ros:
        Rr = R * rng.uniform(0.8, 1.1)
        y0, y1 = int(max(0, py - 1.6 * Rr)), int(min(h, py + 1.6 * Rr))
        x0, x1 = int(max(0, px - 1.6 * Rr)), int(min(w, px + 1.6 * Rr))
        if y0 >= y1 or x0 >= x1:
            continue
        dy = yy[y0:y1, x0:x1] - py; dx = xx[y0:y1, x0:x1] - px
        sq = rng.uniform(0.8, 1.25)                # slightly oval rosettes
        rot = rng.uniform(0, np.pi)
        cx = dx * np.cos(rot) + dy * np.sin(rot); cy = (-dx * np.sin(rot) + dy * np.cos(rot)) * sq
        rho = np.sqrt(cx * cx + cy * cy); th = np.arctan2(cy, cx)
        sub = out[y0:y1, x0:x1]
        # warm darker centre
        cin = rho < 0.74 * Rr * _wobble(th, rng, 0.18)
        sub[cin] = centre * rng.uniform(0.92, 1.08)
        # 3-6 black curved segments around it (broken ring)
        n = int(rng.integers(3, 7))
        angs = np.sort(rng.uniform(0, 2 * np.pi, n)) if rng.random() < 0.15 else \
            (np.arange(n) * 2 * np.pi / n + rng.uniform(0, 2 * np.pi)) % (2 * np.pi)
        for a in angs:
            half = (np.pi / n) * rng.uniform(0.72, 0.98)
            a = a + rng.uniform(-0.25, 0.25) * np.pi / n
            du = np.angle(np.exp(1j * (th - a))) / half
            r0 = Rr * rng.uniform(0.9, 1.0)
            thick = Rr * rng.uniform(0.22, 0.34)
            dv = (rho - r0 - Rr * 0.08 * du * du) / thick
            wob = 1 + 0.25 * np.sin(du * rng.uniform(2, 5) + rng.uniform(0, 6))
            black.append((y0, y1, x0, x1, (du * du + dv * dv) < wob))
    # small solid spots filling the gaps between rosettes
    small = _poisson(h, w, 0.95 * R, rng, existing=[(y, x) for (y, x) in ros], margin=marg)
    for (py, px) in small:
        near = min(((py - y) ** 2 + (px - x) ** 2 for (y, x) in ros), default=1e9)
        if near < (1.75 * R) ** 2 or rng.random() < 0.35:
            continue
        r = R * rng.uniform(0.15, 0.32)
        y0, y1 = int(max(0, py - 2 * r)), int(min(h, py + 2 * r))
        x0, x1 = int(max(0, px - 2 * r)), int(min(w, px + 2 * r))
        if y0 >= y1 or x0 >= x1:
            continue
        dy = yy[y0:y1, x0:x1] - py; dx = xx[y0:y1, x0:x1] - px
        th = np.arctan2(dy, dx) - rng.uniform(0, np.pi)
        e = rng.uniform(1.0, 1.7)
        rr = np.sqrt((dx / e) ** 2 + dy ** 2)
        black.append((y0, y1, x0, x1, rr < r * _wobble(th, rng, 0.4)))
    for (y0, y1, x0, x1, m) in black:
        out[y0:y1, x0:x1][m] = spot
    return out


def _centre(arr):
    ys, xs = np.nonzero(arr[..., 3] > 0)
    if len(ys) == 0:
        return arr.shape[0] / 2, arr.shape[1] / 2
    return (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2


def _field(style, arr, size, angle, rng):
    """A 0..1 field for the palette-driven pattern styles."""
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = np.deg2rad(angle)
    if style == "stripes":       # soft diagonal bands, gently waving
        u = xx * np.cos(a) + yy * np.sin(a)
        u = u + (_noise(h, w, size * 3, rng) - 0.5) * size * 0.8
        return (u / (size * 2)) % 1.0, True
    if style == "swirl":         # spiral of colour around the design centre
        cy, cx = _centre(arr)
        th = np.arctan2(yy - cy, xx - cx) / (2 * np.pi) + 0.5
        r = np.hypot(yy - cy, xx - cx)
        return (th * 2 + r / (size * 4) + angle / 360) % 1.0, True
    if style == "marble":        # veined marble, domain-warped
        wx = (_noise(h, w, size * 2, rng) - 0.5) * size * 3
        wy = (_noise(h, w, size * 2, rng) - 0.5) * size * 3
        u = (xx + wx) * np.cos(a) + (yy + wy) * np.sin(a)
        return 0.5 + 0.5 * np.sin(u / size * np.pi), False
    if style == "patches":       # hard-edged organic colour patches (camo / patchwork)
        n = 0.7 * _noise(h, w, size * 1.5, rng) + 0.3 * _noise(h, w, size / 2, rng)
        n = np.argsort(np.argsort(n.ravel())).reshape(h, w) / max(1, h * w - 1)
        return n, "steps"
    if style == "rings":         # concentric ripples from the centre
        cy, cx = _centre(arr)
        r = np.hypot(yy - cy, xx - cx) + (_noise(h, w, size * 2, rng) - 0.5) * size
        return (r / (size * 2)) % 1.0, True
    raise ValueError(style)


def _pattern(style, arr, size, angle, rng, pal):
    t, mode = _field(style, arr, size, angle, rng)
    if mode == "steps":
        k = len(pal)
        return pal[np.minimum((t * k).astype(int), k - 1)]
    if mode is True:             # cyclic: run the palette there and back so bands join
        t = 1 - np.abs(2 * t - 1)
    return _ramp(t.astype(np.float32), pal)


def _voronoi(h, w, cell, rng, aniso=True):
    """Nearest jittered-grid seed per pixel: returns (dist/cell scaled by seed
    shape, seed id, second-nearest dist) - vectorised over the 3x3 neighbours."""
    gh, gw = int(h / cell) + 3, int(w / cell) + 3
    jy = rng.uniform(0.1, 0.9, (gh, gw)); jx = rng.uniform(0.1, 0.9, (gh, gw))
    rad = rng.uniform(0.33, 0.47, (gh, gw))
    ang = rng.uniform(0, np.pi, (gh, gw)); elo = rng.uniform(1.0, 1.45, (gh, gw)) if aniso else np.ones((gh, gw))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # organic warp so cells are not grid-like
    wy = (_noise(h, w, cell * 1.3, rng) - 0.5) * cell * 0.7
    wx = (_noise(h, w, cell * 1.3, rng) - 0.5) * cell * 0.7
    py, px = (yy + wy) / cell + 1, (xx + wx) / cell + 1
    iy, ix = np.floor(py).astype(int), np.floor(px).astype(int)
    best = np.full((h, w), np.inf, np.float32); second = best.copy()
    bid = np.zeros((h, w), np.int64)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            cy = np.clip(iy + oy, 0, gh - 1); cx = np.clip(ix + ox, 0, gw - 1)
            dy = py - (cy + jy[cy, cx]); dx = px - (cx + jx[cy, cx])
            c, s_ = np.cos(ang[cy, cx]), np.sin(ang[cy, cx])
            u = (dx * c + dy * s_) / elo[cy, cx]; v = (-dx * s_ + dy * c)
            d = np.sqrt(u * u + v * v) / rad[cy, cx]
            m = d < best
            second = np.where(m, best, np.minimum(second, d))
            bid = np.where(m, cy * gw + cx, bid); best = np.where(m, d, best)
    return best, bid, second


def _smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def _leopard_real(h, w, size, rng, pal):
    """Dense fashion leopard: packed rosettes of thick jagged black, dark rust
    centres with orange flecks, cream-to-orange base with light streaks."""
    cream, tan, orange, rust, black = pal
    d, bid, d2 = _voronoi(h, w, size, rng)
    jag = _noise(h, w, max(3, size / 7), rng) - 0.5         # jagged edges
    brk = _noise(h, w, max(4, size / 2.4), rng)              # breaks in the ring
    lowf = _noise(h, w, size * 6, rng)                       # gentle light/dark drift of the base
    fleck = _noise(h, w, max(3, size / 5), rng)
    ids = np.unique(bid)
    kind = dict(zip(ids, rng.random(len(ids))))
    solid = np.vectorize(lambda i: kind[i] < 0.14)(bid)      # some plain black spots
    r = d + jag * 0.22
    # base: warm tan/orange, lifting to cream highlights in open areas
    near = cv2.GaussianBlur(_smooth(1.8, 1.0, d).astype(np.float32), (0, 0), size / 6)
    light = np.clip(1.6 * (lowf - 0.4), 0, 1)[..., None] * 0.6
    deep = np.clip(0.25 * near + 0.5 * (0.5 - lowf), 0, 1)[..., None]
    out = tan * (1 - deep) + orange * deep
    out = out * (1 - light) + cream * light
    base = out.copy()
    # centres: rust/brown with orange flecks
    f = (fleck > 0.62).astype(np.float32)[..., None]
    cen = rust * (1 - 0.55 * f) + orange * 0.55 * f
    out = np.where((r < 0.64)[..., None], cen, out)
    # chunky black ring broken into 2-4 pieces
    ring = (r >= 0.6) & (r < 1.0) & (brk > 0.42)
    out = np.where(ring[..., None], black, out)
    sol = solid & (r < 0.75)
    out = np.where(sol[..., None], black, out)
    return out, base


def _protect_lettering(arr, rgb, px, under=None):
    """Keep dark pattern (e.g. black leopard spots) away from cut-out lettering:
    within `px` of any enclosed clear shape, dark pixels are repainted from the
    surrounding lighter pattern, so letters keep a readable outline."""
    clear = (arr[..., 3] == 0).astype(np.uint8)

    def enclosed(mask, min_area=30):
        n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
        touch = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
        keep = np.array([i != 0 and i not in touch and stats[i, cv2.CC_STAT_AREA] >= min_area for i in range(n)])
        return keep[lab]

    knock = enclosed(clear)
    # letters that touch the dotted fringe leak to the outside through the tiny
    # gaps between dots: open those gaps shut, find the letters, grow them back
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    opened = cv2.morphologyEx(clear, cv2.MORPH_OPEN, k5)
    big = enclosed(opened, 300).astype(np.uint8)
    big = cv2.dilate(big, k5).astype(bool) & clear.astype(bool)
    knock = (knock | big).astype(np.uint8)
    if not knock.any():
        return rgb
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * px + 1, 2 * px + 1))
    zone = cv2.dilate(knock, k).astype(bool) & ~knock.astype(bool)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    bad = (zone & (lum < 110)).astype(np.uint8)
    if not bad.any():
        return rgb
    # repaint with one flat light colour taken from the pattern itself (its
    # typical light tone), so the letters get a clean outline - no smudging
    ok = lum >= 110
    near = cv2.dilate(zone.astype(np.uint8), k).astype(bool) & ok & (arr[..., 3] > 0)
    pool = rgb[near] if near.sum() > 50 else rgb[ok] if ok.any() else np.full((1, 3), 200, np.float32)
    tone = np.median(pool, axis=0)
    out = rgb.copy()
    m = bad.astype(bool)
    out[m] = under[m] if under is not None else tone  # pattern's own background if known
    return out


@register(
    name="pattern_color",
    summary="Colour the artwork with a pattern (winter blend/outward gradient, stripes, swirl, marble, patches, rings, leopard, a texture image) or a solid shade; alpha kept.",
    params=[
        Param("style", "str", "winter | winter_dots | stripes | swirl | marble | patches | rings | leopard | leopard_real | image | solid", default="winter"),
        Param("size", "float", "Pattern scale in px: blend patch size (winter), edge softness (winter_dots), rosette size (leopard).", default=60.0),
        Param("palette", "str", "Colours '#hex,#hex,...' or a preset: winter, winter_out, aurora, icy_pastel, frost, nordic, berry_frost, pine, leopard, snow_leopard, leopard_real, snow_leopard_real.", default=""),
        Param("color", "color", "Colour for style=solid (e.g. off-white #F3EBDC).", default="#F3EBDC"),
        Param("seed", "int", "Random seed - change for a different layout.", default=1),
        Param("angle", "float", "Direction in degrees for stripes/marble, rotation for swirl.", default=35.0),
        Param("protect", "int", "Clear zone in px around cut-out lettering where dark pattern is not allowed (0 = off; ~5 for leopard, up to 12 for max readability).", default=0),
        Param("texture", "str", "Pattern image for style=image (e.g. a real leopard swatch); --size = scale in %.", default=""),
    ],
)
def pattern_color(arr: np.ndarray, style: str = "winter", size: float = 60.0, palette: str = "",
                  color: str = "#F3EBDC", seed: int = 1, angle: float = 35.0, texture: str = "", protect: int = 0) -> np.ndarray:
    h, w = arr.shape[:2]
    rng = np.random.default_rng(seed)
    size = max(4.0, float(size))
    under = None
    if style == "winter":
        rgb = _winter(h, w, size, rng, _palette(palette, WINTER))
    elif style == "winter_dots":
        rgb = _winter_dots(arr, size, _palette(palette, PRESETS["winter_out"]))
    elif style == "leopard":
        pal = _palette(palette, LEOPARD)
        if len(pal) != 3:
            raise ValueError("leopard palette needs exactly 3 colours: base,centre,spot")
        rgb = _leopard(h, w, size, rng, pal)
    elif style in ("stripes", "swirl", "marble", "patches", "rings"):
        rgb = _pattern(style, arr, size, angle, rng, _palette(palette, PRESETS["aurora"]))
    elif style == "leopard_real":
        pal = _palette(palette, PRESETS["leopard_real"])
        if len(pal) != 5:
            raise ValueError("leopard_real palette needs 5 colours: cream,tan,orange,rust,black")
        rgb, under = _leopard_real(h, w, size, rng, pal)
    elif style == "image":
        if not texture:
            raise ValueError("style=image needs --texture <path to a pattern image>")
        from ..core import load_rgba
        from PIL import Image as _Im
        from ..settings import resolve_texture
        tex = load_rgba(resolve_texture(texture))[..., :3]
        if size != 60.0:  # size = texture scale in % when given
            im = _Im.fromarray(tex, "RGB")
            k = size / 100.0
            tex = np.array(im.resize((max(16, round(im.width * k)), max(16, round(im.height * k))), _Im.LANCZOS))
        th, tw = tex.shape[:2]
        oy, ox = rng.integers(0, th), rng.integers(0, tw)   # seed = where the tile starts
        # mirror-tile (flip every other copy) so tile edges meet without seams
        big = np.pad(tex, ((0, (h // th + 2) * th), (0, (w // tw + 2) * tw), (0, 0)), mode="symmetric")
        rgb = big[oy:oy + h, ox:ox + w].astype(np.float32)
    elif style == "solid":
        rgb = np.empty((h, w, 3), np.float32)
        rgb[:] = parse_hex_color(color)
    else:
        raise ValueError("style must be one of: winter, winter_dots, stripes, swirl, marble, patches, rings, leopard, leopard_real, image, solid")
    if protect > 0:
        rgb = _protect_lettering(arr, rgb.astype(np.float32), int(protect), under)
    return with_rgb(arr, np.clip(np.rint(rgb), 0, 255).astype(np.uint8))
