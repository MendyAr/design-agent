"""A small self-describing registry of image operations.

Each operation registers with a name, a human description, and a typed list of
parameters. The registry is what makes the toolkit discoverable by a Claude
agent: `dtf.py list` and `dtf.py manifest` are generated straight from it, so an
agent can inspect the available capabilities and their arguments before calling
`dtf.py run`.

Adding a new operation is a two-line change: drop a module in operations/ and
decorate the function with @register(...).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List

import numpy as np

# An operation transforms an RGBA array into a new RGBA array.
OperationFn = Callable[..., np.ndarray]


@dataclass(frozen=True)
class Param:
    """A single, typed parameter of an operation."""

    name: str
    type: str  # "int" | "float" | "str" | "bool" | "color"
    help: str
    default: Any = None
    required: bool = False


@dataclass
class Operation:
    """A registered, self-describing image operation."""

    name: str
    summary: str
    fn: OperationFn
    params: List[Param] = field(default_factory=list)
    preserves_alpha: bool = True
    sets_dpi: bool = False  # op has a `dpi` param that becomes the output's DPI metadata

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "summary": self.summary,
            "preserves_alpha": self.preserves_alpha,
            "params": [
                {
                    "name": p.name,
                    "type": p.type,
                    "help": p.help,
                    "default": p.default,
                    "required": p.required,
                }
                for p in self.params
            ],
        }


_REGISTRY: Dict[str, Operation] = {}


def register(
    name: str,
    summary: str,
    params: List[Param] | None = None,
    preserves_alpha: bool = True,
    sets_dpi: bool = False,
) -> Callable[[OperationFn], OperationFn]:
    """Decorator that adds a function to the global operation registry."""

    def decorator(fn: OperationFn) -> OperationFn:
        if name in _REGISTRY:
            raise ValueError(f"Operation {name!r} is already registered")
        _REGISTRY[name] = Operation(
            name=name,
            summary=summary,
            fn=fn,
            params=params or [],
            preserves_alpha=preserves_alpha,
            sets_dpi=sets_dpi,
        )
        return fn

    return decorator


def get(name: str) -> Operation:
    if name not in _REGISTRY:
        raise KeyError(f"Unknown operation {name!r}. Known: {', '.join(sorted(_REGISTRY))}")
    return _REGISTRY[name]


def all_operations() -> List[Operation]:
    return [_REGISTRY[k] for k in sorted(_REGISTRY)]


def coerce(param: Param, raw: str) -> Any:
    """Convert a raw CLI string into the parameter's declared type."""
    if param.type == "int":
        return int(raw)
    if param.type == "float":
        return float(raw)
    if param.type == "bool":
        return str(raw).lower() in {"1", "true", "yes", "y", "on"}
    # "str" and "color" both arrive as strings; color is parsed inside the op.
    return raw
