"""straighten_stripes: redraw wavy / tilted / unevenly spaced light stripes as
perfectly straight, parallel, horizontal, evenly spaced and evenly thick bars.

How it works
------------
1. Every light run (a stripe cross-section) is measured in a sample of pixel
   columns; its top and bottom edge positions are collected.
2. The stripes are numbered (k = 0, 1, 2 ...) and an ideal grid is laid out:
   stripe k occupies rows ``y0 + k*pitch .. y0 + k*pitch + thickness - 1``
   (integer positions, so every stripe renders identically crisp).
3. A smooth global polynomial describes how far the real stripes are from the
   ideal grid; a small per-edge correction on top of it follows each individual
   stripe edge, so each edge ends up exactly on its ideal line.
4. The picture is resampled column by column along y (Catmull-Rom, alpha
   premultiplied) so that every measured edge lands on its ideal line. Shapes
   cut by the stripes (circle outlines, stripe ends) travel with them.
5. Coloured artwork that sits on top of the stripes (e.g. a bow) is left
   exactly as it is; the straightened stripes simply tuck in behind it.

Needs only numpy.
"""
from __future__ import annotations

import numpy as np

from ..registry import Param, register


# ----------------------------------------------------------------- helpers
def _box_sum(a: np.ndarray, r: int, axis: int) -> np.ndarray:
    """Window sums of radius r along an axis (zero padded)."""
    a = np.moveaxis(a, axis, 0)
    c = np.zeros((a.shape[0] + 1,) + a.shape[1:], dtype=np.float64 if a.dtype.kind == "f" else np.int32)
    np.cumsum(a, axis=0, out=c[1:])
    n = a.shape[0]
    hi = np.minimum(np.arange(n) + r + 1, n)
    lo = np.maximum(np.arange(n) - r, 0)
    out = c[hi] - c[lo]
    return np.moveaxis(out, 0, axis)


