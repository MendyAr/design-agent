"""update.ps1 and agent/sync-learning.ps1. Needs git and PowerShell; skipped without them."""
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
function py { Write-Host "py $args" }
Sync-Learning '%(pc)s' -Setup
"""


class World:
    def __init__(self, base: Path):
        self.base, self.pc = base, base / "Design Agent"
        self.code = base / "code.git"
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

    def assert_code_untouched(self):
        assert self.git(self.pc, "rev-parse", "HEAD") == self.start
        assert self.git(self.code, "rev-parse", "main") == self.start
        assert self.git(self.pc, "status", "--porcelain") == ""
        local = self.git(self.pc, "config", "--local", "--list")
        assert "design-agent@localhost" not in local


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_install_and_update_leave_learning_in_place(world):
    out = world.ps(RUN % dict(pc=world.pc))
    assert "py -3" in out and "sync-learning" in out
    assert (world.pc / "learning" / "profile.md").is_file()
    world.assert_code_untouched()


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
