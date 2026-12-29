"""The daily update: newest tools from GitHub in, what this PC learned and changed out.

A Windows task runs `dtf.py update` once a day in the background
(agent/daily-update.ps1), so no chat ever waits for it. In this order:

1. Tools changed on this PC (by the agent) are saved as
   learning/tool-changes/<PC>.patch. They are never sent to the public repository:
   the helper checks them first and adds them there.
2. The newest main is taken. Changes made here are kept on top of it; where both
   changed the same lines main wins, and the patch stays as <PC>-replaced-<date>.patch.
3. learning/ is synced with its private repository (agent/sync-learning.ps1), with
   status/<PC>.txt saying when this ran and what failed.

.env, settings.json, library/ and temp/ are not in git and are never touched.
"""
from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

from .settings import ROOT

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_FILES_IN = ("src", "tests", "agent")  # new files elsewhere are not tools
BRIEF_FILES = ("agent/rules.md", "AGENT.md", "learning/profile.md")


class GitError(RuntimeError):
    pass


def _run(cmd: List[str], timeout: int, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                          creationflags=NO_WINDOW, **kw)


def _git(root: Path, *args: str, index: Optional[Path] = None) -> bytes:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    if index:
        env["GIT_INDEX_FILE"] = str(index)
    r = _run(["git", "-C", str(root), "-c", "user.name=Design Agent",
              "-c", "user.email=design-agent@localhost", *args], 180, env=env)
    if r.returncode != 0:
        lines = (r.stderr or r.stdout).decode("utf-8", "replace").strip().splitlines()
        # An address may hold a key.
        raise GitError(re.sub(r"//[^/@\s]+@", "//", lines[-1]) if lines else f"git {args[0]} failed")
    return r.stdout


def _text(root: Path, *args: str, **kw) -> str:
    return _git(root, *args, **kw).decode("utf-8", "replace").strip()


def _pc() -> str:
    return re.sub(r"[^\w-]", "_", platform.node()) or "pc"


def _snapshot(root: Path, base: str) -> str:
    """A commit on `base` with the program files as they are now; moves nothing."""
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "index"
        _git(root, "read-tree", "HEAD", index=index)
        _git(root, "add", "-u", index=index)
        _git(root, "add", "-A", "--", *[d for d in NEW_FILES_IN if (root / d).is_dir()], index=index)
        tree = _text(root, "write-tree", index=index)
    return _text(root, "commit-tree", tree, "-p", base, "-m", "Changed on this PC")


def _save_patch(root: Path, base: str, snap: str) -> Optional[Path]:
    out = root / "learning" / "tool-changes" / f"{_pc()}.patch"
    patch = _git(root, "diff", "--binary", base, snap)
    if not patch:
        out.unlink(missing_ok=True)
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(patch)
    return out


def _take(root: Path, new: str, snap: str, patch: Optional[Path]) -> List[str]:
    """Move to `new`, keeping this PC's own changes on top where they fit."""
    try:
        _git(root, "merge", "-q", "--ff-only", new)
        return []
    except GitError:
        if not patch:
            raise
    backup = f"backup-before-update-{datetime.now():%Y-%m-%d-%H%M%S}"
    _git(root, "branch", backup, snap)
    _git(root, "reset", "-q", "--hard", snap)  # same files, now all known to git
    _git(root, "reset", "-q", "--hard", new)
    try:
        _git(root, "cherry-pick", "-n", snap)
        _git(root, "reset", "-q")
        return []
    except GitError:
        _git(root, "reset", "-q", "--hard", new)
        kept = patch.with_name(f"{patch.stem}-replaced-{date.today()}.patch")
        os.replace(patch, kept)
        return [f"WARNING  update  ->  this PC's own tool changes did not fit the new version and "
                f"were replaced by it (kept in {kept.name} and in the branch {backup})"]


def _packages(root: Path, changed: bool) -> List[str]:
    pending = root / "temp" / ".packages-pending"  # a failed install is tried again next time
    if not changed and not pending.exists():
        return []
    try:
        r = _run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                  "-r", str(root / "requirements.txt")], 900)
        problem = "" if r.returncode == 0 else r.stderr.decode("utf-8", "replace").strip()[-300:]
    except (OSError, subprocess.TimeoutExpired) as exc:
        problem = str(exc)
    if problem:
        pending.parent.mkdir(exist_ok=True)
        pending.touch()
        return [f"WARNING  update  ->  new Python packages were not installed: {problem}"]
    pending.unlink(missing_ok=True)
    return []


