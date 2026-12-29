"""The repository is public: no keys, no personal files, no real people's details in it."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ("learning/", "learning-backup-x/", "library/", "temp/", "outbox/", "ready/", ".env", "settings.json")
BAD = {
    "GitHub key": r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}",
    "fal key": r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}:[0-9a-f]{16,}",
    "other key": r"\bsk-[A-Za-z0-9_-]{20,}|\bAKIA[0-9A-Z]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY",
    "e-mail address": r"[\w.+-]+@(?!localhost\b)[\w-]+\.(?:com|net|org|il|co)\b",
    "phone number": r"(?<![\d.])(?:\+972|0)5\d-?\d{3}-?\d{4}(?!\d)",
    "real user folder": r"(?i)\b[A-Z]:\\{1,2}Users\\{1,2}(?!<)[^\\\s\"'`]+",
}


def _git(*args):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if r.returncode not in (0, 1):
        pytest.skip("not a git checkout")
    return r.stdout.splitlines()


@pytest.fixture(scope="module")
def tracked():
    if not shutil.which("git") or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    return _git("-c", "core.quotepath=off", "ls-files", "--cached", "--others", "--exclude-standard")


def test_private_files_are_not_tracked(tracked):
    assert [f for f in tracked if f.startswith(PRIVATE) and f != ".env.example"] == []
    names = [p + "x.md" if p.endswith("/") else p for p in PRIVATE]
    assert _git("check-ignore", "--no-index", *names) == names


def test_no_keys_or_personal_details(tracked):
    found = []
    for name in tracked:
        p = ROOT / name
        if not p.is_file() or p.suffix == ".mcpb":
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            found += [f"{name}:{n}: {what}" for what, rx in BAD.items() if re.search(rx, line)]
    assert found == []  # says where, never the value
