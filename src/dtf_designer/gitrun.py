"""Run git quietly in the background: no window, no login question, no key in errors."""
from __future__ import annotations

import os
import platform
import re
import subprocess
from pathlib import Path
from typing import List, Optional

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class GitError(RuntimeError):
    pass


def run(cmd: List[str], timeout: int, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                          creationflags=NO_WINDOW, **kw)


def run_git(*args: str, cwd: Path, index: Optional[Path] = None) -> bytes:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    if index:
        env["GIT_INDEX_FILE"] = str(index)
    r = run(["git", "-c", "user.name=Design Agent", "-c", "user.email=design-agent@localhost", *args],
            180, env=env, cwd=cwd)
    if r.returncode != 0:
        lines = (r.stderr or r.stdout).decode("utf-8", "replace").strip().splitlines()
        # An address may hold a key.
        raise GitError(re.sub(r"//[^/@\s]+@", "//", lines[-1]) if lines else "git failed")
    return r.stdout


def pc_name() -> str:
    return re.sub(r"[^\w-]", "_", platform.node()) or "pc"
