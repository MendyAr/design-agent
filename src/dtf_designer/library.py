"""Reference library: things the user comes back to, kept in order on this PC.

    library/                       (library_dir in settings.json; default: project/library)
      index.json                   one entry per picture (name, tags, notes, ...)
      fabric/  logo/  character/  design/  inspiration/

Kinds:
  fabric       fabric and pattern swatches (jeans, linen, leopard, camo ...)
  logo         clean brand logos
  character    character pictures in a style the user liked (Mickey, Simba ...)
  design       finished designs this agent made (added by `finish` automatically)
  inspiration  anything else worth keeping as an example

Entries keep a `name` in the user's language, `tags` in any language (add both
Hebrew and English words so either finds it), free `notes`, where it came from
(`source`), how a design was made (`recipe`), whether the user liked it, and
how often it was used. The library folder never goes to GitHub.
"""
from __future__ import annotations

import datetime as _dt
import json
import shutil
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from . import storage
from .settings import ROOT, get_setting

KINDS = ("fabric", "logo", "character", "design", "inspiration")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
_BAD = '<>:"/\\|?*'
_HE_PREFIX = "הבולמשכ"  # one-letter Hebrew prefixes: "הג'ינס" / "בג'ינס" -> "ג'ינס"


def library_dir() -> Path:
    d = get_setting("library_dir")
    return Path(d) if d else ROOT / "library"


def _index_path(base: Optional[Path] = None) -> Path:
    return (base or library_dir()) / "index.json"


def load(base: Optional[Path] = None) -> List[Dict]:
    p = _index_path(base)
    if not p.is_file():
        return []
    return json.loads(p.read_text(encoding="utf-8")).get("entries", [])


def save(entries: List[Dict], base: Optional[Path] = None) -> None:
    p = _index_path(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"entries": entries}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _split_tags(tags) -> List[str]:
    if not tags:
        return []
    if isinstance(tags, str):
        tags = tags.replace("،", ",").split(",")
    return [t.strip() for t in tags if t and t.strip()]


def _safe(name: str) -> str:
    s = "".join(" " if c in _BAD or ord(c) < 32 else c for c in name).strip(" .")
    return " ".join(s.split()) or "picture"


def _today() -> str:
    return _dt.date.today().isoformat()


def add(file, kind: str, name: str, tags=None, notes: str = "", source: str = "",
        recipe: str = "", liked: Optional[bool] = None, base: Optional[Path] = None,
        move: bool = False, final=None, before_dots=None) -> Dict:
    """Copy `file` into library/<kind>/<name>.<ext> (never overwrites) and index it.

    `final` = the full-size file is safe there (a finished design), so the
    library keeps only a small lossless copy to work from. `before_dots` = the
    picture before its halftone step, kept beside it: dots don't survive
    shrinking."""
    if kind not in KINDS:
        raise ValueError(f"library: kind must be one of {', '.join(KINDS)}")
    src = Path(file)
    if not src.is_file():
        raise FileNotFoundError(f"library: file not found: {file}")
    base = base or library_dir()
    folder = base / kind
    folder.mkdir(parents=True, exist_ok=True)
    ext = ".webp" if final else src.suffix.lower()
    target = folder / f"{_safe(name)}{ext}"
    k = 2
    while target.exists():
        target = folder / f"{_safe(name)} {k}{ext}"
        k += 1
    if final:
        storage.write_compact(src, target, storage.MAX_SIDE)
    else:
        (shutil.move if move else shutil.copy2)(str(src), str(target))
    entries = load(base)
    entry = {
        "id": max((e["id"] for e in entries), default=0) + 1,
        "kind": kind,
        "file": target.relative_to(base).as_posix(),
        "name": name.strip(),
        "tags": _split_tags(tags),
        "notes": notes,
        "source": source,
        "recipe": recipe,
        "liked": liked,
        "added": _today(),
        "used": 0,
        "last_used": None,
    }
    if final:
        entry["final"] = str(final)
    if before_dots:
        plain = storage.write_compact(before_dots, target.with_name(f"{target.stem} (before dots).webp"),
                                      storage.MAX_SIDE)
        entry["before_dots"] = plain.relative_to(base).as_posix()
    entries.append(entry)
    save(entries, base)
    return entry


def get(entry_id: int, base: Optional[Path] = None) -> Dict:
    for e in load(base):
        if e["id"] == int(entry_id):
            return e
    raise KeyError(f"library: no entry {entry_id}")


def path_of(entry: Dict, base: Optional[Path] = None) -> Path:
    return (base or library_dir()) / entry["file"]


def update(entry_id: int, base: Optional[Path] = None, add_tags=None, remove_tags=None,
           used: bool = False, **fields) -> Dict:
    """Change fields of one entry (name, tags, notes, source, recipe, liked; None skips
    a field, except liked=None which means "unknown"); add/remove tags;
    used=True counts one more use (today)."""
    entries = load(base)
    for e in entries:
        if e["id"] == int(entry_id):
            for k, v in fields.items():
                if v is None and k != "liked":
                    continue
                if k == "tags":
                    e["tags"] = _split_tags(v)
                elif k in ("name", "notes", "source", "recipe", "liked"):
                    e[k] = v
                else:
                    raise ValueError(f"library: cannot change {k}")
            for t in _split_tags(add_tags):
                if t not in e["tags"]:
                    e["tags"].append(t)
            drop = set(_split_tags(remove_tags))
            e["tags"] = [t for t in e["tags"] if t not in drop]
            if used:
                e["used"] = int(e.get("used") or 0) + 1
                e["last_used"] = _today()
            save(entries, base)
            return e
    raise KeyError(f"library: no entry {entry_id}")


