"""mirror_dashed_bars: rebuild the dashed stitch-lines either side of a centre
logo as perfectly straight geometry and make the two sides exact mirrors.

Layout assumed: [dashed block] [centre art] [dashed block] separated by clear
gaps. The `side` block is measured (line positions, dash length/period, stroke
weight, colour, which line ends are joined by a U-turn), then redrawn as an
ideal serpentine dashed path (horizontal lines, rounded U-turns). The other
side is the horizontal mirror of it about the centre art's mid-line. The
centre art's pixels are carried over untouched.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from ..registry import Param, register

SS = 8  # supersampling factor for the redraw


def _segments(mask_1d: np.ndarray) -> list[tuple[int, int]]:
    d = np.diff(np.r_[0, mask_1d.astype(np.int8), 0])
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0] - 1))


def _groups(alpha: np.ndarray, min_gap: int) -> list[tuple[int, int]]:
    segs = _segments(alpha.max(0) > 8)
    out = [list(segs[0])]
    for a, b in segs[1:]:
        if a - out[-1][1] > min_gap:
            out.append([a, b])
        else:
            out[-1][1] = b
    return [tuple(g) for g in out]


def _line_centres(alpha: np.ndarray, x0: int, x1: int) -> list[float]:
    """y-centres of the horizontal dashed lines, fitted as straight lines."""
    h = alpha.shape[0]
    ys = np.arange(h)
    span = x1 - x0
    win = max(40, span // 10)
    pts = []  # (x, [centres])
    for xs in np.linspace(x0 + span * 0.1, x1 - span * 0.1 - win, 5).astype(int):
        p = alpha[:, xs:xs + win].sum(1)
        m = p > p.max() * 0.15
        cs = []
        for a, b in _segments(m):
            seg = p[a:b + 1]
            cs.append(float((seg * ys[a:b + 1]).sum() / seg.sum()))
        pts.append((xs + win / 2, cs))
    n = len(pts[0][1])
    pts = [p for p in pts if len(p[1]) == n]
    xs = np.array([p[0] for p in pts])
    cs = np.array([p[1] for p in pts])
    return [float(cs[:, k].mean()) for k in range(n)]  # tilt averaged out -> straight


def _joined(alpha: np.ndarray, ys: list[float], x0: int, x1: int, end: str) -> list[bool]:
    """For each adjacent line pair, is there a vertical stroke at this end?"""
    w = 24
    sl = slice(x0, x0 + w) if end == "left" else slice(x1 - w + 1, x1 + 1)
    col = alpha[:, sl].sum(1)
    out = []
    for a, b in zip(ys[:-1], ys[1:]):
        mid = col[int(a) + 8:int(b) - 7]
        out.append(bool(mid.size and mid.max() > 2.5))
    return out


@register(
    name="mirror_dashed_bars",
    summary="Redraw the dashed lines beside a centre logo perfectly straight and make the left side an exact mirror of the right (or vice versa).",
    preserves_alpha=False,
    params=[
        Param("side", "str", "Which dashed block is the master: right | left.", default="right"),
        Param("min_gap", "int", "Min clear gap (px) that separates the blocks from the centre art.", default=40),
        Param("weight", "float", "Dash stroke thickness in px; 0 = measure from the source.", default=0.0),
    ],
)
def mirror_dashed_bars(arr: np.ndarray, side: str = "right", min_gap: int = 40,
                       weight: float = 0.0) -> np.ndarray:
    h, w = arr.shape[:2]
    alpha = arr[..., 3].astype(np.float32) / 255.0
    groups = _groups(arr[..., 3], min_gap)
    if len(groups) != 3:
        raise ValueError(f"expected 3 blocks (dashes | centre | dashes), found {len(groups)}; adjust min_gap")
    (l0, l1), (c0, c1), (r0, r1) = groups
    src0, src1 = (r0, r1) if side == "right" else (l0, l1)

    ys = _line_centres(alpha, src0, src1)
    n = len(ys)
    # dash length / period from the line with a clear row
    mid = alpha[int(ys[0]) - 4:int(ys[0]) + 5, src0 + 40:src1 - 40].max(0) > 0.5
    segs = _segments(mid)
    period = float(np.mean(np.diff([a for a, _ in segs])))
    dash_len = float(np.mean([b - a + 1 for a, b in segs]))
    # stroke weight: ink area of a mid-block window / covered length
    win = alpha[:, src0 + 100:src0 + 100 + int(period * 12)]
    thick = float(win.sum() / (n * win.shape[1] * dash_len / period))
    if weight > 0:
        thick = weight
    # colour of solid ink
    solid = (arr[..., 3] > 230)
    solid[:, :src0] = False
    solid[:, src1 + 1:] = False
    colour = tuple(int(round(v)) for v in arr[..., :3][solid].mean(0))

    # end-cap pattern, expressed for the master block's left and right ends
    j_left = _joined(alpha, ys, src0, src1, "left")
    j_right = _joined(alpha, ys, src0, src1, "right")

    # --- redraw: straight dashed lines + solid rounded U-turns (block-local) ---
    xl = src0 + thick / 2 + 1.0
    xr = src1 - thick / 2 - 1.0
    gap_y = float(np.mean(np.diff(ys)))
    ys_s = [float(np.mean(ys) + (i - (n - 1) / 2) * gap_y) for i in range(n)]  # even spacing
    rad = min(gap_y / 2, 10.0)

    gap = period - dash_len
    cnt = max(1, round(((xr - xl) + gap) / period))
    period_f = ((xr - xl) + gap) / cnt
    dash_f = period_f - gap

    mask = Image.new("L", ((src1 - src0 + 1) * SS, h * SS), 0)
    dr = ImageDraw.Draw(mask)
    lw = int(round(thick * SS))
    r = lw / 2

    def X(x):
        return (x - src0) * SS

    def stroke(points):
        pp = [(X(x), y * SS) for x, y in points]
        dr.line(pp, fill=255, width=lw, joint="curve")
        for (x, y) in (pp[0], pp[-1]):
            dr.ellipse([x - r, y - r, x + r, y + r], fill=255)

    for y in ys_s:
        for k in range(cnt):
            a = xl + k * period_f
            stroke([(a, y), (a + dash_f, y)])

    def uturn(y, yn, right):
        sgn = -1 if right else 1
        xe = xr if right else xl
        pts = [(xe + sgn * rad, y)]
        for t in np.linspace(-np.pi / 2, 0, 20):          # first corner
            pts.append((xe + sgn * rad - sgn * rad * np.cos(t), y + rad + rad * np.sin(t)))
        stroke(pts)
        v = [(xe, y + rad), (xe, yn - rad)]
        stroke(v)
        pts = []
        for t in np.linspace(0, np.pi / 2, 20):           # second corner
            pts.append((xe + sgn * rad - sgn * rad * np.cos(t), yn - rad + rad * np.sin(t)))
        pts.append((xe + sgn * rad, yn))
        stroke(pts)

    for i in range(n - 1):
        if j_right[i]:
            uturn(ys_s[i], ys_s[i + 1], True)
        if j_left[i]:
            uturn(ys_s[i], ys_s[i + 1], False)
    block = np.array(mask.resize((src1 - src0 + 1, h), Image.LANCZOS), dtype=np.float32) / 255.0

    # --- compose ---
    out = np.zeros_like(arr)
    out[:, c0:c1 + 1] = arr[:, c0:c1 + 1]            # centre art untouched
    cx2 = c0 + c1                                     # mirror axis (x -> cx2 - x)
    bw = src1 - src0 + 1
    def put(x_start, blk):
        a8 = np.clip(np.round(blk * 255), 0, 255).astype(np.uint8)
        sl = out[:, x_start:x_start + bw]
        sl[..., 0], sl[..., 1], sl[..., 2] = colour
        sl[..., 3] = np.maximum(sl[..., 3], a8)
    other0 = cx2 - src1
    put(src0, block)
    put(other0, block[:, ::-1])
    return out
