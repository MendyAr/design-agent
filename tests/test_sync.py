"""The learning folder leaves its old repository (agent/sync-learning.ps1), and update.ps1.

Needs git and PowerShell; skipped where there is none. The point of most tests:
nothing learned is lost or sent anywhere, and the CODE repository around learning/
is never touched.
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
Sync-Learning '%(pc)s'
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

    def sync(self) -> str:
        return self.ps(RUN % dict(pc=self.pc))

    def link(self):
        """learning/ as the old install left it: a checkout of the private repository."""
        first = self.base / "first"
        self.git(self.base, "clone", "-q", self.profile, first)
        for n in ("lessons", "history", "profile"):
            shutil.copy(ROOT / "agent" / "start" / f"{n}.md", first / f"{n}.md")
        (first / ".gitattributes").write_text("history.md merge=union\nlessons.md merge=union\n")
        self.commit(first, "first")
        self.git(first, "push", "-q", "origin", "main")
        self.git(self.base, "clone", "-q", self.profile, self.pc / "learning")
        return first

    def lesson(self, folder, text):
        with (folder / "lessons.md").open("a") as f:
            f.write(text + "\n")

    def assert_code_untouched(self):
        assert self.git(self.pc, "rev-parse", "HEAD") == self.start
        assert self.git(self.code, "rev-parse", "main") == self.start
        assert self.git(self.pc, "status", "--porcelain") == ""
        local = self.git(self.pc, "config", "--local", "--list")
        assert "design-agent@localhost" not in local


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_new_pc_gets_the_start_files(world):
    assert "only on this PC" in world.sync()
    assert (world.pc / "learning" / "profile.md").is_file()
    assert not (world.pc / "learning" / ".git").exists()
    world.assert_code_untouched()


def assert_unlinked(world):
    assert not (world.pc / "learning" / ".git").exists()
    assert not (world.pc / "learning" / ".gitattributes").exists()
    backup, = world.pc.glob("learning-backup-*-git")
    assert "profile.git" not in (backup / "config").read_text()  # the address holds the key
    world.assert_code_untouched()


def test_old_link_ends_with_both_sides_kept_and_nothing_sent(world):
    other = world.link()
    world.lesson(other, "from the other PC")
    world.commit(other, "edit")
    world.git(other, "push", "-q", "origin", "main")
    sent = world.git(world.profile, "rev-parse", "main")
    world.lesson(world.pc / "learning", "from this PC")
    assert "no longer linked" in world.sync()
    text = (world.pc / "learning" / "lessons.md").read_text()
    assert "from the other PC" in text and "from this PC" in text
    assert world.git(world.profile, "rev-parse", "main") == sent
    assert_unlinked(world)
    assert "no longer linked" not in world.sync()  # only once


def test_deleted_profile_repository_loses_nothing(world):
    world.link()
    world.lesson(world.pc / "learning", "from this PC")
    shutil.rmtree(world.profile)
    assert "no longer linked" in world.sync()
    assert "from this PC" in (world.pc / "learning" / "lessons.md").read_text()
    assert_unlinked(world)


def test_empty_git_folder_never_touches_code(world):
    (world.pc / "learning" / ".git").mkdir(parents=True)
    (world.pc / "learning" / "lessons.md").write_text("mine\n")
    world.sync()
    assert (world.pc / "learning" / "lessons.md").read_text() == "mine\n"
    assert not (world.pc / "learning" / ".git").exists()
    world.assert_code_untouched()


def test_update_from_the_version_that_still_synced(world):
    """The old update.ps1 pulls this version, then loads sync-learning.ps1 by name."""
    old = subprocess.run(["git", "show", "3235629:update.ps1"], cwd=ROOT, capture_output=True)
    if old.returncode:
        pytest.skip("no git history here")
    world.link()
    world.lesson(world.pc / "learning", "from this PC")
    f = world.base / "old-update.ps1"
    f.write_bytes(old.stdout.replace(b"$MyInvocation.MyCommand.Path", b"'%s/x'" % str(world.pc).encode()))
    out = world.ps("function py {}\n& '%s'" % f)
    assert "no longer linked" in out, out
    assert "from this PC" in (world.pc / "learning" / "lessons.md").read_text()
    assert_unlinked(world)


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
