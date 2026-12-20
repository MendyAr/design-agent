"""Template for adding a new operation to DTF Designer.

Copy this file, rename it, write the logic into the function body,
fill in the metadata, and add the module to operations/__init__.py's import
list. Keep the two rules of the project:

1. The function takes an (H, W, 4) uint8 RGBA array and returns one.
2. If it does not need to touch transparency, build the result with
   core.with_rgb(arr, new_rgb) and leave preserves_alpha=True (the default).
   If it must rewrite alpha, set preserves_alpha=False so the runner allows it.

This module is NOT imported by operations/__init__.py, so it does not register
anything until you wire it up.
"""
from __future__ import annotations

import numpy as np

from ..core import with_rgb  # noqa: F401  (handy for alpha-preserving ops)
from ..registry import Param, register  # noqa: F401


# @register(
#     name="my_operation",
#     summary="One-line description of what this operation does.",
#     params=[
#         Param("strength", "float", "Example parameter.", default=1.0),
#     ],
# )
def my_operation(arr: np.ndarray, strength: float = 1.0) -> np.ndarray:
    raise NotImplementedError("Write the operation's logic here.")
