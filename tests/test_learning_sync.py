"""learning/ travels between PCs through the private storage, and only there."""
import shutil
import subprocess

import pytest

from dtf_designer import learning_sync as ls
from dtf_designer import update as up

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")


class Store:
    """Stands in for cloud.py: conditional writes, like the real storage."""
    class Changed(Exception):
        pass

    def __init__(self):
        self.data, self.version, self.before_put = None, 0, None

    def get_bytes(self, key):
        return (self.data, str(self.version)) if self.data else None

    def put_bytes(self, key, data, etag):
        hook, self.before_put = self.before_put, None
        if hook:
            hook()
        if etag != (str(self.version) if self.data else None):
            raise self.Changed
        self.data, self.version = data, self.version + 1


@pytest.fixture
def pcs(tmp_path, monkeypatch):
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[init]\ndefaultBranch=main\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    out = []
    for n in ("a", "b"):
        code = tmp_path / n  # the public code repository around learning/
        code.mkdir()
        git(code, "init", "-q")
        (code / ".gitignore").write_text("learning/\nlearning-backup-*/\n")
        (code / "learning").mkdir()
        for f in ("lessons", "history", "profile"):
            (code / "learning" / f"{f}.md").write_text(f"# {f}\nstart\n")
        out.append(code)
    return out


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@x", *map(str, args)], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout.strip()


def add(pc, name, text):
    with (pc / "learning" / name).open("a") as f:
        f.write(text + "\n")


def read(pc, name="lessons.md"):
    return (pc / "learning" / name).read_text()


def good(lines):
    assert lines == ["OK  learning  ->  in sync with the private storage"], lines


def test_both_ways(pcs):
    a, b = pcs
    store = Store()
    add(a, "lessons.md", "from a")
    good(ls.sync(a, store))
    add(b, "lessons.md", "from b")
    good(ls.sync(b, store))
    good(ls.sync(a, store))
    assert read(a) == read(b) and "from a" in read(a) and "from b" in read(a)
    assert list(b.glob("learning-backup-*"))  # b joined later: its files were kept aside
    version = store.version
    good(ls.sync(a, store))
    assert store.version == version  # nothing new, nothing sent
    for pc in pcs:
        assert git(pc, "status", "--porcelain") == "?? .gitignore"
        assert git(pc, "for-each-ref") == ""  # no commit in the code repository


def test_correcting_and_deleting_a_lesson_reaches_the_other_pc(pcs):
    a, b = pcs
    store = Store()
    for n in range(6):
        add(a, "lessons.md", f"lesson {n}")
    ls.sync(a, store), ls.sync(b, store)
    p = a / "learning" / "lessons.md"
    p.write_text(read(a).replace("lesson 1\n", "").replace("lesson 2", "lesson two"))
    good(ls.sync(a, store))
    add(b, "lessons.md", "new on b")
    good(ls.sync(b, store))
    assert "lesson 1" not in read(b) and "lesson two" in read(b) and "new on b" in read(b)


def test_someone_writes_at_the_same_moment(pcs):
    a, b = pcs
    store = Store()
    ls.sync(a, store), ls.sync(b, store)
    add(a, "lessons.md", "from a")
    add(b, "history.md", "from b")
    store.before_put = lambda: good(ls.sync(b, store))
    good(ls.sync(a, store))
    good(ls.sync(b, store))
    assert "from a" in read(b) and "from b" in read(a, "history.md")


def test_no_storage_or_no_internet_keeps_everything_here(pcs, monkeypatch):
    a = pcs[0]
    monkeypatch.setattr(ls, "_store", lambda: None)
    assert "not set up" in ls.sync(a)[0]

    class Down(Store):
        def get_bytes(self, key):
            raise OSError("no internet")
    add(a, "lessons.md", "mine")
    assert "WARNING" in ls.sync(a, Down())[0] and "mine" in read(a)
    good(ls.sync(a, Store()))


def test_old_github_repository_is_taken_in_and_then_unlinked(pcs, tmp_path):
    a, b = pcs
    old = tmp_path / "old.git"
    git(tmp_path, "init", "-q", "--bare", old)
    shutil.rmtree(a / "learning")
    git(tmp_path, "clone", "-q", old, a / "learning")
    add(a, "lessons.md", "first")
    git(a / "learning", "add", "-A")
    git(a / "learning", "commit", "-q", "-m", "x")
    git(a / "learning", "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", old, tmp_path / "c")
    (tmp_path / "c" / "profile.md").write_text("edited elsewhere\n")
    git(tmp_path / "c", "add", "-A")
    git(tmp_path / "c", "commit", "-q", "-m", "y")
    git(tmp_path / "c", "push", "-q", "origin", "main")
    sent = git(old, "rev-parse", "main")
    add(a, "lessons.md", "from a")
    assert "WARNING" in ls.sync(a, type("Down", (Store,), {"put_bytes": lambda *x: 1 / 0})())[0]
    assert git(a / "learning", "remote") == "origin"  # still linked until it is safe elsewhere
    good(ls.sync(a, Store()))
    assert git(a / "learning", "remote") == "" and git(old, "rev-parse", "main") == sent
    assert "from a" in read(a) and "edited elsewhere" in read(a, "profile.md")


def test_daily_update_reports_a_failed_sync(pcs, monkeypatch):
    a = pcs[0]
    store = Store()
    monkeypatch.setattr(up, "pc_name", lambda: "PC")
    monkeypatch.setattr(up, "update_code", lambda root: ["OK  update  ->  x"])
    monkeypatch.setattr(ls, "_store", lambda: type("Down", (Store,), {"get_bytes": lambda *x: 1 / 0})())
    up.update(a)
    assert "WARNING  learning" in read(a, "status/PC.txt")
    monkeypatch.setattr(ls, "_store", lambda: store)
    good(up.update(a)[1:])
    assert "last time: WARNING" in read(a, "status/PC.txt")
