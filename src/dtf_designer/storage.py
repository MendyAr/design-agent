"""Keep temp/ and the library small without losing anything that cost money.

Every command notes what it wrote and from what in temp/<job>/.steps.jsonl.
`tidy` (run by `clean-work` and after every `finish`) uses those notes, so what
happens to each file is decided by rules here and not by the agent:

    while a job is in use        nothing changes (see IDLE_DAYS)
    print-size files             deleted when they can be made again from the notes
                                 (upscale, outline, halftone ...), else shrunk to
                                 MAX_SIDE
    videos, frames, web pictures, sheets, previews, green-screen pictures that
    were already cut out         deleted
    everything else              kept until the 30-day cleanup, PNG -> lossless WebP
    temp/received                never shrunk, only compressed losslessly
    all of temp/                 at most `temp_max_mb`; oldest files go first

Compressed files need no unpacking: every command that is given x.png reads
x.webp when only that is left (`resolve_input`). A deleted print-size file is
made again with `dtf.py rebuild`.
"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

import numpy as np
from PIL import Image

MAX_SIDE = 2048       # px; enough to edit, recolour or upscale again
IDLE_DAYS = 2         # a job untouched this long is tidied
TEMP_MAX_MB = 1024    # settings.json: temp_max_mb
STEPS_FILE = ".steps.jsonl"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".3gp"}
PACK_EXT = {".png", ".bmp", ".tif", ".tiff"}
SHRINK_EXT = PACK_EXT | {".webp", ".jpg", ".jpeg"}
PACK_MODES = {"1", "L", "LA", "P", "RGB", "RGBA"}  # others would lose depth

# Notes with these names mark files that are free to get again.
PREVIEW_STEPS = {"sheet", "preview", "flatten_bg"}
PICK_STEPS = {"frame", "web"}      # kept only when used directly (not through a crop)
DOTS_STEPS = {"halftone"}          # shrinking blurs the dots: keep the picture before them


# ---------------------------------------------------------------------------
# Finding files
# ---------------------------------------------------------------------------

def resolve_input(path) -> Path:
    """`path`, or its compressed twin (x.png -> x.webp) when only that is left."""
    p = Path(path)
    if p.exists():
        return p
    twin = p.with_suffix(".webp")
    if p.suffix and twin.is_file():
        return twin
    if _notes_for(p).get(_key(p)):
        raise FileNotFoundError(f"{path} was cleaned up to save space; make it again with: rebuild {path}")
    return p


@contextmanager
def as_png(path):
    """The picture as a PNG file (some models refuse WebP); other files unchanged."""
    import tempfile

    p = resolve_input(path)
    if p.suffix.lower() != ".webp":
        yield p
        return
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / f"{p.stem}.png"
        with Image.open(p) as im:
            im.save(out)
        yield out


# ---------------------------------------------------------------------------
# Notes: what was made from what
# ---------------------------------------------------------------------------

def _temp() -> Path:
    from . import settings
    return settings.TEMP_DIR.resolve()


def _name(path) -> str:
    """Path as written in the notes: relative to the project when inside it."""
    p = Path(path).resolve()
    try:
        return p.relative_to(_temp().parent).as_posix()
    except ValueError:
        return p.as_posix()


def _key(path) -> str:
    return os.path.normcase(_name(path))


def _abs(name: str) -> Path:
    return _temp().parent / name  # an absolute name stays absolute


def _unit_of(path) -> Optional[Path]:
    """The folder that is tidied as one: temp/<job>, or temp/web/<query>."""
    try:
        parts = Path(path).resolve().relative_to(_temp()).parts
    except ValueError:
        return None
    if len(parts) < 2 or parts[0] == "received":
        return None
    if parts[0] == "web":
        return _temp() / "web" / parts[1] if len(parts) > 2 else None
    return _temp() / parts[0]


def note(step: str, output, inputs: Iterable = (), **params) -> None:
    """Write down that `step` made `output` from `inputs`. Never fails a design."""
    try:
        unit = _unit_of(output)
        if unit is None:
            return
        row = {"time": time.time(), "step": step, "out": _name(output),
               "in": [_name(i) for i in inputs]}
        if params:
            row["params"] = params
        with (unit / STEPS_FILE).open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except (OSError, TypeError, ValueError) as exc:
        print(f"WARNING  step not noted: {exc}")


def _read_notes(unit: Path) -> Dict[str, Dict]:
    """Latest note of each output in one job."""
    p = unit / STEPS_FILE
    out: Dict[str, Dict] = {}
    if not p.is_file():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
            out[os.path.normcase(row["out"])] = row
        except (ValueError, KeyError):
            continue
    return out


def _notes_for(path) -> Dict[str, Dict]:
    unit = _unit_of(path)
    return _read_notes(unit) if unit else {}


# ---------------------------------------------------------------------------
# One picture: size, compress, shrink
# ---------------------------------------------------------------------------

def _side(p: Path) -> int:
    if p.suffix.lower() not in SHRINK_EXT:
        return 0
    try:
        with Image.open(p) as im:
            return max(im.size)
    except (OSError, ValueError, Image.DecompressionBombError):
        return 0


def _same_picture(a: Image.Image, b: Image.Image) -> bool:
    x, y = np.asarray(a.convert("RGBA")), np.asarray(b.convert("RGBA"))
    if x.shape != y.shape or not np.array_equal(x[..., 3], y[..., 3]):
        return False
    seen = x[..., 3] > 0
    return bool(np.array_equal(x[seen], y[seen]))


def write_compact(src, target, max_side: Optional[int]) -> Path:
    """Write `src` as lossless WebP at `target`, at most `max_side` px (None = as is).
    What was written is read back and compared before it counts."""
    target = Path(target)
    with Image.open(src) as im:
        if im.mode not in PACK_MODES:
            raise ValueError(f"cannot compress a {im.mode} picture without loss")
        alpha = im.mode in ("LA", "RGBA") or "transparency" in im.info
        pic = im.convert("RGBA" if alpha else "RGB")
    if max_side and max(pic.size) > max_side:
        f = max_side / max(pic.size)
        pic = pic.resize((max(1, round(pic.width * f)), max(1, round(pic.height * f))), Image.LANCZOS)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    try:
        pic.save(tmp, "WEBP", lossless=True, quality=50, method=2)
        with Image.open(tmp) as back:
            if not _same_picture(pic, back):
                raise RuntimeError(f"compressed copy differs: {src}")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def _pack(p: Path, max_side: Optional[int]) -> int:
    """Replace one file by its compact form; returns the bytes saved (0 = left alone)."""
    side = _side(p)
    shrink = bool(max_side and side > max_side)
    if not side or not (shrink or p.suffix.lower() in PACK_EXT):
        return 0
    st = p.stat()
    target = p.with_suffix(".webp")
    if target != p and target.exists() and target.stat().st_mtime >= st.st_mtime:
        return 0  # a different, newer picture has that name
    trial = p.with_name(p.name + ".pack.webp")
    try:
        write_compact(p, trial, max_side if shrink else None)
        size = trial.stat().st_size
        if size >= st.st_size:
            return 0
        os.utime(trial, (st.st_atime, st.st_mtime))  # its 30 days keep counting
        os.replace(trial, target)
        if target != p:
            p.unlink()
        return st.st_size - size
    except (OSError, ValueError, RuntimeError):
        return 0  # open in another program, odd file ...: keep it as it is
    finally:
        trial.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Rules for one job
# ---------------------------------------------------------------------------

class _Job:
    """Files and notes of one job, and what may go."""

    def __init__(self, unit: Path, protected: Iterable[Path] = ()):
        self.unit = unit
        self.notes = _read_notes(unit)
        prot = list(protected)
        self.files = [p for p in unit.rglob("*") if p.is_file() and p.name != STEPS_FILE
                      and not any(d in p.resolve().parents for d in prot)]
        self.children: Dict[str, List[Dict]] = {}
        for row in self.notes.values():
            for i in row["in"]:
                self.children.setdefault(os.path.normcase(i), []).append(row)
        self.drop: Set[str] = set()
        self._again: Dict[str, bool] = {}

    def newest(self) -> float:
        return max((p.stat().st_mtime for p in self.files), default=0.0)

    def note_of(self, p: Path) -> Optional[Dict]:
        """The note about this very file; None when something else changed it since."""
        row = self.notes.get(_key(p))
        if row is None and p.suffix.lower() == ".webp":  # packed from x.png ...
            row = next((self.notes[k] for k in (_key(p.with_suffix(e)) for e in PACK_EXT)
                        if k in self.notes), None)
        if row and p.exists() and p.stat().st_mtime > row["time"] + 2:
            return None
        return row

    @staticmethod
    def _left(name: str) -> Optional[Path]:
        p = _abs(name)
        if p.is_file():
            return p
        twin = p.with_suffix(".webp")
        return twin if twin.is_file() else None

    def can_make_again(self, name: str) -> bool:
        """True if the notes lead from this file back to pictures that stay."""
        key = os.path.normcase(name)
        if key not in self._again:
            self._again[key] = False  # guards against a loop
            self._again[key] = self._check(name)
        return self._again[key]

    def _check(self, name: str) -> bool:
        from .registry import all_operations
        p = _abs(name)
        row = self.note_of(p)
        if not row or not row["in"] or not (row["step"] == "upscale" or row["step"] in {o.name for o in all_operations()}):
            return False
        for i in row["in"]:
            left = self._left(i)
            if left and left.stat().st_mtime > row["time"] + 2:
                return False  # the source changed after this was made
            outside = _unit_of(_abs(i)) != self.unit
            stays = left and os.path.normcase(i) not in self.drop and (outside or _side(left) <= MAX_SIDE)
            if not stays and not self.can_make_again(i):
                return False
        return True

    def mark_free_files(self) -> None:
        """Videos, unused frames and web pictures, previews, cut-out green pictures."""
        for p in self.files:
            row = self.note_of(p)
            step = row["step"] if row else ""
            kids = [r for r in self.children.get(os.path.normcase(row["out"]) if row else _key(p), [])
                    if self._left(r["out"])]
            if (p.suffix.lower() in VIDEO_EXT
                    or (step in PREVIEW_STEPS and not kids)
                    or (step in PICK_STEPS and not any(r["step"] not in PREVIEW_STEPS | {"crop"} for r in kids))
                    or any(r["step"] == "green_to_alpha" for r in kids)):
                self.drop.add(_key(p))

    def tidy(self, stats: Dict) -> None:
        self.mark_free_files()
        big = [p for p in self.files if _key(p) not in self.drop and _side(p) > MAX_SIDE]
        self.drop |= {_key(p) for p in [q for q in big if self.can_make_again(_name(q))]}
        for p in self.files:
            if _key(p) in self.drop:
                _delete(p, stats)
            else:
                _count(_pack(p, MAX_SIDE), stats)


def _delete(p: Path, stats: Dict) -> None:
    try:
        size = p.stat().st_size
        p.unlink()
    except OSError:
        return
    stats["deleted"].append(p)
    stats["saved"] += size


def _count(saved: int, stats: Dict) -> None:
    if saved:
        stats["packed"] += 1
        stats["saved"] += saved


def _new_stats() -> Dict:
    return {"deleted": [], "packed": 0, "saved": 0}


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------

def _units() -> List[Path]:
    temp = _temp()
    if not temp.is_dir():
        return []
    dirs = [d for d in temp.iterdir() if d.is_dir() and d.name not in ("received", "web")]
    web = temp / "web"
    return dirs + ([d for d in web.iterdir() if d.is_dir()] if web.is_dir() else [])


def tidy(now: bool = False, job: str = "") -> Dict:
    """Tidy every job untouched for IDLE_DAYS (`now` = all, or only `job`), the
    received pictures, the library's designs, and keep temp/ under its cap."""
    from .workflows import _protected_dirs

    stats = _new_stats()
    temp, protected = _temp(), _protected_dirs()
    limit = time.time() - (0 if now else IDLE_DAYS * 86400)
    if job:
        unit = (temp / job).resolve()
        if _unit_of(unit / "x") != unit or not unit.is_dir():
            raise ValueError(f"clean-work: no job folder {job!r}")
        _Job(unit, protected).tidy(stats)
        return stats
    for unit in _units():
        if any(unit.resolve() == d or d in unit.resolve().parents for d in protected):
            continue
        j = _Job(unit, protected)
        if j.files and j.newest() <= limit:
            j.tidy(stats)
    if temp.is_dir():
        loose = [(p, MAX_SIDE) for p in temp.iterdir() if p.is_file()]
        received = temp / "received"
        loose += [(p, None) for p in received.rglob("*") if p.is_file()] if received.is_dir() else []
        for p, side in loose:
            if p.stat().st_mtime <= limit:
                _count(_pack(p, side), stats)
    from . import library
    n, saved = library.compact_designs()
    stats["packed"] += n
    stats["saved"] += saved
    _keep_under_cap(stats, protected)
    return stats


