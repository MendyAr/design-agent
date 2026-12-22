"""Machine-specific paths, kept in one file: settings.json next to dtf.py.

On another computer only settings.json changes. Missing file or key = no
setting, and paths are used exactly as given.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SETTINGS_FILE = ROOT / "settings.json"
PROFILE_FILE = ROOT / "learning" / "profile.md"

# Folder layout (inside the project folder unless settings.json says otherwise):
#   temp/            everything temporary; files older than KEEP_DAYS are deleted,
#                    idle jobs are tidied and compressed (storage.py)
#   temp/received/   pictures the user sends
#   temp/<job>/      one request's intermediates, previews, web and video pictures
#   library/         references and finished designs to remember (never cleaned)
#   finished designs ready_dir from settings.json, else the user's Downloads
TEMP_DIR = ROOT / "temp"
RECEIVED_DIR = TEMP_DIR / "received"
LEGACY_ASSETS_DIR = ROOT / "assets"  # older layout; still cleaned by age
KEEP_DAYS = 30


def load_settings(path: Path | None = None) -> dict:
    p = Path(path) if path else SETTINGS_FILE
    if not p.is_file():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def get_setting(key: str, default=None):
    return load_settings().get(key, default)


def downloads_dir() -> Path:
    d = get_setting("downloads_dir")
    return Path(d) if d else Path.home() / "Downloads"


def ready_dir() -> Path:
    """Where finished designs go: ready_dir from settings.json, else Downloads."""
    d = get_setting("ready_dir")
    return Path(d) if d else downloads_dir()


FILM_LINE = re.compile(r"^\W*Max design width on the film \(cm\)\W*(\d+(?:[.,]\d+)?)", re.I | re.M)


def film_max_cm() -> float | None:
    """Widest design this user's film takes: the "Max design width on the film (cm)"
    line of learning/profile.md, or film_max_cm in settings.json (wins, for one PC).
    None = not known. Only used for a hint; it never stops anything."""
    v = get_setting("film_max_cm")
    if v:
        return float(v)
    if PROFILE_FILE.is_file():
        m = FILM_LINE.search(PROFILE_FILE.read_text(encoding="utf-8-sig"))
        if m:
            return float(m.group(1).replace(",", ".")) or None
    return None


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