def update_code(root: Path) -> List[str]:
    # Checked here first: git would look in the parent folders for a repository.
    if not (root / ".git").exists():
        return ["OK  update  ->  this folder is not linked to GitHub; the tools were not changed"]
    try:
        branch = _text(root, "rev-parse", "--abbrev-ref", "HEAD")
        if branch != "main":
            return [f"WARNING  update  ->  skipped: this folder is on {branch!r}, not main"]
        before = _text(root, "rev-parse", "HEAD")
        lines = []
        try:
            _git(root, "fetch", "-q", "origin", "main")
            new = _text(root, "rev-parse", "FETCH_HEAD")
        except GitError as exc:
            lines.append(f"WARNING  update  ->  could not reach GitHub: {exc}")
            new = before
        base = _text(root, "merge-base", "HEAD", new)
        snap = _snapshot(root, base)
        patch = _save_patch(root, base, snap)
        if new != base:
            lines += _take(root, new, snap, patch)
            patch = _save_patch(root, new, _snapshot(root, new))
        if patch:
            lines.append(f"NOTE  update  ->  tools changed on this PC: {patch.name}")
        if before == new or new == base:
            return lines or ["OK  update  ->  already the newest version"]
        changed = _text(root, "diff", "--name-only", before, new).split("\n")
        lines.insert(0, f"OK  update  ->  UPDATED {before[:7]} to {new[:7]}")
        if "mcp_server.py" in changed:
            lines.append("NOTE  update  ->  mcp_server.py changed: that part starts working after "
                         "Claude Desktop is closed and opened again")
        return lines + _packages(root, "requirements.txt" in changed)
    except (GitError, OSError, subprocess.TimeoutExpired) as exc:
        return [f"WARNING  update  ->  the tools were not updated: {exc}"]


def brief_date(root: Path) -> None:
    """learning/brief-date.txt: the day the rules or the profile last changed, so a
    main chat knows its copy is old (agent/rules.md, "The main chat brief")."""
    h = hashlib.sha256()
    for name in BRIEF_FILES:
        p = root / name
        h.update(p.read_bytes().replace(b"\r\n", b"\n") if p.is_file() else b"-")
    f, mark = root / "learning" / "brief-date.txt", h.hexdigest()[:12]
    if not (f.is_file() and mark in f.read_text(encoding="utf-8")):
        f.parent.mkdir(exist_ok=True)
        f.write_text(f"{date.today()}  ({mark})\n", encoding="utf-8")


def sync_learning(root: Path) -> List[str]:
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        return ["WARNING  update  ->  PowerShell was not found: learning/ was not synced"]
    q = str(root).replace("'", "''")
    script = (f"function Ok($t) {{ Write-Host \"OK  profile  ->  $t\" }}; "
              f"function Warn($t) {{ Write-Host \"WARNING  profile  ->  $t\" }}; "
              f"Set-Location -LiteralPath '{q}'; . './agent/sync-learning.ps1'; Sync-Learning '{q}'")
    try:
        r = _run([ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], 600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"WARNING  profile  ->  not synced: {exc}"]
    out = [ln.strip() for ln in (r.stdout + r.stderr).decode("utf-8", "replace").splitlines() if ln.strip()]
    return [re.sub(r"//[^/@\s]+@", "//", ln) for ln in out]


def update(root: Path = ROOT) -> List[str]:
    lines = update_code(root)
    status = root / "learning" / "status" / f"{_pc()}.txt"
    before = status.read_text(encoding="utf-8").splitlines() if status.is_file() else []
    # A failed sync can only be reported by the next run that works.
    last = [f"last time: {ln}" for ln in before if ln.startswith("WARNING  profile")]
    status.parent.mkdir(parents=True, exist_ok=True)
    head = f"Daily update, {datetime.now():%Y-%m-%d %H:%M}"
    status.write_text("\n".join([head, *lines, *last]) + "\n", encoding="utf-8")
    brief_date(root)
    synced = sync_learning(root)
    failed = [ln for ln in synced if ln.startswith("WARNING")]
    if failed:
        status.write_text("\n".join([head, *lines, *failed]) + "\n", encoding="utf-8")
    return lines + synced


def main(argv: List[str]) -> int:
    if argv:
        raise ValueError("update takes no parameters")
    for line in update():
        print(line)
    return 0
