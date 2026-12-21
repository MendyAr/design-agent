"""Core image loading, saving and alpha-preservation helpers for DTF Designer.

Every image in this project is handled as an RGBA numpy array of dtype uint8
with shape (H, W, 4). Alpha is treated as sacred: the DTF (direct-to-film)
workflow depends on a clean, untouched transparency channel, so operations
declare up front whether they are allowed to modify alpha at all.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple, Union

import numpy as np
from PIL import Image

PathLike = Union[str, Path]


def load_rgba(path: PathLike) -> np.ndarray:
    """Load an image from disk as an (H, W, 4) uint8 RGBA array.

    Any input mode (RGB, L, P, LA, ...) is converted to RGBA so downstream
    operations can assume a 4-channel array.
    """
    from .storage import resolve_input

    with Image.open(resolve_input(path)) as im:
        arr = np.array(im.convert("RGBA"))
    if arr.dtype != np.uint8:
        arr = arr.astype(np.uint8)
    return arr


def read_dpi(path: PathLike) -> Optional[Tuple[float, float]]:
    """Return the (x, y) DPI stored in an image's metadata, or None."""
    from .storage import resolve_input

    with Image.open(resolve_input(path)) as im:
        dpi = im.info.get("dpi")
    return tuple(float(v) for v in dpi) if dpi else None  # type: ignore[return-value]


def save_rgba(
    arr: np.ndarray,
    path: PathLike,
    dpi: Optional[Tuple[float, float]] = None,
    optimize: bool = False,
) -> Path:
    """Save an (H, W, 4) uint8 RGBA array to disk as a PNG.

    The parent directory is created if it does not exist. `dpi` embeds print
    resolution metadata (DTF RIPs read it to size the print).
    """
    arr = _validate_rgba(arr)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    kwargs = {"optimize": optimize}
    if dpi:
        kwargs["dpi"] = tuple(dpi)
    Image.fromarray(arr, "RGBA").save(out, **kwargs)
    return out


def pad(arr: np.ndarray, n: int) -> np.ndarray:
    """Surround an RGBA array with an `n`-pixel fully transparent border."""
    if n <= 0:
        return arr
    h, w = arr.shape[:2]
    out = np.zeros((h + 2 * n, w + 2 * n, 4), dtype=np.uint8)
    out[n : n + h, n : n + w] = arr
    return out


def paint_mask(shape: Tuple[int, int], mask: np.ndarray, color: Tuple[int, int, int]) -> np.ndarray:
    """New RGBA array: transparent everywhere, opaque `color` where mask is True."""
    out = np.zeros((shape[0], shape[1], 4), dtype=np.uint8)
    out[mask, :3] = color
    out[mask, 3] = 255
    return out


def _validate_rgba(arr: np.ndarray) -> np.ndarray:
    """Ensure the array is a well-formed uint8 RGBA image."""
    if arr.ndim != 3 or arr.shape[2] != 4:
        raise ValueError(f"Expected an (H, W, 4) RGBA array, got shape {arr.shape!r}")
    if arr.dtype != np.uint8:
        arr = np.clip(arr, 0, 255).astype(np.uint8)
    return arr


def split(arr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (rgb, alpha) views of an RGBA array."""
    return arr[..., :3], arr[..., 3]


def with_rgb(arr: np.ndarray, rgb: np.ndarray) -> np.ndarray:
    """Return a new RGBA array with the given RGB and the original alpha kept.

    This is the canonical way an alpha-preserving operation should build its
    result: touch only the colour channels, never the transparency.
    """
    out = arr.copy()
    out[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    return out


def assert_alpha_preserved(before: np.ndarray, after: np.ndarray) -> None:
    """Raise if the alpha channel changed between two RGBA arrays.

    Used by the runner to guarantee alpha-preserving operations kept their
    promise.
    """
    if not np.array_equal(before[..., 3], after[..., 3]):
        raise RuntimeError("Operation modified the alpha channel but promised not to")


def luminance(rgb: np.ndarray) -> np.ndarray:
    """Perceptual (Rec. 601) luminance of an RGB array, as float32 in [0, 255]."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    return (0.299 * r + 0.587 * g + 0.114 * b).astype(np.float32)


def parse_hex_color(value: str) -> tuple[int, int, int]:
    """Parse '#RRGGBB' or 'RRGGBB' (also 3-digit shorthand) into an (r, g, b) tuple."""
    s = value.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError(f"Invalid hex color: {value!r}")
    return tuple(int(s[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
