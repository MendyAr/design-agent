"""Machine-specific paths, kept in one file: settings.json next to dtf.py.

On another computer only settings.json changes. Missing file or key = no
setting, and paths are used exactly as given.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SETTINGS_FILE = ROOT / "settings.json"


def load_settings(path: Path | None = None) -> dict:
    p = Path(path) if path else SETTINGS_FILE
    if not p.is_file():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def get_setting(key: str, default=None):
    return load_settings().get(key, default)


def resolve_texture(name: str) -> str:
    """Return `name` if it is an existing file, else look it up in textures_dir,
    then in the library (a file in library/fabric, or "#ID" / an entry name)."""
    if not name or Path(name).is_file():
        return name
    tdir = get_setting("textures_dir")
    if tdir and (Path(tdir) / name).is_file():
        return str(Path(tdir) / name)
    from . import library

    base = library.library_dir()
    if (base / "fabric" / name).is_file():
        return str(base / "fabric" / name)
    for e in library.load(base):
        if name.lstrip("#") == str(e["id"]) or name.strip() == e["name"]:
            return str(library.path_of(e, base))
    return name
