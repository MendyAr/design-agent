"""dtf.py update: newest main in, this PC's own tool changes kept and saved as a patch."""
import shutil
import subprocess
import sys

import pytest

from dtf_designer import update as up

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")


@pytest.fixture
def repos(tmp_path, monkeypatch):
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\nname=Dev\nemail=dev@x\n[init]\ndefaultBranch=main\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(up, "pc_name", lambda: "PC")
    src, pc = tmp_path / "src", tmp_path / "pc"
    src.mkdir()
    git(src, "init", "-q")
    push(src, ".gitignore", "learning/\ntemp/\n")
    push(src, "src/tool.py", "one\ntwo\nthree\nfour\nfive\n")
    git(tmp_path, "clone", "-q", src, pc)
    return src, pc


def git(cwd, *args):
    return subprocess.run(["git", *map(str, args)], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


def push(src, name, text):
    (src / name).parent.mkdir(exist_ok=True)
    (src / name).write_text(text)
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", name)


def patch(pc):
    p = pc / "learning" / "tool-changes" / "PC.patch"
    return p.read_text() if p.is_file() else ""


def test_takes_the_new_version(repos):
    src, pc = repos
    push(src, "src/tool.py", "new")
    push(src, "mcp_server.py", "x")
    lines = up.update_code(pc)
    assert "UPDATED" in lines[0] and "opened again" in lines[1]
    assert (pc / "src/tool.py").read_text() == "new"
    assert up.update_code(pc) == ["OK  update  ->  already the newest version"]
    assert patch(pc) == ""


def test_own_changes_survive_and_are_reported(repos):
    src, pc = repos
    (pc / "src/tool.py").write_text("ONE\ntwo\nthree\nfour\nfive\n")
    (pc / "src/mine.py").write_text("my tool\n")
    (pc / "note.txt").write_text("not a tool\n")
    push(src, "src/tool.py", "one\ntwo\nthree\nfour\nFIVE\n")
    assert "tools changed" in up.update_code(pc)[1]
    assert (pc / "src/tool.py").read_text() == "ONE\ntwo\nthree\nfour\nFIVE\n"
    assert (pc / "src/mine.py").read_text() == "my tool\n"
    assert "+ONE" in patch(pc) and "+my tool" in patch(pc)
    assert "FIVE" not in patch(pc).replace(" FIVE", "") and "not a tool" not in patch(pc)
    assert git(pc, "rev-parse", "HEAD") == git(src, "rev-parse", "HEAD")


def test_own_tool_accepted_into_main_is_no_longer_reported(repos):
    src, pc = repos
    (pc / "src/mine.py").write_text("my tool\n")
    up.update_code(pc)
    assert patch(pc)
    push(src, "src/mine.py", "my tool\n")
    assert len(up.update_code(pc)) == 1
    assert patch(pc) == "" and git(pc, "status", "--porcelain") == ""
    assert (pc / "src/mine.py").read_text() == "my tool\n"


def test_same_lines_changed_main_wins_and_own_version_is_kept(repos):
    src, pc = repos
    (pc / "src/tool.py").write_text("mine\n")
    push(src, "src/tool.py", "theirs\n")
    assert "did not fit" in up.update_code(pc)[1]
    assert (pc / "src/tool.py").read_text() == "theirs\n"
    kept, = (pc / "learning" / "tool-changes").glob("PC-replaced-*.patch")
    assert "+mine" in kept.read_text() and patch(pc) == ""


def test_commit_made_on_this_pc_does_not_block_updates(repos):
    src, pc = repos
    push(pc, "src/mine.py", "my tool\n")
    push(src, "src/other.py", "x")
    up.update_code(pc)
    assert git(pc, "rev-parse", "HEAD") == git(src, "rev-parse", "HEAD")
    assert (pc / "src/mine.py").is_file() and "+my tool" in patch(pc)


def test_failed_packages_are_tried_again(repos, monkeypatch):
    src, pc = repos
    push(src, "requirements.txt", "x")
    monkeypatch.setattr(sys, "executable", "no-such-python")
    assert "not installed" in up.update_code(pc)[1]
    assert (pc / "temp" / ".packages-pending").exists()


def test_other_branch_no_repository_and_offline(repos, tmp_path):
    src, pc = repos
    git(pc, "checkout", "-q", "-b", "work")
    assert "not main" in up.update_code(pc)[0]
    git(pc, "checkout", "-q", "main")
    git(pc, "remote", "set-url", "origin", "https://git:sekret@localhost:1/x.git")
    out = up.update_code(pc)[0]
    assert "could not reach" in out and "sekret" not in out
    assert "not linked" in up.update_code(tmp_path)[0]


def test_brief_date_changes_only_with_the_rules_or_profile(tmp_path):
    f = tmp_path / "learning" / "brief-date.txt"
    up.brief_date(tmp_path)
    f.write_text(f.read_text().replace(str(up.date.today()), "2020-01-01"))
    up.brief_date(tmp_path)
    assert f.read_text().startswith("2020-01-01")
    (tmp_path / "learning" / "profile.md").write_text("new")
    up.brief_date(tmp_path)
    assert f.read_text().startswith(str(up.date.today()))
