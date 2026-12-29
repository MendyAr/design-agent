"""Keep learning/ (profile, lessons, history, costs, tool changes) the same on every PC
through the private storage. Personal: it never goes to the public repository.

learning/ is a git repository of its own that has no server: its whole history
travels as one file (a git bundle) in the storage. That gives real merging:

1. What this PC learned is committed.
2. The bundle is fetched and merged. history.md, lessons.md and costs.jsonl keep the
   lines of both sides; where both changed the same lines of another file, the
   version in the storage wins (the other one stays in the history).
3. The result goes back, only if nobody wrote in between; else again from 2.

Every git command names learning/.git explicitly: without that git would look in the
parent folder, which is the public code repository.
"""
from __future__ import annotations

import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import List

from .gitrun import GitError, pc_name, run_git
from .settings import ROOT

KEY = "learning/learning.bundle"
UNION = "history.md merge=union\nlessons.md merge=union\ncosts.jsonl merge=union\n"
TRIES = 4


def _store():
    """The private storage, or None when this PC has none set up."""
    try:
        from . import cloud
    except ImportError:
        return None
    return cloud if cloud.configured() else None


def _git(folder: Path, *args: str) -> str:
    return run_git("--git-dir", str(folder / ".git"), "--work-tree", str(folder),
                   "-c", "credential.helper=", "-c", "core.autocrlf=false", *args,
                   cwd=folder).decode("utf-8", "replace").strip()


def _ok(folder: Path, *args: str) -> bool:
    try:
        _git(folder, *args)
        return True
    except GitError:
        return False


def _commit(folder: Path) -> None:
    if not _ok(folder, "rev-parse", "--git-dir"):
        damaged = folder / ".git"
        if damaged.exists():
            damaged.rename(folder.parent / f"learning-backup-{datetime.now():%Y-%m-%d-%H%M%S}-git")
        _git(folder, "init", "-q", "-b", "main")
    attributes = folder / ".gitattributes"
    if not attributes.exists():
        attributes.write_text(UNION, encoding="ascii")
    _git(folder, "add", "-A")
    if _git(folder, "status", "--porcelain") or not _ok(folder, "rev-parse", "--verify", "HEAD"):
        _git(folder, "commit", "-q", "-m", f"Learned on {pc_name()} {datetime.now():%Y-%m-%d %H:%M}")


def _merge(folder: Path) -> None:
    """Merge FETCH_HEAD; on failure everything stays as it was."""
    if not _ok(folder, "merge-base", "HEAD", "FETCH_HEAD"):
        # First time on this PC: the storage's profile wins, so keep a plain copy of ours.
        shutil.copytree(folder, folder.parent / f"learning-backup-{datetime.now():%Y-%m-%d-%H%M%S}",
                        ignore=shutil.ignore_patterns(".git"))
    try:
        _git(folder, "merge", "-q", "--no-edit", "--allow-unrelated-histories", "-X", "theirs", "FETCH_HEAD")
    except GitError:
        _ok(folder, "merge", "--abort")
        raise


def _take_old_repository(folder: Path) -> bool:
    """Until Dec 2026 learning/ was synced with a private GitHub repository: take in what
    it still has. True = this PC is still linked to it."""
    if not _ok(folder, "remote", "get-url", "origin"):
        return False
    if _ok(folder, "fetch", "-q", "origin", "main"):
        _merge(folder)
    return True


def sync(root: Path = ROOT, store=None) -> List[str]:
    folder = root / "learning"
    store = store or _store()
    if store is None:
        return ["NOTE  learning  ->  the private storage is not set up; what was learned stays only on this PC"]
    folder.mkdir(exist_ok=True)
    try:
        _commit(folder)
        old = _take_old_repository(folder)
        for _ in range(TRIES):
            found = store.get_bytes(KEY)
            with tempfile.TemporaryDirectory() as tmp:
                bundle = Path(tmp) / "learning.bundle"
                if found:
                    bundle.write_bytes(found[0])
                    _git(folder, "fetch", "-q", str(bundle), "main")
                    _merge(folder)
                    if _git(folder, "rev-parse", "HEAD") == _git(folder, "rev-parse", "FETCH_HEAD"):
                        break
                _git(folder, "bundle", "create", "-q", str(bundle), "main")
                try:
                    store.put_bytes(KEY, bundle.read_bytes(), found[1] if found else None)
                    break
                except store.Changed:
                    continue
        else:
            return ["WARNING  learning  ->  not synced: another PC kept writing at the same time"]
        if old:  # everything is safe in the storage now; the address holds a key
            _git(folder, "remote", "remove", "origin")
    except Exception as exc:  # no internet, wrong key: what is here is kept, next time again
        return [f"WARNING  learning  ->  not synced, kept on this PC: {exc}"]
    return ["OK  learning  ->  in sync with the private storage"]
