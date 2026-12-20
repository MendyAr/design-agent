"""Generate a machine-readable manifest of all operations, for agent discovery."""
from __future__ import annotations

import argparse
import json
from typing import Any, Dict

from .registry import all_operations


def _workflows():
    from .cli import WORKFLOWS  # local import: cli imports this module

    out = []
    for name, (summary, make_parser) in WORKFLOWS.items():
        parser = make_parser()
        out.append({
            "name": name,
            "summary": summary,
            "usage": " ".join(parser.format_usage().split()[1:]).replace("dtf.py", "python dtf.py", 1),
            "options": [
                {"flags": list(a.option_strings) or [a.dest], "help": a.help,
                 "default": a.default if a.default is not argparse.SUPPRESS else None}
                for a in parser._actions if a.dest != "help"
            ],
        })
    return out


def build_manifest() -> Dict[str, Any]:
    return {
        "project": "DTF Designer",
        "description": (
            "Alpha-channel-preserving image operations for DTF (direct-to-film) "
            "printing. Invoke via `python dtf.py run <operation> -i IN -o OUT [--param value]`."
        ),
        "invocation": {
            "list": "python dtf.py list",
            "manifest": "python dtf.py manifest",
            "run": "python dtf.py run <operation> --input IN.png --output OUT.png [--param value ...]",
            "workflow": "python dtf.py <workflow> ... (see workflows[].usage)",
        },
        "operations": [op.to_dict() for op in all_operations()],
        "workflows": _workflows(),
    }


def manifest_json(indent: int = 2) -> str:
    return json.dumps(build_manifest(), indent=indent, ensure_ascii=False)
