"""The repository is public: no keys, no personal files, no real people's details in it."""
import shutil
import subprocess
from pathlib import Path

import pytest

from dtf_designer import privacy

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ("learning/", "learning-backup-x/", "library/", "temp/", "outbox/", "ready/", ".env", "settings.json")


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
    # On a PC that has learning/private-words.txt, names are checked too.
    assert privacy.check([ROOT / f for f in tracked], privacy.words()) == []


def test_finds_names_and_details_but_not_parts_of_words():
    text = "ask Dana\nDanab danaX\n\u05dc\u05d3\u05e0\u05d4\nx@" + "mail.com\nC:\\Users\\" + "bob\\a\nfine"
    found = privacy.problems(text, ["dana", "\u05d3\u05e0\u05d4"])
    assert found == ["1: private name", "3: private name", "4: e-mail address", "5: real user folder"]
