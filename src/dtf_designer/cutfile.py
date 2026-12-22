"""cut-file: a picture in, a file for the laser-cutting program out.

The shape is traced to closed lines at true millimetre size and written as DXF
(R12, plain closed polylines: the oldest and most widely read flavour), and on
request as PLT and SVG. RDWorks puts each colour on its own layer, so red =
cut, blue = engrave.

The file holds lines only. Power, speed, which layer burns how, and starting the
machine stay with the person at the laser.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .core import PathLike
from .storage import resolve_input

MM_PER_PX = 0.1         # tracing grid for normal sizes
MAX_GRID = 6000         # longest side of the tracing grid, px
CHORD_MM = 0.03         # how far a straight piece may stray from the curve
COARSE_MM = 0.35        # source pixels bigger than this give soft outlines
FORMATS = ("dxf", "plt", "svg")
# name -> (DXF colour number, PLT pen, RGB)
LAYERS = {"CUT": (1, 1, (255, 0, 0)), "ENGRAVE": (5, 2, (0, 0, 255))}


class Line(NamedTuple):
    layer: str
    points: np.ndarray  # (n, 2) mm, y down, closed without repeating the first point


# ---------------------------------------------------------------------------
# Picture -> "how much shape is here" field
# ---------------------------------------------------------------------------

def _coverage(image: PathLike, threshold: Optional[int]) -> Tuple[np.ndarray, Optional[float]]:
    """0..255 map whose 127.5 level is the shape's edge, and the picture's DPI."""
    with Image.open(resolve_input(image)) as im:
        dpi = im.info.get("dpi")
        rgba = np.array(ImageOps.exif_transpose(im).convert("RGBA"))
    dpi = float(dpi[0]) if dpi and dpi[0] and dpi[0] > 1 else None
    alpha = rgba[..., 3]
    if (alpha < 128).mean() > 0.005:
        value, level = alpha.astype(np.float32), 127.5 if threshold is None else float(threshold)
    else:
        rgb = rgba[..., :3]
        border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]).astype(np.int16)
        paper = np.median(border, axis=0)
        if (np.abs(border - paper).max(axis=1) <= 40).mean() < 0.6:
            raise ValueError("cut-file: the background is not one plain colour; "
                             "remove the background first and pass the transparent PNG")
        value = np.abs(rgb.astype(np.float32) - paper.astype(np.float32)).max(axis=2)
        if threshold is not None:
            level = float(threshold)
        else:
            shape = (value > 40).astype(np.uint8)
            solid = cv2.erode(shape, np.ones((3, 3), np.uint8))
            pick = value[solid > 0] if solid.any() else value[shape > 0]
            if not pick.size:
                raise ValueError("cut-file: no shape found in the picture")
            level = float(np.percentile(pick, 10)) / 2  # halfway to the faintest solid part
    level = min(max(level, 1.0), 254.0)
    out = np.where(value < level, value / level * 127.5,
                   127.5 + (value - level) / (255.0 - level) * 127.5)
    return out.astype(np.float32), dpi


def _drop_specks(field: np.ndarray, min_px: float) -> Tuple[np.ndarray, int]:
    """Remove loose bits and fill pinholes smaller than `min_px`."""
    dropped = 0
    for inside in (True, False):
        mask = ((field > 127.5) == inside).astype(np.uint8)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8 if inside else 4)
        small = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] < min_px]
        if small:
            bad = np.isin(labels, small)
            # include the soft rim, or the blur would bring the speck back
            bad = cv2.dilate(bad.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
            bad &= np.isin(labels, small) | ((field > 127.5) != inside)
            field = np.where(bad, 0.0 if inside else 255.0, field).astype(np.float32)
            dropped += len(small)
    return field, dropped


def _signed_distance(field: np.ndarray) -> np.ndarray:
    """Distance to the edge in px: positive inside the shape."""
    inside = (field > 127.5).astype(np.uint8)
    return (cv2.distanceTransform(inside, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
            - cv2.distanceTransform(1 - inside, cv2.DIST_L2, cv2.DIST_MASK_PRECISE))


# ---------------------------------------------------------------------------
# Field -> closed lines
# ---------------------------------------------------------------------------

def _sample(field: np.ndarray, pts: np.ndarray) -> np.ndarray:
    out = []
    for part in np.array_split(pts.astype(np.float32), len(pts) // 30000 + 1):  # remap limit
        out.append(cv2.remap(field, part[:, 0][:, None], part[:, 1][:, None], cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_REPLICATE)[:, 0])
    return np.concatenate(out)


def _smooth_closed(pts: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian smoothing along a closed line, sigma in points."""
    if sigma <= 0 or len(pts) < 8:
        return pts
    r = min(int(math.ceil(sigma * 3)), (len(pts) - 1) // 2)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    wrapped = np.concatenate([pts[-r:], pts, pts[:r]])
    return np.stack([np.convolve(wrapped[:, i], k, mode="valid") for i in (0, 1)], axis=1)


def _trace(field: np.ndarray, level: float, mm: float, smooth_mm: float,
           min_area: float, holes: bool = True) -> List[Tuple[np.ndarray, int]]:
    """Closed lines (mm) where `field` crosses `level`, each with its nesting depth."""
    mask = (field > level).astype(np.uint8)
    contours, tree = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE)
    out = []
    for i, c in enumerate(contours):
        depth, parent = 0, tree[0][i][3]
        while parent >= 0:
            depth, parent = depth + 1, tree[0][parent][3]
        if (depth and not holes) or len(c) < 8:
            continue
        p = c[:, 0].astype(np.float64)
        for _ in range(3):  # slide the pixel centres onto the exact edge
            gx = (_sample(field, p + (0.5, 0)) - _sample(field, p - (0.5, 0))).astype(np.float64)
            gy = (_sample(field, p + (0, 0.5)) - _sample(field, p - (0, 0.5))).astype(np.float64)
            g2 = gx * gx + gy * gy
            step = np.where(g2 > 1e-6, (level - _sample(field, p)) / np.maximum(g2, 1e-6), 0)
            move = np.stack([gx * step, gy * step], axis=1)
            p += np.clip(move, -0.7, 0.7)
        p = _smooth_closed(p, smooth_mm / mm / 1.1)  # points are ~1.1 px apart
        p = cv2.approxPolyDP(p.astype(np.float32)[:, None], CHORD_MM / mm, True)[:, 0].astype(np.float64)
        p = (p + 0.5) * mm
        if len(p) >= 3 and area(p) >= min_area:
            out.append((p, depth))
    return out


