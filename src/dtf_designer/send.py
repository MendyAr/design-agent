r"""Send finished designs to another computer on the same local network.

settings.json names the computers, each with the folder designs go to:

    "computers": {"new": "\\\\NEW-PC\\Downloads"}

The folder is an ordinary Windows shared folder. A design is first put in
outbox/<computer>/ on this PC and leaves it only once it is complete on the
other side, so a computer that is switched off never loses one: what waits is
sent by the next `finish`, `clean-work` or `send`.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional

from . import settings

OUTBOX_DIR = settings.ROOT / "outbox"
_BAD = '<>:"/\\|?*'


class Sent(NamedTuple):
    file: str
    computer: str
    path: Optional[Path]  # where it arrived; None = still waiting
    reason: str = ""


def computers() -> Dict[str, Path]:
    return {k: Path(v) for k, v in (settings.get_setting("computers") or {}).items()}


def folder_of(name: str) -> Path:
    known = computers()
    if name not in known:
        raise ValueError(f"unknown computer {name!r}. Known: {', '.join(known) or 'none'} "
                         "(add one with: send --set NAME FOLDER)")
    return known[name]


def outbox(name: str) -> Path:
    folder_of(name)
    d = OUTBOX_DIR / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def problem(folder: Path) -> str:
    """Why `folder` can't be used now ("" = it can be opened)."""
    try:
        os.listdir(folder)
        return ""
    except OSError as exc:  # switched off, wrong name, or no permission: Windows says which
        return str(exc)


def _free(p: Path) -> Path:
    n, q = 2, p
    while q.exists():
        q = p.with_name(f"{p.stem}_{n}{p.suffix}")
        n += 1
    return q


def _deliver(src: Path, folder: Path) -> Path:
    """Move `src` into `folder` under a name that is free there. It gets its
    real name only when complete, so nobody opens (or prints) half a file."""
    part = folder / f"{uuid.uuid4().hex}.part"
    try:
        shutil.copyfile(src, part)
        if part.stat().st_size != src.stat().st_size:
            raise OSError("the copy is not complete")
        target = _free(folder / src.name)
        part.rename(target)
    except OSError:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    src.unlink()
    return target


def send_waiting() -> List[Sent]:
    """Try to deliver everything in the outbox."""
    out = []
    for name, folder in computers().items():
        box = OUTBOX_DIR / name
        files = sorted(p for p in box.iterdir() if p.is_file()) if box.is_dir() else []
        if not files:
            continue
        why = problem(folder)
        for f in files:
            path = None
            if not why:
                try:
                    path = _deliver(f, folder)
                except OSError as exc:
                    why = str(exc)
            out.append(Sent(f.name, name, path, "" if path else why))
    return out


def queue(file, name: str) -> Path:
    """Put a copy of a finished file in the outbox of computer `name`."""
    src = Path(file)
    if not src.is_file():
        raise FileNotFoundError(f"send: file not found: {file}")
    target = _free(outbox(name) / src.name)
    shutil.copyfile(src, target)
    return target


def set_computer(name: str, folder: str) -> None:
    """Add or change a computer in settings.json, after a test write there."""
    if not name.strip(" .") or any(c in _BAD for c in name):
        raise ValueError(f"send --set: bad computer name {name!r}")
    if not Path(folder).is_absolute():
        raise ValueError(f"send --set: need a full folder path such as \\\\PC-NAME\\Downloads, got {folder!r}")
    test = Path(folder) / f"{uuid.uuid4().hex}.part"
    try:
        test.write_bytes(b"test")
        test.unlink()
    except OSError as exc:
        raise ValueError(f"send --set: can't write to {folder}, nothing changed: {exc}")
    conf = settings.load_settings()
    conf["computers"] = {**(conf.get("computers") or {}), name: folder}
    tmp = settings.SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(settings.SETTINGS_FILE)


def report(results: List[Sent]) -> List[str]:
    return [f"OK  send  ->  {r.path}  (computer {r.computer!r})" if r.path else
            f"WAITING  send  ->  {r.file} is kept here for computer {r.computer!r}, which can't be "
            f"reached now ({r.reason}). It goes by itself with a later finish, clean-work or send."
            for r in results]


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py send",
                                description="Send finished files to another computer on the local network.")
    p.add_argument("files", nargs="*", help="finished files to copy there; none = send what is waiting")
    p.add_argument("--to", default=None, help="computer name from settings.json")
    p.add_argument("--set", nargs=2, metavar=("NAME", "FOLDER"), default=None,
                   help="setup: name a computer and its shared folder (tested before it is saved)")
    p.add_argument("--check", action="store_true", help="list the computers and whether each can be reached now")
    return p


def main(argv: List[str]) -> int:
    a = parser().parse_args(argv)
    if a.set:
        set_computer(*a.set)
        print(f"OK  send --set  ->  {a.set[0]} = {a.set[1]}  (test file written and removed)")
        return 0
    if a.check:
        known = computers()
        for name, folder in known.items():
            why = problem(folder)
            print(f"{'OK' if not why else 'NOT REACHED'}  {name}  ->  {folder}{'  ' + why if why else ''}")
        if not known:
            print("no computers set (send --set NAME FOLDER)")
        return 0
    if a.files and not a.to:
        raise ValueError("send: say which computer with --to NAME")
    if a.to:
        folder_of(a.to)
    for f in a.files:
        queue(f, a.to)
    lines = report(send_waiting())
    print("\n".join(lines) or "OK  send  ->  nothing is waiting")
    return 0