def _dilate(m: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return m.copy()
    out = _box_sum(m.astype(np.int32), r, 0) > 0
    return _box_sum(out.astype(np.int32), r, 1) > 0


def _erode(m: np.ndarray, r: int) -> np.ndarray:
    return ~_dilate(~m, r)


def _blur(a: np.ndarray, r: int, passes: int = 3) -> np.ndarray:
    a = a.astype(np.float32)
    for _ in range(passes):
        for ax in (0, 1):
            a = (_box_sum(a, r, ax) / (2 * r + 1)).astype(np.float32)
    return a


def _grow(m: np.ndarray, r: int) -> np.ndarray:
    """Octagonal (close to circular) dilation by r px."""
    out = m.copy()
    for i in range(r):
        if i % 2 == 0:
            out = _dilate(out, 1)
        else:
            c = out.copy()
            c[1:] |= out[:-1]; c[:-1] |= out[1:]; c[:, 1:] |= out[:, :-1]; c[:, :-1] |= out[:, 1:]
            out = c
    return out


def _rect_open(m: np.ndarray, ry: int, rx: int) -> np.ndarray:
    """Morphological opening with a (2ry+1) x (2rx+1) rectangle: keeps only long, thick bars."""
    a = _box_sum(m.astype(np.int32), ry, 0) == (2 * ry + 1)
    a = _box_sum(a.astype(np.int32), rx, 1) == (2 * rx + 1)
    a = _box_sum(a.astype(np.int32), ry, 0) > 0
    return _box_sum(a.astype(np.int32), rx, 1) > 0


def _protect_mask(rgb: np.ndarray, alpha: np.ndarray, margin: int) -> np.ndarray:
    """Coloured artwork on top of the stripes (e.g. a bow) with its outline.

    Coloured pixels with holes/notches (polka dots) filled, grown by `margin`
    px so that the white outline is included, plus the thin dark border just
    outside the outline.
    """
    chroma = rgb.max(2).astype(np.int16) - rgb.min(2).astype(np.int16)
    col = (chroma > 60) & (alpha > 128)
    if col.sum() < 300:
        return np.zeros(col.shape, bool)
    closed = _erode(_dilate(col, 45), 45) | col      # fills holes and notches
    core = _grow(closed, margin)
    dark = (rgb.min(2) < 100) | (alpha <= 128)
    return core | (_grow(closed, margin + 4) & dark)


def _runs(lit: np.ndarray, xs: np.ndarray):
    """(x, start, end_exclusive) of every light vertical run in columns xs."""
    sub = lit[:, xs].T.astype(np.int8)  # (n, H)
    pad = np.zeros((sub.shape[0], 1), np.int8)
    d = np.diff(np.concatenate([pad, sub, pad], axis=1), axis=1)  # (n, H+1)
    ci, a = np.nonzero(d == 1)
    cj, b = np.nonzero(d == -1)
    assert np.array_equal(ci, cj)
    return xs[ci], a, b


def _basis(t: np.ndarray, deg: int) -> np.ndarray:
    return np.stack([t ** i for i in range(deg + 1)], axis=1)


class _Field:
    """f(x, Y) = sum c[i,j] u^i v^j  (u, v normalised x and y)."""

    def __init__(self, W: int, H: int, dx: int, dy: int):
        self.cx, self.sx = (W - 1) / 2, W / 2
        self.cy, self.sy = (H - 1) / 2, H / 2
        self.dx, self.dy = dx, dy
        self.c = np.zeros((dx + 1, dy + 1))

    def _uv(self, x, Y):
        return (np.asarray(x, float) - self.cx) / self.sx, (np.asarray(Y, float) - self.cy) / self.sy

    def fit(self, x, Y, d, ridge: float = 1e-3, keep=None):
        u, v = self._uv(x, Y)
        F = np.stack([u ** i * v ** j for i in range(self.dx + 1) for j in range(self.dy + 1)], 1)
        ok = np.ones(len(d), bool) if keep is None else keep.copy()
        for _ in range(6):
            Fo = F[ok]
            w = np.linalg.solve(Fo.T @ Fo + ridge * np.eye(F.shape[1]), Fo.T @ d[ok])
            r = d - F @ w
            s = 1.4826 * np.median(np.abs(r[ok])) + 1e-6
            ok = np.abs(r) < 3.0 * s + 1.0
        self.c = w.reshape(self.dx + 1, self.dy + 1)
        return ok

    def at_points(self, x, Y):
        u, v = self._uv(x, Y)
        out = np.zeros(np.broadcast(u, v).shape)
        for i in range(self.dx + 1):
            for j in range(self.dy + 1):
                out = out + self.c[i, j] * u ** i * v ** j
        return out

    def grid(self, Ys: np.ndarray, W: int) -> np.ndarray:
        """f on (len(Ys), W): rows = Ys, columns = 0..W-1."""
        u, v = self._uv(np.arange(W), Ys)
        U = _basis(u, self.dx)            # (W, dx+1)
        G = _basis(v, self.dy) @ self.c.T  # (len(Ys), dx+1)
        return G @ U.T


def _resample_rows(arr: np.ndarray, ysrc: np.ndarray) -> np.ndarray:
    """out[Y, x] = arr[ysrc[Y, x], x] with Catmull-Rom along y, alpha premultiplied."""
    H, W, _ = arr.shape
    a = arr[..., 3].astype(np.float32) / 255.0
    ysrc = np.clip(ysrc, 0, H - 1).astype(np.float32)
    i1 = np.floor(ysrc).astype(np.int32)
    t = ysrc - i1
    idx = [np.clip(i1 + m, 0, H - 1) for m in (-1, 0, 1, 2)]
    t2, t3 = t * t, t * t * t
    w0 = 0.5 * (-t3 + 2 * t2 - t)
    w1 = 0.5 * (3 * t3 - 5 * t2 + 2)
    w2 = 0.5 * (-3 * t3 + 4 * t2 + t)
    w3 = 0.5 * (t3 - t2)
    chans = []
    for c in range(4):
        src = arr[..., c].astype(np.float32)
        if c < 3:
            src = src * a
        o = (w0 * np.take_along_axis(src, idx[0], 0) + w1 * np.take_along_axis(src, idx[1], 0)
             + w2 * np.take_along_axis(src, idx[2], 0) + w3 * np.take_along_axis(src, idx[3], 0))
        chans.append(o)
    al = np.clip(chans[3] / 255.0, 0, 1)
    out = np.empty_like(arr)
    safe = np.where(al > 1e-4, al, 1.0)
    for c in range(3):
        out[..., c] = np.clip(np.rint(np.clip(chans[c] / safe, 0, 255)), 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(np.rint(al * 255.0), 0, 255).astype(np.uint8)
    return out


# --------------------------------------------------------------- operation
@register(
    name="straighten_stripes",
    summary="Redraw wavy, tilted or uneven light stripes as perfectly straight, parallel, horizontal, evenly spaced and evenly thick; shapes cut by the stripes and coloured art on top are kept.",
    preserves_alpha=False,
    params=[
        Param("level", "int", "Brightness (0-255) above which a pixel counts as stripe.", default=128),
        Param("pitch", "float", "Ideal distance between stripes in px; 0 = measure from the image.", default=0.0),
        Param("thickness", "float", "Ideal stripe thickness in px; 0 = measure from the image.", default=0.0),
        Param("protect_colour", "bool", "Keep coloured artwork on top of the stripes (e.g. a bow) undistorted.", default=True),
        Param("margin", "int", "Extra px kept undistorted around that coloured artwork (covers its outline).", default=15),
    ],
)
def straighten_stripes(
    arr: np.ndarray,
    level: int = 128,
    pitch: float = 0.0,
    thickness: float = 0.0,
    protect_colour: bool = True,
    margin: int = 15,
) -> np.ndarray:
    H, W, _ = arr.shape
    rgb, alpha = arr[..., :3], arr[..., 3]
    lit = (rgb.min(2) >= level) & (alpha > 128)

    prot = _protect_mask(rgb, alpha, margin) if protect_colour else np.zeros((H, W), bool)

    # ---- 1. measure stripe cross-sections ---------------------------------
    xs_all = np.arange(4, W - 4, 3)
    x, a, b = _runs(lit, xs_all)
    if len(x) == 0:
        raise ValueError("no light stripes found; adjust --level")
    L = (b - a).astype(float)
    mid = ((a + b - 1) // 2)
    touches = prot[a, x] | prot[mid, x] | prot[b - 1, x]
    cnt = np.bincount(L[~touches].astype(int))
    cnt = np.convolve(cnt, np.ones(3), "same")
    cnt[:6] = 0
    T0 = int(np.argmax(cnt))
    tol = max(3.0, 0.12 * T0)
    good = (np.abs(L - T0) <= tol) & ~touches
    if good.sum() < 40:
        raise ValueError("could not find a regular stripe pattern")
    x, a, b, L = x[good], a[good], b[good], L[good]
    T = float(thickness) if thickness > 0 else float(np.round(np.median(L)))
    top = a - 0.5          # edge positions in pixel-centre coordinates
    bot = b - 0.5

    # ---- 2. initial numbering from the column that shows most stripes ------
    order = np.lexsort((a, x))
    x, a, b, top, bot = x[order], a[order], b[order], top[order], bot[order]
    same = x[1:] == x[:-1]
    dts = (top[1:] - top[:-1])[same]
    med = np.median(dts)
    P0 = float(np.mean(dts[(dts > 0.8 * med) & (dts < 1.2 * med)]))
    ux, uc = np.unique(x, return_counts=True)
    xref = ux[np.argmax(uc)]
    tr = top[x == xref]
    kr = np.concatenate([[0], np.cumsum(np.round(np.diff(tr) / P0))])
    A = np.stack([np.ones_like(kr), kr], 1)
    y0g, Pg = np.linalg.lstsq(A, tr, rcond=None)[0]
    k = np.round((top - y0g) / Pg)
    for _ in range(3):
        A = np.stack([np.ones_like(k), k], 1)
        keep = np.abs(top - A @ np.linalg.lstsq(A, top, rcond=None)[0]) < 0.35 * Pg
        y0g, Pg = np.linalg.lstsq(A[keep], top[keep], rcond=None)[0]
        k = np.round((top - y0g) / Pg)

    # ---- 3. ideal grid (integer positions so all stripes look identical) ---
    P = float(pitch) if pitch > 0 else float(np.round(Pg))
    if T >= P:
        raise ValueError("thickness must be smaller than pitch")
    y0 = float(np.round(np.median(top - k * P + 0.5)))  # first-edge row of stripe k = y0 + k*P

    def ideal_top(kk):
        return y0 + kk * P - 0.5

    # ---- 4. global smooth field (refit + renumber a few times) -------------
    fld = _Field(W, H, 5, 3)
    xs2 = np.r_[x, x].astype(float)
    for _ in range(4):
        Yt = ideal_top(k)
        Y = np.r_[Yt, Yt + T]
        yo = np.r_[top, bot]
        ok = fld.fit(xs2, Y, yo - Y)
        # renumber each run to the ideal stripe closest to where the field puts it
        errs = []
        for dk in (-1, 0, 1):
            kk = k + dk
            errs.append(np.abs(top - (ideal_top(kk) + fld.at_points(x, ideal_top(kk)))))
        k = k + (np.argmin(np.stack(errs), axis=0) - 1)
    Yt = ideal_top(k)
    Y = np.r_[Yt, Yt + T]
    yo = np.r_[top, bot]
    okmask = fld.fit(xs2, Y, yo - Y)
    okmask = okmask[: len(x)] & okmask[len(x):]

    # ---- 5. per-edge offsets -------------------------------------------------
    kmin = int(np.floor((-y0 - T) / P)) - 1
    kmax = int(np.ceil((H - y0) / P)) + 1
    ks = np.arange(kmin, kmax + 1)
    knotsY = np.empty(2 * len(ks))
    knotsY[0::2] = ideal_top(ks)
    knotsY[1::2] = ideal_top(ks) + T
    xn = np.arange(W)
    D = np.full((len(knotsY), W), np.nan)            # measured edge offset d_j(x)
    for side, pos in ((0, top), (1, bot)):
        for ik, kk in enumerate(ks):
            sel = (k == kk) & okmask
            n = int(sel.sum())
            if n < 12:
                continue
            xe = x[sel].astype(float)
            Ye = ideal_top(kk) + side * T
            r = pos[sel] - Ye
            lo, hi = xe.min(), xe.max()
            # drop stray samples (dots, outline bits), then follow the edge with
            # binned medians so local bumps are tracked, not just the overall trend
            tn = (xe - lo) / max(hi - lo, 1.0) * 2 - 1
            cf = np.linalg.lstsq(_basis(tn, 3), r, rcond=None)[0]
            ok = np.abs(r - _basis(tn, 3) @ cf) < 10
            if ok.sum() < 8:
                continue
            xe, r = xe[ok], r[ok]
            bw = 18.0
            bi = np.floor((xe - xe.min()) / bw).astype(int)
            cx, cv = [], []
            for bidx in np.unique(bi):
                m_ = bi == bidx
                if m_.sum() >= 2:
                    cx.append(xe[m_].mean())
                    cv.append(np.median(r[m_]))
            if len(cx) < 2:
                cx, cv = [xe.min(), xe.max()], [float(np.median(r))] * 2
            cv = np.asarray(cv)
            if len(cv) >= 3:                                  # light smoothing
                cv = np.r_[cv[0], 0.25 * cv[:-2] + 0.5 * cv[1:-1] + 0.25 * cv[2:], cv[-1]]
            D[2 * ik + side] = np.interp(xn, cx, cv)
    # edges without data follow their neighbours (linear in y, per column)
    for c in range(W):
        v = ~np.isnan(D[:, c])
        D[:, c] = np.interp(knotsY, knotsY[v], D[v, c]) if v.any() else 0.0
    O = knotsY[:, None] + D
    for i in range(1, O.shape[0]):                   # keep knots ordered
        O[i] = np.maximum(O[i], O[i - 1] + 2.0)

    # ---- 6. source row for every output pixel -------------------------------
    rows = np.arange(H, dtype=float)
    ypc = np.empty((H, W), np.float32)
    for c in range(W):
        ypc[:, c] = np.interp(rows, knotsY, O[:, c])
    if prot.any():
        # coloured artwork stays exactly where (and how) it is; a few px of
        # feathering hide the seam to the straightened stripes around it
        w = np.clip(2.0 * _blur(prot.astype(np.float32), 2, 2), 0, 1)
        w = np.maximum(w, prot.astype(np.float32))
        ysrc = (1 - w) * ypc + w * rows[:, None].astype(np.float32)
    else:
        ysrc = ypc
    # far from any stripe there is nothing to align: fade the shift out
    bars = _rect_open(lit & ~prot, max(2, int(T * 0.3)), 60)   # long stripes only
    dens = _blur(bars.astype(np.float32), 40, 3)
    fade = np.clip((dens - 0.01) / 0.06, 0, 1).astype(np.float32)
    ysrc = rows[:, None].astype(np.float32) + (ysrc - rows[:, None].astype(np.float32)) * fade
    return _resample_rows(arr, ysrc)