def _keep_under_cap(stats: Dict, protected: List[Path]) -> None:
    from .settings import get_setting

    temp = _temp()
    if not temp.is_dir():
        return
    cap = float(get_setting("temp_max_mb", TEMP_MAX_MB)) * 1e6
    files = [(p.stat().st_mtime, p.stat().st_size, p) for p in temp.rglob("*") if p.is_file()
             and p.name != STEPS_FILE and not any(d in p.resolve().parents for d in protected)]
    total = sum(s for _, s, _ in files)
    recent = time.time() - IDLE_DAYS * 86400
    for mtime, size, p in sorted(files, key=lambda x: x[0]):
        if total <= cap or mtime > recent:  # work in progress is never cut off
            break
        _delete(p, stats)
        total -= size


def after_crop(frame) -> None:
    """A design was cut out of a video frame: the video itself is not needed any more."""
    unit = _unit_of(frame)
    if unit is None:
        return
    notes = _read_notes(unit)
    if notes.get(_key(frame), {}).get("step") == "frame":
        for row in notes.values():
            if row["step"] == "video":
                _delete(_abs(row["out"]), _new_stats())


def after_finish(image) -> Dict:
    """Right after a design is saved: its print-size working file goes if it can be
    made again, and so do the video frames of a job whose designs were cut out."""
    stats = _new_stats()
    unit = _unit_of(image)
    if unit is None:
        return stats
    j = _Job(unit)
    p = Path(image)
    if p.is_file() and _side(p) > MAX_SIDE and j.can_make_again(_name(p)):
        _delete(p, stats)
    if any(r["step"] == "crop" and any(j.notes.get(os.path.normcase(i), {}).get("step") == "frame"
                                       for i in r["in"]) for r in j.notes.values()):
        j.mark_free_files()
        for f in j.files:
            row = j.note_of(f)
            if _key(f) in j.drop and row and (row["step"] in ("video", "frame")
                                              or (row["step"] == "sheet" and not row["in"])):
                _delete(f, stats)
    return stats


