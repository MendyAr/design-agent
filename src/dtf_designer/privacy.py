"""Find personal details and keys before anything goes to the public repository."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import List

from .settings import ROOT

WORDS_FILE = ROOT / "learning" / "private-words.txt"  # names, one per line; never in git
BAD = {
    "GitHub key": r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}",
    "fal key": r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}:[0-9a-f]{16,}",
    "other key": r"\bsk-[A-Za-z0-9_-]{20,}|\bAKIA[0-9A-Z]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY",
    "e-mail address": r"[\w.+-]+@(?!localhost\b)[\w-]+\.(?:com|net|org|il|co)\b",
    "phone number": r"(?<![\d.])(?:\+972|0)5\d-?\d{3}-?\d{4}(?!\d)",
    "real user folder": r"(?i)\b[A-Z]:\\{1,2}Users\\{1,2}(?!<)[^\\\s\"'`]+",
}


def words(path: Path = WORDS_FILE) -> List[str]:
    if not path.is_file():
        return []
    lines = (ln.strip() for ln in path.read_text(encoding="utf-8-sig").splitlines())
    return [ln for ln in lines if ln and not ln.startswith("#")]


def problems(text: str, names: List[str]) -> List[str]:
    """"line: what" for each finding; never the value itself."""
    rules = dict(BAD)
    if names:  # whole words, also after Hebrew one-letter prefixes
        rules["private name"] = (r"(?i)(?<!\w)[\u05d5\u05d4\u05d1\u05db\u05dc\u05de\u05e9]{0,2}(?:"
                                 + "|".join(map(re.escape, names)) + r")(?!\w)")
    return [f"{n}: {what}" for n, line in enumerate(text.splitlines(), 1)
            for what, rx in rules.items() if re.search(rx, line)]


def repo_files(root: Path = ROOT) -> List[str]:
    r = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "--cached", "--others",
                        "--exclude-standard"], cwd=root, capture_output=True, text=True,
                       encoding="utf-8", check=True)
    return r.stdout.splitlines()


def check(files: List[Path], names: List[str]) -> List[str]:
    found = []
    for p in files:
        if p.is_file() and p.suffix != ".mcpb":
            text = p.read_text(encoding="utf-8", errors="ignore")
            found += [f"{p}:{x}" for x in problems(text, names)]
    return found


def main(argv: List[str]) -> int:
    names = words()
    for a in argv:
        if not Path(a).is_file():
            raise FileNotFoundError(a)
    files = [Path(a) for a in argv] or [ROOT / f for f in repo_files()]
    found = check(files, names)
    for line in found:
        print(f"FOUND  {line}")
    if not names:
        print(f"WARNING  check-private  ->  names were NOT checked: {WORDS_FILE} is missing or empty")
    if found:
        return 1
    print(f"OK  check-private  ->  nothing found in {len(files)} file(s); read it yourself too")
    return 0