def area(p: np.ndarray) -> float:
    x, y = p[:, 0], p[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2)


def _inside_first(traced: Sequence[Tuple[np.ndarray, int]]) -> List[np.ndarray]:
    """Holes before the outline around them, so a part never drops before it is done."""
    return [p for p, _ in sorted(traced, key=lambda t: (-t[1], round(t[0][:, 1].min(), 1), t[0][:, 0].min()))]


def _closed_areas(field: np.ndarray, mm: float, smooth_mm: float, min_area: float) -> List[np.ndarray]:
    """Line drawing -> one outline per area closed in by the drawn lines.

    Each area is grown by half the line's thickness, so the cut runs along the
    middle of the drawn line instead of along both of its sides.
    """
    ink = field > 127.5
    n, labels, stats, _ = cv2.connectedComponentsWithStats((~ink).astype(np.uint8), connectivity=4)
    h, w = field.shape
    dist = cv2.distanceTransform(ink.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    ridge = dist[(dist >= cv2.dilate(dist, np.ones((3, 3), np.uint8))) & ink]
    half = float(np.median(ridge)) if ridge.size else 0.0
    out = []
    for i in range(1, n):
        x, y, bw, bh, px = stats[i]
        if x == 0 or y == 0 or x + bw == w or y + bh == h or px * mm * mm < min_area:
            continue  # the paper around the drawing, or a speck
        m = int(half) + 6
        x0, y0, x1, y1 = max(x - m, 0), max(y - m, 0), min(x + bw + m, w), min(y + bh + m, h)
        region = np.where(labels[y0:y1, x0:x1] == i, 255.0, 0.0).astype(np.float32)
        sd = cv2.GaussianBlur(_signed_distance(region), (0, 0), 1.0)
        for p, _ in _trace(sd, -half, mm, smooth_mm, min_area, holes=False):
            out.append(p + (x0 * mm, y0 * mm))
    return out


# ---------------------------------------------------------------------------
# Building the job
# ---------------------------------------------------------------------------

def _bounds(lines: Sequence[np.ndarray]) -> Tuple[float, float, float, float]:
    allp = np.concatenate(lines)
    return (*allp.min(axis=0), *allp.max(axis=0))


def build(image: PathLike, size_cm: Optional[Tuple[float, float]] = None, source: str = "shape",
          offset_mm: float = 0.0, engrave: bool = False, holes: bool = True, mirror: bool = False,
          smooth_mm: Optional[float] = None, min_mm: float = 1.0,
          threshold: Optional[int] = None) -> Tuple[List[Line], Dict]:
    """Trace one design. Returns its lines (mm, top-left at 0,0) and facts about it."""
    if source not in ("shape", "lines"):
        raise ValueError("cut-file: --source must be shape or lines")
    if source == "lines" and (offset_mm or engrave):
        raise ValueError("cut-file: --offset and --engrave work with --source shape only")
    if engrave and offset_mm <= 0:
        raise ValueError("cut-file: --engrave needs --offset above 0 (the cut goes around the engraving)")
    field, dpi = _coverage(image, threshold)
    if mirror:
        field = field[:, ::-1]
    ys, xs = np.nonzero(field > 127.5)
    if not len(xs):
        raise ValueError("cut-file: no shape found in the picture")
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    field = field[max(y0 - 2, 0):y1 + 2, max(x0 - 2, 0):x1 + 2]
    w_px, h_px = int(x1 - x0), int(y1 - y0)

    w_cm, h_cm = (float(v or 0) for v in (size_cm or (0, 0)))
    if w_cm < 0 or h_cm < 0 or not all(map(math.isfinite, (w_cm, h_cm))):
        raise ValueError("cut-file: --size must be positive")
    if w_cm or h_cm:
        # fit inside the box, shape kept
        px_mm, tight = min((cm * 10 / px, axis) for axis, (cm, px) in
                           enumerate(((w_cm, w_px), (h_cm, h_px))) if cm)
    elif dpi:
        px_mm, tight = 25.4 / dpi, 0
    else:
        raise ValueError("cut-file: pass --size W_CM H_CM (0 = set by the other side); "
                         "the picture does not say how big it is")
    want = (w_px, h_px)[tight] * px_mm

    mm = max(MM_PER_PX, max(w_px, h_px) * px_mm / MAX_GRID)
    pad = int(math.ceil((max(offset_mm, 0) + 2) / mm)) + 4
    grid = cv2.resize(field, None, fx=px_mm / mm, fy=px_mm / mm,
                      interpolation=cv2.INTER_AREA if px_mm < mm else cv2.INTER_CUBIC)
    grid = cv2.copyMakeBorder(grid, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    soft = smooth_mm if smooth_mm is not None else max(0.15, 0.9 * px_mm)
    if soft > 0:
        grid = cv2.GaussianBlur(grid, (0, 0), max(soft * 0.8 / mm, 0.5))
    min_area = max(float(min_mm), 0.0) ** 2
    dropped = 0
    if min_area:
        grid, dropped = _drop_specks(grid, min_area / (mm * mm))

    if source == "lines":
        # drawn areas side by side: left to right, top to bottom
        art = _closed_areas(grid, mm, soft, min_area)
        if not art:
            raise ValueError("cut-file: no closed areas in the drawing (are the lines open?); "
                             "try --source shape")
        art.sort(key=lambda p: (round(p[:, 1].min(), 1), p[:, 0].min()))
    else:
        art = _inside_first(_trace(grid, 127.5, mm, soft, min_area, holes))
    if not art:
        raise ValueError("cut-file: nothing left to cut; the shape is smaller than --min-mm")
    ax0, ay0, ax1, ay1 = _bounds(art)
    fix = want / (ax1 - ax0, ay1 - ay0)[tight]  # exact size: smoothing shaves a hair off tips
    if offset_mm or not (w_cm or h_cm) or abs(fix - 1) > 0.03:
        fix = 1.0  # must sit on the print, or smoothing took off whole hairs: keep the scale
    lines: List[Line] = []
    if offset_mm:
        sd = cv2.GaussianBlur(_signed_distance(grid), (0, 0), max(0.15 / mm, 1.0))
        cut = _inside_first(_trace(sd, -offset_mm / mm, mm, soft, min_area, holes and not engrave))
        if not cut:
            raise ValueError("cut-file: nothing left after --offset; use a smaller value")
        if engrave:
            lines += [Line("ENGRAVE", p * fix) for p in art]
        lines += [Line("CUT", p * fix) for p in cut]
    else:
        lines += [Line("CUT", p * fix) for p in art]
    bx0, by0, bx1, by1 = _bounds([ln.points for ln in lines])
    lines = [Line(ln.layer, ln.points - (bx0, by0)) for ln in lines]
    info = {"art_mm": ((ax1 - ax0) * fix, (ay1 - ay0) * fix), "size_mm": (bx1 - bx0, by1 - by0),
            "source_px_mm": px_mm, "dropped": dropped}
    return lines, info


def lay_out(lines: List[Line], copies: int, gap_mm: float,
            sheet_mm: Optional[float]) -> Tuple[List[Line], int]:
    """`copies` of the design in rows, as many per row as fit in `sheet_mm`."""
    if copies < 1:
        raise ValueError("cut-file: --copies must be 1 or more")
    if gap_mm < 0:
        raise ValueError("cut-file: --gap can't be negative")
    _, _, w, h = _bounds([ln.points for ln in lines])
    if copies == 1:
        return list(lines), 1
    if not sheet_mm:
        raise ValueError("cut-file: --copies needs --sheet-width CM (or laser_width_cm in settings.json)")
    per_row = int((sheet_mm + gap_mm + 1e-6) // (w + gap_mm))
    if per_row < 1:
        raise ValueError(f"cut-file: one copy is {w / 10:.1f} cm wide, wider than the "
                         f"{sheet_mm / 10:g} cm sheet")
    out = []
    for i in range(copies):
        row, col = divmod(i, per_row)
        shift = (col * (w + gap_mm), row * (h + gap_mm))
        out += [Line(ln.layer, ln.points + shift) for ln in lines]
    return out, min(per_row, copies)


# ---------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------

def to_dxf(lines: Sequence[Line]) -> str:
    """AutoCAD R12 DXF, millimetres, one closed POLYLINE per line."""
    _, _, w, h = _bounds([ln.points for ln in lines])
    used = [n for n in LAYERS if any(ln.layer == n for ln in lines)]
    g: List[object] = [0, "SECTION", 2, "HEADER", 9, "$ACADVER", 1, "AC1009",
                       9, "$EXTMIN", 10, 0.0, 20, 0.0, 30, 0.0,
                       9, "$EXTMAX", 10, float(w), 20, float(h), 30, 0.0, 0, "ENDSEC",
                       0, "SECTION", 2, "TABLES",
                       0, "TABLE", 2, "LTYPE", 70, 1, 0, "LTYPE", 2, "CONTINUOUS", 70, 0,
                       3, "Solid line", 72, 65, 73, 0, 40, 0.0, 0, "ENDTAB",
                       0, "TABLE", 2, "LAYER", 70, len(used)]
    for n in used:
        g += [0, "LAYER", 2, n, 70, 0, 62, LAYERS[n][0], 6, "CONTINUOUS"]
    g += [0, "ENDTAB", 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES"]
    for ln in lines:
        colour = LAYERS[ln.layer][0]
        g += [0, "POLYLINE", 8, ln.layer, 62, colour, 66, 1, 10, 0.0, 20, 0.0, 30, 0.0, 70, 1]
        for x, y in ln.points:
            g += [0, "VERTEX", 8, ln.layer, 62, colour, 10, float(x), 20, float(h - y), 30, 0.0]
        g += [0, "SEQEND", 8, ln.layer]
    g += [0, "ENDSEC", 0, "EOF"]
    rows = [f"{v:.4f}" if isinstance(v, float) else str(v) for v in g]
    return "\n".join(rows) + "\n"


def to_plt(lines: Sequence[Line]) -> str:
    """HPGL, 40 units per mm (1016 per inch), pen 1 = cut, pen 2 = engrave."""
    h = _bounds([ln.points for ln in lines])[3]
    out, pen = ["IN;PA;"], 0
    for ln in lines:
        p = np.rint(np.column_stack([ln.points[:, 0], h - ln.points[:, 1]]) * 40).astype(int)
        if LAYERS[ln.layer][1] != pen:
            pen = LAYERS[ln.layer][1]
            out.append(f"SP{pen};")
        out.append(f"PU{p[0][0]},{p[0][1]};")
        out.append("PD" + ",".join(f"{x},{y}" for x, y in np.vstack([p[1:], p[:1]])) + ";")
    out.append("PU;SP0;")
    return "\n".join(out) + "\n"


def to_svg(lines: Sequence[Line]) -> str:
    _, _, w, h = _bounds([ln.points for ln in lines])
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.3f}mm" height="{h:.3f}mm" '
           f'viewBox="0 0 {w:.3f} {h:.3f}">']
    for ln in lines:
        d = "M" + " L".join(f"{x:.3f} {y:.3f}" for x, y in ln.points) + " Z"
        out.append(f'<path d="{d}" fill="none" stroke="#{"%02x%02x%02x" % LAYERS[ln.layer][2]}" stroke-width="0.1"/>')
    return "\n".join(out) + "\n</svg>\n"


WRITERS = {"dxf": to_dxf, "plt": to_plt, "svg": to_svg}


def preview_image(lines: Sequence[Line], longest: int = 1600) -> Image.Image:
    """The lines on white, red = cut, blue = engrave."""
    _, _, w, h = _bounds([ln.points for ln in lines])
    s, m = longest / max(w, h), 30
    im = Image.new("RGB", (round(w * s) + 2 * m, round(h * s) + 2 * m), "white")
    draw = ImageDraw.Draw(im)
    for ln in lines:
        pts = [(x * s + m, y * s + m) for x, y in ln.points]
        draw.line(pts + pts[:2], fill=LAYERS[ln.layer][2], width=3, joint="curve")
    return im


def cut_file(image: PathLike, name: str, outdir: Optional[PathLike] = None,
             formats: Sequence[str] = ("dxf",), copies: int = 1, gap_mm: float = 3.0,
             sheet_cm: Optional[float] = None, preview: Optional[PathLike] = None,
             **trace) -> Tuple[List[Path], Dict]:
    """Trace `image` and write `<outdir>/<name>.<format>`. Never overwrites."""
    from .settings import get_setting, ready_dir
    from .workflows import clean_name

    formats = [f.strip().lower().lstrip(".") for f in formats if f.strip()]
    bad = [f for f in formats if f not in FORMATS]
    if bad or not formats:
        raise ValueError(f"cut-file: --format must be from {', '.join(FORMATS)}")
    target_dir = Path(outdir) if outdir else ready_dir()
    if not outdir:
        target_dir.mkdir(parents=True, exist_ok=True)
    if not target_dir.is_dir():
        raise FileNotFoundError(f"cut-file: output folder not found: {target_dir}")
    targets = [target_dir / f"{clean_name(name)}.{f}" for f in dict.fromkeys(formats)]
    for t in targets:
        if t.exists():
            raise ValueError(f"cut-file: name already taken, choose another: {t.name}")

    if sheet_cm is None:
        sheet_cm = get_setting("laser_width_cm")
    sheet_mm = float(sheet_cm) * 10 if sheet_cm else None
    lines, info = build(image, **trace)
    lines, per_row = lay_out(lines, copies, gap_mm, sheet_mm)
    _, _, w, h = _bounds([ln.points for ln in lines])
    info.update(total_mm=(w, h), per_row=per_row, copies=copies, sheet_mm=sheet_mm,
                cut=sum(ln.layer == "CUT" for ln in lines),
                engrave=sum(ln.layer == "ENGRAVE" for ln in lines),
                points=sum(len(ln.points) for ln in lines))
    for t in targets:
        t.write_text(WRITERS[t.suffix[1:]](lines), encoding="ascii", newline="\r\n")
    if preview:
        Path(preview).parent.mkdir(parents=True, exist_ok=True)
        preview_image(lines).save(preview)
    return targets, info
