"""Numbered contact sheet: several images in one grid, to compare or to let the
user point at one ("number 2"). Transparent areas show on a light checkerboard."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence

from PIL import Image, ImageDraw, ImageFont

Image.MAX_IMAGE_PIXELS = None


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _checker(w: int, h: int, sq: int = 12) -> Image.Image:
    bg = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(bg)
    for y in range(0, h, sq):
        for x in range((y // sq) % 2 * sq, w, sq * 2):
            d.rectangle([x, y, x + sq - 1, y + sq - 1], fill=(222, 222, 222))
    return bg


def contact_sheet(paths: Sequence, out, labels: Optional[List[str]] = None,
                  cell: int = 320, cols: Optional[int] = None, gap: int = 12) -> Path:
    """Write a grid of `paths` to `out` with a big number (or label) on each cell."""
    from .storage import resolve_input

    paths = [Path(p) for p in paths]
    if not paths:
        raise ValueError("sheet: no images")
    n = len(paths)
    cols = cols or min(n, 4 if n > 4 else n)
    rows = (n + cols - 1) // cols
    label_h = max(28, cell // 9)
    W = cols * cell + (cols + 1) * gap
    H = rows * (cell + label_h) + (rows + 1) * gap
    sheet = Image.new("RGB", (W, H), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    font = _font(int(label_h * 0.8))
    for i, p in enumerate(paths):
        r, c = divmod(i, cols)
        x = gap + c * (cell + gap)
        y = gap + r * (cell + label_h + gap)
        tile = _checker(cell, cell)
        try:
            im = Image.open(resolve_input(p))
            im.load()
            im = im.convert("RGBA")
            im.thumbnail((cell, cell))
            tile.paste(im, ((cell - im.width) // 2, (cell - im.height) // 2), im)
        except Exception:  # unreadable file: leave the cell empty but numbered
            ImageDraw.Draw(tile).line([0, 0, cell, cell], fill=(200, 0, 0), width=3)
        sheet.paste(tile, (x, y + label_h))
        text = labels[i] if labels else str(i + 1)
        draw.text((x + 4, y), text, fill=(0, 0, 0), font=font)
        draw.rectangle([x - 1, y + label_h - 1, x + cell, y + label_h + cell], outline=(150, 150, 150))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out
