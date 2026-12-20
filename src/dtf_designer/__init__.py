"""DTF Designer — alpha-preserving image operations for direct-to-film printing."""
from __future__ import annotations

from .core import load_rgba, save_rgba
from .registry import all_operations, get, register
from .runner import run_operation
from .workflows import pdf_to_png, underbase_set

__version__ = "1.1.0"
__all__ = [
    "load_rgba",
    "save_rgba",
    "register",
    "get",
    "all_operations",
    "run_operation",
    "pdf_to_png",
    "underbase_set",
    "__version__",
]
