"""dtf.py update: forward to main on GitHub, or change nothing."""
import os
import shutil
import subprocess
import time

import pytest

from dtf_designer import update as up

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")


@pytest.fixture
def repos(tmp_path, monkeypatch):
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\nname=Dev\nemail=dev@x\n[init]\ndefaultBranch=main\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    src, pc = tmp_path / "src", tmp_path / "pc"
    src.mkdir()
    git(src, "init", "-q")
    push(src, "tool.py", "old")
    git(tmp_path, "clone", "-q", src, pc)
    return src, pc


def git(cwd, *args):
    subprocess.run(["git", *map(str, args)], cwd=cwd, check=True, capture_output=True)


def push(src, name, text):
    (src / name).write_text(text)
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", name)


def test_takes_the_new_version_and_keeps_local_files(repos):
    src, pc = repos
    (pc / "learning").mkdir()
    (pc / "learning" / "profile.md").write_text("mine")
    push(src, "tool.py", "new")
    push(src, "mcp_server.py", "x")
    lines = up.update(pc)
    assert "UPDATED" in lines[0] and "opened again" in lines[-1]
    assert (pc / "tool.py").read_text() == "new"
    assert (pc / "learning" / "profile.md").read_text() == "mine"
    assert "already the newest" in up.update(pc)[0]


def test_auto_checks_only_every_few_hours(repos):
    src, pc = repos
    up.update(pc)
    push(src, "tool.py", "new")
    assert "less than" in up.update(pc, auto=True)[0]
    assert (pc / "tool.py").read_text() == "old"
    past = time.time() - (up.AUTO_HOURS + 1) * 3600
    os.utime(pc / ".git" / "FETCH_HEAD", (past, past))
    assert "UPDATED" in up.update(pc, auto=True)[0]


def test_installs_new_packages(repos, monkeypatch):
    src, pc = repos
    push(src, "requirements.txt", "x")
    monkeypatch.setattr(up, "_install_packages", lambda root: "no network")
    assert "no network" in up.update(pc)[1]


def test_own_change_in_the_way_is_never_overwritten(repos):
    src, pc = repos
    (pc / "tool.py").write_text("changed here")
    push(src, "tool.py", "new")
    assert "WARNING" in up.update(pc)[0]
    assert (pc / "tool.py").read_text() == "changed here"


def test_other_branch_no_repository_and_offline(repos, tmp_path):
    src, pc = repos
    git(pc, "checkout", "-q", "-b", "work")
    assert "not main" in up.update(pc)[0]
    git(pc, "checkout", "-q", "main")
    git(pc, "remote", "set-url", "origin", tmp_path / "gone")
    assert "could not reach" in up.update(pc)[0]
    assert "not linked" in up.update(tmp_path)[0]
