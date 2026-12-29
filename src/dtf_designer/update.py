"""Bring this folder to the newest version on GitHub (main), by fast-forward only.

Run by the agent at the start of a chat (`update --auto`), so the tools on the
user's PC follow the repository with nobody doing anything there. It only moves
forward to what is already on main: with local commits, another branch, or a
changed file in the way, it changes nothing and says so. Files that belong to the
PC (.env, settings.json, learning/, library/, temp/) are not in git, so they are
never touched. An update that fails is a WARNING, never a reason to stop working.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List

from .settings import ROOT

AUTO_HOURS = 4


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    return subprocess.run(["git", "-C", str(root), *args], env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=120,
                          stdin=subprocess.DEVNULL)


def _last_line(r: subprocess.CompletedProcess) -> str:
    lines = (r.stderr or r.stdout or "").strip().splitlines()
    return lines[-1] if lines else f"git exit code {r.returncode}"


def _install_packages(root: Path) -> str:
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        "-r", str(root / "requirements.txt")],
                       capture_output=True, text=True, errors="replace", timeout=700)
    return "" if r.returncode == 0 else _last_line(r)


def update(root: Path = ROOT, auto: bool = False) -> List[str]:
    """Update `root`; returns the lines to print."""
    # Checked here first: git would look in the parent folders for a repository.
    if not (root / ".git").exists():
        return ["OK  update  ->  this folder is not linked to GitHub; nothing to do"]
    checked = root / ".git" / "FETCH_HEAD"
    if auto and checked.is_file() and 0 <= time.time() - checked.stat().st_mtime < AUTO_HOURS * 3600:
        return [f"OK  update  ->  checked less than {AUTO_HOURS} hours ago"]
    try:
        branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        if branch != "main":
            return [f"WARNING  update  ->  skipped: this folder is on {branch!r}, not main"]
        before = _git(root, "rev-parse", "HEAD").stdout.strip()
        r = _git(root, "fetch", "-q", "origin", "main")
        if r.returncode != 0:
            return [f"WARNING  update  ->  could not reach GitHub, nothing changed: {_last_line(r)}"]
        r = _git(root, "merge", "-q", "--ff-only", "FETCH_HEAD")
        if r.returncode != 0:
            return ["WARNING  update  ->  nothing changed: this PC has its own changes to the "
                    f"program ({_last_line(r)}). The helper should look at it."]
        after = _git(root, "rev-parse", "HEAD").stdout.strip()
        if before == after:
            return ["OK  update  ->  already the newest version"]
        changed = _git(root, "diff", "--name-only", before, after).stdout.split("\n")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"WARNING  update  ->  nothing changed: {exc}"]
    lines = [f"OK  update  ->  UPDATED {before[:7]} to {after[:7]}: read agent/rules.md again"]
    if "requirements.txt" in changed:
        try:
            problem = _install_packages(root)
        except (OSError, subprocess.TimeoutExpired) as exc:
            problem = str(exc)
        if problem:
            lines.append(f"WARNING  update  ->  new Python packages were not installed: {problem}")
    if "mcp_server.py" in changed:
        lines.append("NOTE  update  ->  mcp_server.py changed: that part starts working after "
                     "Claude Desktop is closed and opened again")
    return lines


def main(argv: List[str]) -> int:
    if [a for a in argv if a != "--auto"]:
        raise ValueError("update: use  update [--auto]")
    for line in update(auto="--auto" in argv):
        print(line)
    return 0
