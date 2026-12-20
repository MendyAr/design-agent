#!/usr/bin/env python3
"""DTF Designer entry point.

Usage:
  python dtf.py list
  python dtf.py manifest
  python dtf.py run <operation> --input IN.png --output OUT.png [--param value]
"""
import os
import sys

# Make the src/ layout importable without installing the package.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from dtf_designer.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