def before_dots(image) -> Optional[Path]:
    """The picture as it was before the halftone step, if `image` went through one."""
    unit = _unit_of(image)
    if unit is None:
        return None
    notes, seen = _read_notes(unit), set()
    name = _name(image)
    while name and os.path.normcase(name) not in seen:
        seen.add(os.path.normcase(name))
        row = notes.get(os.path.normcase(name))
        if not row or not row["in"]:
            return None
        if row["step"] in DOTS_STEPS:
            return _Job._left(row["in"][0])
        name = row["in"][0]
    return None


def rebuild(path) -> List[str]:
    """Make a cleaned-up file again by repeating its noted steps. An upscale in
    the chain is one billed call. Returns the steps that ran."""
    from .runner import run_operation

    p = Path(path)
    if p.is_file():
        return []
    notes = _notes_for(p)
    row = notes.get(_key(p))
    if not row:
        raise FileNotFoundError(f"rebuild: nothing noted about {path}")
    if not row["in"]:
        raise ValueError(f"rebuild: {path} was not made from another picture ({row['step']})")
    done: List[str] = []
    for i in row["in"]:
        if _Job._left(i) is None:
            done += rebuild(_abs(i))
    src = _abs(row["in"][0])
    if row["step"] == "upscale":
        from .workflows import ai_upscale
        ai_upscale(src, p)
    else:
        run_operation(row["step"], src, p, **row.get("params", {}))
    note(row["step"], p, [_abs(i) for i in row["in"]], **row.get("params", {}))
    return done + [f"{row['step']}  ->  {p}"]


def report(stats: Dict) -> str:
    return (f"deleted {len(stats['deleted'])} and compressed {stats['packed']} file(s), "
            f"freed {stats['saved'] / 1e6:.1f} MB")