def remove(entry_id: int, base: Optional[Path] = None) -> Dict:
    """Take an entry out of the index and delete its file (library folder only)."""
    base = base or library_dir()
    entries = load(base)
    keep = [e for e in entries if e["id"] != int(entry_id)]
    if len(keep) == len(entries):
        raise KeyError(f"library: no entry {entry_id}")
    gone = next(e for e in entries if e["id"] == int(entry_id))
    for f in (gone["file"], gone.get("before_dots")):
        if f and (base / f).is_file():
            (base / f).unlink()
    save(keep, base)
    return gone


def _norm(s: str) -> str:
    return s.casefold().replace("׳", "'").replace("`", "'").replace("’", "'")


def _variants(word: str) -> List[str]:
    v = [word]
    if len(word) > 2 and word[0] in _HE_PREFIX:
        v.append(word[1:])
    if len(word) > 3 and word[:2] in ("וה", "שה", "בה", "לה", "מה", "כה"):
        v.append(word[2:])
    return v


def score(entry: Dict, words: Iterable[str]) -> float:
    hay = _norm(" ".join([entry.get("name", ""), " ".join(entry.get("tags", [])),
                          entry.get("notes", ""), Path(entry.get("file", "")).stem]))
    s = 0.0
    for w in words:
        if any(v in hay for v in _variants(w)):
            s += 1.0
    if s == 0:
        return 0.0
    if entry.get("liked") is True:
        s += 0.5
    if entry.get("liked") is False:
        s -= 0.5
    s += min(int(entry.get("used") or 0), 10) * 0.05
    return s


def find(query: str = "", kind: Optional[str] = None, n: int = 12,
         base: Optional[Path] = None) -> List[Dict]:
    """Entries matching most words of `query` (any order, Hebrew prefixes ignored),
    best first. Empty query = newest entries of that kind."""
    entries = load(base)
    if kind:
        if kind not in KINDS:
            raise ValueError(f"library: kind must be one of {', '.join(KINDS)}")
        entries = [e for e in entries if e["kind"] == kind]
    words = [_norm(w) for w in query.replace(",", " ").split() if w.strip()]
    if not words:
        return sorted(entries, key=lambda e: e["id"], reverse=True)[:n]
    scored = [(score(e, words), e) for e in entries]
    scored = [x for x in scored if x[0] > 0]
    scored.sort(key=lambda x: (-x[0], -x[1]["id"]))
    return [e for _, e in scored[:n]]


def compact_designs(base: Optional[Path] = None) -> tuple:
    """Shrink full-size copies of finished designs (made before the library kept
    small ones). Only when the full-size file itself is still where it was saved.
    Returns (files, bytes saved)."""
    from PIL import Image
    from .settings import ready_dir

    base = base or library_dir()
    done, saved = {}, 0
    for e in load(base):
        src = base / e["file"]
        if e["kind"] != "design" or src.suffix.lower() != ".png" or not src.is_file():
            continue
        final = Path(e.get("final") or ready_dir() / src.name)
        target = src.with_suffix(".webp")
        if not final.is_file() or target.exists():
            continue
        try:
            with Image.open(src) as a, Image.open(final) as b:
                if a.size != b.size:
                    continue
            storage.write_compact(src, target, storage.MAX_SIDE)
        except (OSError, ValueError, RuntimeError):
            continue
        done[e["id"]] = (src, target, final)
        saved += src.stat().st_size - target.stat().st_size
    if done:
        entries = load(base)  # again: another chat may have added a design meanwhile
        for e in entries:
            if e["id"] in done:
                src, target, final = done[e["id"]]
                e["file"], e["final"] = target.relative_to(base).as_posix(), str(final)
        save(entries, base)  # the index first, so it never points at a deleted file
        for src, _, _ in done.values():
            try:
                src.unlink()
            except OSError:
                pass
    return len(done), saved


def import_folder(folder, kind: str, tags=None, base: Optional[Path] = None) -> List[Dict]:
    """Copy every picture in `folder` (not sub-folders) into the library.
    The file name becomes the entry name; generic names get the tag "to-describe"."""
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f"library: folder not found: {folder}")
    have = {e.get("source") for e in load(base)}
    added = []
    for p in sorted(folder.iterdir()):
        if not p.is_file() or p.suffix.lower() not in IMAGE_EXT or str(p) in have:
            continue
        name = " ".join(p.stem.split())
        generic = (name.lower().startswith(("download", "image", "img", "chatgpt image", "gemini_generated"))
                   or len(name) > 60 or sum(ch.isdigit() for ch in name) > len(name) / 3)
        t = _split_tags(tags) + (["to-describe"] if generic else [])
        added.append(add(p, kind, name[:60], tags=t, source=str(p), base=base))
    return added


def describe(entry: Dict) -> str:
    bits = [f"#{entry['id']}", entry["kind"], entry["name"]]
    if entry.get("tags"):
        bits.append("tags: " + ", ".join(entry["tags"]))
    if entry.get("liked") is True:
        bits.append("liked")
    elif entry.get("liked") is False:
        bits.append("disliked")
    if entry.get("used"):
        bits.append(f"used {entry['used']}x (last {entry.get('last_used')})")
    if entry.get("notes"):
        bits.append("notes: " + entry["notes"])
    if entry.get("recipe"):
        bits.append("recipe: " + entry["recipe"])
    bits.append("file: " + str(path_of(entry)))
    if entry.get("before_dots"):
        bits.append("before the dots: " + str(library_dir() / entry["before_dots"]))
    return "  |  ".join(bits)
