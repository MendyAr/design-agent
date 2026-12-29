"""Profile sync and update scripts (agent/sync-learning.ps1, update.ps1).

Needs git and PowerShell; skipped where there is none. The point of most tests:
a sync never commits or pushes in the CODE repository around learning/.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PS = shutil.which("powershell") or shutil.which("pwsh")
pytestmark = pytest.mark.skipif(not (PS and shutil.which("git")), reason="needs git and PowerShell")

# "Legacy" = how Windows PowerShell 5.1 passes arguments (it drops empty ones).
RUN = """
$PSNativeCommandArgumentPassing = 'Legacy'
$env:COMPUTERNAME = 'TESTPC'
function Ok($t) { Write-Host "OK: $t" }
function Warn($t) { Write-Host "!! $t" }
Set-Location '%(pc)s'
. './agent/sync-learning.ps1'
function Read-Host { '%(url)s' }
function Read-Secret { 'some-key' }
Sync-Learning '%(pc)s' %(setup)s
"""


class World:
    def __init__(self, base: Path):
        self.base, self.pc = base, base / "Design Agent"
        self.code, self.profile = base / "code.git", base / "profile.git"
        cfg = base / "gitconfig"
        # What Git for Windows sets: a credential helper and CRLF checkouts.
        cfg.write_text("[user]\nname=Dev\nemail=dev@x\n[credential]\nhelper=manager\n"
                       "[core]\nautocrlf=true\n[init]\ndefaultBranch=main\n")
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=str(cfg), GIT_CONFIG_NOSYSTEM="1")
        src = base / "src"
        src.mkdir()
        for f in (".gitignore", ".gitattributes", "update.ps1", "requirements.txt"):
            shutil.copy(ROOT / f, src / f)
        shutil.copytree(ROOT / "agent", src / "agent")
        self.git(src, "init", "-q")
        self.commit(src, "base")
        self.git(base, "clone", "-q", "--bare", src, self.code)
        self.git(base, "init", "-q", "--bare", self.profile)
        self.git(base, "clone", "-q", self.code, self.pc)
        self.start = self.git(self.pc, "rev-parse", "HEAD")

    def git(self, cwd, *args):
        r = subprocess.run(["git", *map(str, args)], cwd=cwd, env=self.env,
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    def commit(self, cwd, message):
        self.git(cwd, "add", "-A")
        self.git(cwd, "commit", "-q", "-m", message)

    def ps(self, script: str) -> str:
        f = self.base / "run.ps1"
        f.write_text(script)
        r = subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(f)],
                           env=self.env, capture_output=True, text=True, timeout=100)
        return r.stdout + r.stderr

    def sync(self, url="", setup=True) -> str:
        return self.ps(RUN % dict(pc=self.pc, url=url, setup="-Setup" if setup else ""))

    def assert_code_untouched(self):
        assert self.git(self.pc, "rev-parse", "HEAD") == self.start
        assert self.git(self.code, "rev-parse", "main") == self.start
        assert self.git(self.pc, "status", "--porcelain") == ""
        local = self.git(self.pc, "config", "--local", "--list")
        assert "design-agent@localhost" not in local


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_enter_at_the_address_keeps_profile_local(world):
    assert "only on this PC" in world.sync("")
    assert (world.pc / "learning" / "profile.md").is_file()
    world.assert_code_untouched()


def test_unreachable_profile_repo_never_touches_code(world):
    out = world.sync(str(world.base / "missing.git"))
    assert "could not reach" in out and "in sync" not in out
    assert not (world.pc / "learning" / ".git").exists()
    world.assert_code_untouched()


@pytest.mark.parametrize("damage", ["missing", "empty"])
def test_lost_git_folder_never_touches_code(world, damage):
    assert "in sync" in world.sync(str(world.profile))
    dot = world.pc / "learning" / ".git"
    shutil.rmtree(dot)
    if damage == "empty":
        dot.mkdir()
    out = world.sync(setup=False)
    assert "in sync" not in out
    world.assert_code_untouched()
    assert "in sync" in world.sync(str(world.profile))  # install.bat links it again
    world.assert_code_untouched()


def test_link_and_sync_both_ways(world):
    assert "in sync" in world.sync(str(world.profile))
    other = world.base / "other"
    world.git(world.base, "clone", "-q", world.profile, other)
    with (other / "lessons.md").open("a") as f:
        f.write("from the other PC\n")
    world.commit(other, "edit")
    world.git(other, "push", "-q", "origin", "main")
    with (world.pc / "learning" / "lessons.md").open("a") as f:
        f.write("from this PC\n")
    assert "in sync" in world.sync(setup=False)
    merged = world.git(world.profile, "show", "main:lessons.md")
    assert "from the other PC" in merged and "from this PC" in merged
    world.assert_code_untouched()


def test_daily_update_sends_what_was_learned(world, monkeypatch):
    from dtf_designer import update as up
    for k, v in world.env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(up, "_pc", lambda: "PC")
    assert "in sync" in world.sync(str(world.profile))
    (world.pc / "agent" / "mine.md").write_text("a change here\n")
    out = up.update(world.pc)
    assert any("in sync" in ln for ln in out), out
    assert "+a change here" in world.git(world.profile, "show", "main:tool-changes/PC.patch")
    assert "Daily update" in world.git(world.profile, "show", "main:status/PC.txt")
    assert world.git(world.code, "rev-parse", "main") == world.start  # nothing went public
    shutil.rmtree(world.profile)
    up.update(world.pc)
    assert "WARNING  profile" in (world.pc / "learning" / "status" / "PC.txt").read_text()


def stray_commit(world, message="Learned on TESTPC 2026-12-22 14:06"):
    """The state the old sync left behind: all files committed again with CRLF."""
    pc = world.pc
    world.git(pc, "config", "user.name", "Design Agent")
    world.git(pc, "config", "user.email", "design-agent@localhost")
    world.git(pc, "config", "core.autocrlf", "false")
    (pc / ".gitattributes").unlink()
    f = pc / "requirements.txt"
    f.write_bytes(f.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    world.commit(pc, message)
    src = world.base / "src"
    (src / "new.txt").write_text("new version\n")
    world.commit(src, "new version")
    world.git(src, "push", "-q", world.code, "main")


def test_update_repairs_a_stray_commit(world):
    stray_commit(world)
    bad = world.git(world.pc, "rev-parse", "HEAD")
    out = world.ps("function py {}\n& '%s'" % (world.pc / "update.ps1"))
    assert "repaired" in out and "Update failed" not in out
    assert (world.pc / "new.txt").is_file()
    assert world.git(world.pc, "status", "--porcelain") == ""
    assert bad in world.git(world.pc, "for-each-ref", "refs/heads/backup-before-repair-*")


def test_update_leaves_other_local_commits_alone(world):
    stray_commit(world, "my own change")
    mine = world.git(world.pc, "rev-parse", "HEAD")
    out = world.ps("function py {}\n& '%s'" % (world.pc / "update.ps1"))
    assert "Update failed" in out
    assert world.git(world.pc, "rev-parse", "HEAD") == mine
