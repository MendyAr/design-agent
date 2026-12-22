"""Multi-step workflows built on top of the single-image operations.

Operations map one RGBA image to one RGBA image. Workflows are the things that
don't fit that shape:

  * pdf_to_png      — PDF in, one or two print-ready PNGs out (old `pdf2png.py`)
  * underbase_set   — one RGBA PNG in, five white-underbase variants out
                      (old `alpha_split.py`)

Both are exposed as CLI subcommands (`dtf.py pdf2png`, `dtf.py underbase`).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from .core import PathLike, load_rgba, pad, read_dpi, save_rgba
from .registry import get

Image.MAX_IMAGE_PIXELS = None

CM_PER_INCH = 2.54
SUPERSAMPLE_DPI = 1200  # render vector art here, then downsample
POPPLER_TOOLS = ("pdftocairo", "pdfimages", "pdfinfo")


def _op(name: str, arr: np.ndarray, **params) -> np.ndarray:
    return get(name).fn(arr, **params)


# ---------------------------------------------------------------------------
# PDF -> PNG
# ---------------------------------------------------------------------------

def _require_poppler() -> None:
    missing = [t for t in POPPLER_TOOLS if shutil.which(t) is None]
    if missing:
        raise RuntimeError(
            f"poppler tools not found on PATH: {', '.join(missing)}. "
            "Windows: install poppler and add its bin folder to PATH; "
            "Linux/WSL: apt install poppler-utils."
        )


def _run(cmd: Sequence[str]) -> str:
    return subprocess.run(list(cmd), check=True, capture_output=True, text=True).stdout


def probe(pdf: PathLike) -> Tuple[bool, Optional[int], Optional[int]]:
    """Return (is_vector, native_width, native_height) for a single-page PDF."""
    listing = _run(["pdfimages", "-list", str(pdf)]).strip().splitlines()
    rows = [line for line in listing[2:] if line.strip()]
    if not rows:
        return True, None, None
    best = (0, None, None)  # largest embedded image decides native resolution
    for row in rows:
        parts = row.split()
        try:
            w, h = int(parts[3]), int(parts[4])
        except (IndexError, ValueError):
            continue
        if w * h > best[0]:
            best = (w * h, w, h)
    return False, best[1], best[2]


def render_vector(pdf: PathLike, workdir: str, dpi: int = SUPERSAMPLE_DPI) -> np.ndarray:
    prefix = os.path.join(workdir, "page")
    _run(["pdftocairo", "-png", "-r", str(dpi), "-transp", "-singlefile", str(pdf), prefix])
    return load_rgba(prefix + ".png")


def extract_raster(pdf: PathLike, workdir: str) -> np.ndarray:
    prefix = os.path.join(workdir, "raw")
    _run(["pdfimages", "-png", str(pdf), prefix])
    files = sorted(f for f in os.listdir(workdir) if f.startswith("raw") and f.endswith(".png"))
    if not files:
        raise RuntimeError("no embedded image could be extracted")
    biggest = max(files, key=lambda f: os.path.getsize(os.path.join(workdir, f)))
    return load_rgba(os.path.join(workdir, biggest))


def _resize(arr: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
    return np.array(Image.fromarray(arr, "RGBA").resize(size, Image.LANCZOS))


def pdf_to_png(
    pdf: PathLike,
    outdir: PathLike = "temp",
    dpi: int = 300,
    print_size: Optional[Tuple[float, float]] = None,
    transparent: bool = False,
    padding: int = 5,
    strip_white: bool = False,
    log=print,
) -> List[Path]:
    """Convert a design PDF into print-ready PNG(s). Returns the written paths.

    Vector PDFs are rendered at SUPERSAMPLE_DPI and Lanczos-downsampled; raster
    PDFs have their embedded image extracted losslessly at native resolution
    (re-rendering above that only interpolates) and their white background
    knocked out with `white_to_alpha`.
    """
    _require_poppler()
    pdf = Path(pdf)
    if not pdf.is_file():
        raise FileNotFoundError(f"no such file: {pdf}")
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"\s+", "_", pdf.stem)
    workdir = tempfile.mkdtemp(prefix="dtf_pdf_")
    try:
        is_vector, nw, nh = probe(pdf)
        if is_vector:
            log(f"[{stem}] vector PDF - rendering at {SUPERSAMPLE_DPI} DPI")
            art = render_vector(pdf, workdir)
        else:
            log(f"[{stem}] raster PDF - extracting native {nw}x{nh} image")
            art = _op("white_to_alpha", extract_raster(pdf, workdir))

        if strip_white:
            before = int((art[..., 3] > 0).sum())
            art = _op("strip_white", art)
            log(f"[{stem}] stripped {before - int((art[..., 3] > 0).sum())} near-white px (watermark)")

        # padding=0: this is an internal tight crop used to measure the
        # artwork's true bounding box for print-size scaling below; the
        # operation's own default padding (for direct `run autocrop` calls)
        # is intentionally not applied here. Final padding is added via the
        # `padding` workflow option further down.
        art = _op("autocrop", art, padding=0)
        h, w = art.shape[:2]
        log(f"[{stem}] artwork bbox: {w}x{h}")

        canvas_px = None
        if print_size:
            cw = round(print_size[0] / CM_PER_INCH * dpi)
            ch = round(print_size[1] / CM_PER_INCH * dpi)
            scale = min(cw / w, ch / h)
            art = _resize(art, (round(w * scale), round(h * scale)))
            h, w = art.shape[:2]
            canvas_px = (cw, ch)
            log(f"[{stem}] scaled to {w}x{h} for {print_size[0]:g}x{print_size[1]:g} cm @ {dpi} DPI")

        written: List[Path] = []
        if transparent:
            path = save_rgba(pad(art, padding), outdir / f"{stem}_transparent.png",
                             dpi=(dpi, dpi), optimize=True)
            written.append(path)

        if canvas_px:  # full print canvas, artwork centred on white
            cw, ch = canvas_px
            page = Image.new("RGB", (cw, ch), (255, 255, 255))
            art_im = Image.fromarray(art, "RGBA")
            page.paste(art_im, ((cw - w) // 2, (ch - h) // 2), art_im)
            path = outdir / f"{stem}_{print_size[0]:g}x{print_size[1]:g}cm_{dpi}dpi.png"
            page.save(path, optimize=True, dpi=(dpi, dpi))
            written.append(path)
        elif not transparent:
            art_im = Image.fromarray(art, "RGBA")
            flat = Image.new("RGB", art_im.size, (255, 255, 255))
            flat.paste(art_im, mask=art_im.split()[3])
            path = outdir / f"{stem}.png"
            flat.save(path, optimize=True, dpi=(dpi, dpi))
            written.append(path)

        for path in written:
            with Image.open(path) as im:
                log(f"  -> {path.name}  {im.size[0]}x{im.size[1]}")
        return written
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Underbase variants
# ---------------------------------------------------------------------------

def underbase_variants(arr: np.ndarray, cutoff: int = 128, radius: int = 2) -> dict:
    """All five white-underbase variants of an RGBA image, keyed by suffix."""
    return {
        "opaque": _op("alpha_mask", arr, mode="opaque"),
        "reluctant": _op("alpha_mask", arr, mode="any"),
        "partial": _op("alpha_mask", arr, mode="partial", cutoff=cutoff),
        "surrounded": _op("surrounded", arr, radius=radius),
        "white": _op("recolor", arr, color="#FFFFFF"),
    }


def underbase_set(
    image: PathLike,
    outdir: PathLike = "temp",
    cutoff: int = 128,
    radius: int = 2,
    log=print,
) -> List[Path]:
    """Write <stem>_{opaque,reluctant,partial,surrounded,white}.png next to each other."""
    image = Path(image)
    arr = load_rgba(image)
    dpi = read_dpi(image)
    total = arr.shape[0] * arr.shape[1]
    written = []
    for name, out in underbase_variants(arr, cutoff, radius).items():
        path = save_rgba(out, Path(outdir) / f"{image.stem}_{name}.png", dpi=dpi)
        n = int((out[..., 3] == 255).sum())
        log(f"{name:10s} {n:>8d} opaque px ({n / total * 100:5.2f}%) -> {path}")
        written.append(path)
    return written


# ---------------------------------------------------------------------------
# Final touch: crop to the design with a 1 px margin, save under a simple name
# ---------------------------------------------------------------------------

_BAD_NAME_CHARS = '<>:"/\\|?*'


def clean_name(name: str) -> str:
    """Make `name` safe as a Windows file name (keeps Hebrew), without .png."""
    stem = name.strip()
    if stem.lower().endswith(".png"):
        stem = stem[:-4]
    stem = "".join(" " if c in _BAD_NAME_CHARS or ord(c) < 32 else c for c in stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    if not stem:
        raise ValueError("finish: the file name is empty")
    return stem


def measure_margins(arr: np.ndarray, alpha_threshold: int = 10) -> Tuple[int, int, int, int]:
    """(top, bottom, left, right) empty rows/cols around pixels with alpha > threshold."""
    filled = arr[..., 3] > alpha_threshold
    if not filled.any():
        raise ValueError("finish: the image is fully transparent")
    rows = np.where(filled.any(axis=1))[0]
    cols = np.where(filled.any(axis=0))[0]
    h, w = filled.shape
    return int(rows[0]), int(h - 1 - rows[-1]), int(cols[0]), int(w - 1 - cols[-1])


# Finished designs go to settings.json "ready_dir" (chosen at setup); without
# it, to the user's Downloads folder (settings.ready_dir()).


def finish(
    image: PathLike,
    name: str,
    outdir: Optional[PathLike] = None,
    padding: int = 1,
    alpha_threshold: int = 10,
    preview: Optional[PathLike] = None,
    preview_color: str = "#000000",
    size_cm: Optional[Tuple[float, float]] = None,
    dpi: int = 300,
    grow_only: bool = False,
    film_check: bool = True,
) -> Path:
    """Crop to the design + `padding` px, save as `<outdir>/<name>.png`.

    `size_cm` = (width, height) in cm: after cropping, the design is scaled to
    fit inside that box at `dpi` (aspect kept; 0 for one side = set by the
    other), then the margin is added. `grow_only` = only enlarge to that box,
    never shrink a design that is already bigger. Without it the pixels are kept and the
    file is tagged `dpi`. Never overwrites: if the name is taken it raises, so
    the caller picks a different name. The margins are measured again after
    saving. If both sides are wider than the user's film takes
    (settings.film_max_cm), it raises before saving; `film_check=False` skips
    that, for designs not printed on the film.
    """
    from .settings import film_max_cm, ready_dir

    target_dir = Path(outdir) if outdir else ready_dir()
    if not outdir:
        target_dir.mkdir(parents=True, exist_ok=True)
    if not target_dir.is_dir():
        raise FileNotFoundError(f"finish: output folder not found: {target_dir}")
    target = target_dir / f"{clean_name(name)}.png"
    if target.exists():
        raise ValueError(f"finish: name already taken, choose another: {target.name}")

    arr = load_rgba(image)
    tight = _op("autocrop", arr, alpha_threshold=alpha_threshold, padding=0)
    if size_cm:
        w_cm, h_cm = (float(v or 0) for v in size_cm)
        if w_cm <= 0 and h_cm <= 0:
            raise ValueError("finish: --size needs a width or a height above 0")
        h, w = tight.shape[:2]
        if w_cm <= 0:
            w_cm = h_cm * w / h
        if h_cm <= 0:
            h_cm = w_cm * h / w
        box_w, box_h = w_cm / 2.54 * dpi, h_cm / 2.54 * dpi
        if not (grow_only and min(box_w / w, box_h / h) <= 1):
            tight = _op("print_resize", tight, width_cm=w_cm, height_cm=h_cm, dpi=dpi, pad=False)
        # resampling can leave faint edge pixels: crop again to the design
        tight = _op("autocrop", tight, alpha_threshold=alpha_threshold, padding=0)
    limit = film_max_cm() if film_check else None
    h_cm, w_cm = (n / dpi * 2.54 for n in tight.shape[:2])
    if limit and min(w_cm, h_cm) > limit + 0.05:  # 0.05 cm: rounding to whole pixels
        fit = f"--size {limit:g} 0" if w_cm <= h_cm else f"--size 0 {limit:g}"
        raise ValueError(f"finish: {w_cm:.1f} x {h_cm:.1f} cm does not fit the film: one side must be at most "
                         f"{limit:g} cm. Not saved. Largest that fits: {fit}")
    out = pad(tight, padding)
    save_rgba(out, target, dpi=(dpi, dpi))

    margins = measure_margins(load_rgba(target), alpha_threshold)
    if any(m != padding for m in margins):
        raise RuntimeError(f"finish: margins {margins} are not {padding} px: {target}")
    if preview:
        flat = _op("flatten_bg", out, color=preview_color)
        save_rgba(flat, preview)
    return target


# ---------------------------------------------------------------------------
# AI upscale that keeps transparency
# ---------------------------------------------------------------------------

UPSCALE_ENDPOINT = "fal-ai/recraft/upscale/crisp"


def bleed_colors(arr: np.ndarray, alpha_threshold: int = 128, steps: int = 64) -> np.ndarray:
    """Spread edge colours into transparent pixels (alpha kept) so an upscaler
    that ignores alpha doesn't pull dark/odd background into the edges."""
    import cv2

    out = arr.copy()
    known = arr[..., 3] > alpha_threshold
    if known.all() or not known.any():
        return out
    rgb = out[..., :3].astype(np.float32)
    k = np.ones((3, 3), np.uint8)
    for _ in range(steps):
        if known.all():
            break
        w = known.astype(np.float32)
        s = cv2.blur(rgb * w[..., None], (3, 3))
        c = cv2.blur(w, (3, 3))
        grow = (cv2.dilate(known.astype(np.uint8), k) > 0) & ~known
        rgb[grow] = s[grow] / np.maximum(c[grow][:, None], 1e-6)
        known = known | grow
    rgb[~known] = rgb[known].mean(axis=0)
    out[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    return out


def ai_upscale(image: PathLike, output: PathLike, endpoint: str = UPSCALE_ENDPOINT,
               track: Optional[dict] = None) -> Path:
    """Upscale with fal (one billed call) and put the transparency back.

    The upscaler returns RGB only, so the source alpha is resized to the new
    size and re-applied. Transparent areas get edge colours first (no halo).
    """
    from . import fal_api

    src = load_rgba(image)
    has_alpha = (src[..., 3] < 255).any()
    with tempfile.TemporaryDirectory() as tmp:
        send = Path(tmp) / "in.png"
        save_rgba(bleed_colors(src) if has_alpha else src, send)
        from . import costs
        result = fal_api.run_model(endpoint, {}, {"image_url": str(send)},
                                   job=costs.job_of(output), track=track)
        files = fal_api.download_results(result, tmp, "up")
        if not files:
            raise RuntimeError(f"upscale: no image in the result of {endpoint}")
        up = np.asarray(Image.open(files[0]).convert("RGBA")).copy()
    if has_alpha:
        h, w = up.shape[:2]
        a = Image.fromarray(src[..., 3]).resize((w, h), Image.LANCZOS)
        up[..., 3] = np.asarray(a)
    return save_rgba(up, output)


# ---------------------------------------------------------------------------
# Housekeeping: intermediates folder
# ---------------------------------------------------------------------------

def _protected_dirs() -> List[Path]:
    """Folders that age-cleaning must never touch, even if set inside temp/."""
    from . import library
    from .settings import TEMP_DIR, ready_dir

    # A folder that holds temp/ itself (project kept inside Downloads) says
    # nothing about the files in temp/, else nothing would ever be cleaned.
    return [d for d in (library.library_dir().resolve(), ready_dir().resolve())
            if d not in TEMP_DIR.resolve().parents]


def clean_work(days: Optional[float] = None, work_dir: Optional[PathLike] = None,
               job: Optional[str] = None) -> List[Path]:
    """Delete temporary files: everything under temp/ (pictures received in
    temp/received, each request's temp/<job>/) older than `days` (default
    KEEP_DAYS = 30), or, with `job`, the whole temp/<job>/ folder now. The
    older layout's assets/ folder is cleaned by age too. The finished-designs
    folder and the library are never touched."""
    import shutil
    import time
    from .settings import KEEP_DAYS, LEGACY_ASSETS_DIR, TEMP_DIR

    if job:
        base = Path(work_dir) if work_dir else TEMP_DIR
        target = (base / job).resolve()
        if (target.parent != base.resolve() or not job.strip(" ./\\")
                or target.name == "received"):
            raise ValueError(f"clean-work: bad job name {job!r}")
        if not target.is_dir():
            return []
        files = [p for p in target.rglob("*") if p.is_file()]
        shutil.rmtree(target)
        return files
    days = KEEP_DAYS if days is None else days
    bases = [Path(work_dir)] if work_dir else [TEMP_DIR, LEGACY_ASSETS_DIR]
    protected = _protected_dirs()

    def is_protected(p: Path) -> bool:
        rp = p.resolve()
        return any(rp == d or d in rp.parents for d in protected)

    cutoff = time.time() - days * 86400
    removed = []
    for base in bases:
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.is_file() and p.stat().st_mtime < cutoff and not is_protected(p):
                p.unlink()
                removed.append(p)
        keep = {base.resolve(), (base / "received").resolve()}
        for d in sorted((d for d in base.rglob("*") if d.is_dir()), reverse=True):
            if d.resolve() not in keep and not is_protected(d) and not any(d.iterdir()):
                d.rmdir()
    return removed
