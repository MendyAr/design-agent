"""Apply a registered operation to a file, with the alpha-preservation guard."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .core import PathLike, assert_alpha_preserved, load_rgba, read_dpi, save_rgba
from .registry import get


def run_operation(name: str, input_path: PathLike, output_path: PathLike, **params: Any) -> Path:
    """Load `input_path`, apply operation `name`, save to `output_path`.

    If the operation declared preserves_alpha=True, its output is checked and a
    RuntimeError is raised if it changed the alpha channel. The input's DPI
    metadata is carried over to the output so print sizing survives.
    """
    op = get(name)
    arr = load_rgba(input_path)
    result = op.fn(arr, **params)
    if op.preserves_alpha:
        assert_alpha_preserved(arr, result)
    dpi = read_dpi(input_path)
    if op.sets_dpi and params.get("dpi"):
        dpi = (float(params["dpi"]),) * 2
    return save_rgba(result, output_path, dpi=dpi)


def coerce_params(name: str, raw_params: Dict[str, str]) -> Dict[str, Any]:
    """Turn raw string params from the CLI into the operation's declared types."""
    from .registry import coerce

    op = get(name)
    by_name = {p.name: p for p in op.params}
    out: Dict[str, Any] = {}
    for key, raw in raw_params.items():
        if key not in by_name:
            raise KeyError(
                f"Operation {name!r} has no parameter {key!r}. "
                f"Valid: {', '.join(by_name) or '(none)'}"
            )
        out[key] = coerce(by_name[key], raw)
    return out
