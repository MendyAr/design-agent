"""Tests for saving on another computer (finish --to, send). Run: python -m pytest -q"""
import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dtf_designer import cli, costs, library, send, settings  # noqa: E402
from dtf_designer.core import save_rgba  # noqa: E402


@pytest.fixture
def net(tmp_path, monkeypatch):
    """Two folders stand in for the computers; renaming one away = switched off."""
    here, there = tmp_path / "old", tmp_path / "new"
    here.mkdir(), there.mkdir()
    conf = tmp_path / "settings.json"
    conf.write_text(json.dumps({"ready_dir": str(here), "library_dir": str(tmp_path / "library"),
                                "computers": {"new": str(there)}}), encoding="utf-8")
    monkeypatch.setattr(settings, "SETTINGS_FILE", conf)
    monkeypatch.setattr(settings, "TEMP_DIR", tmp_path / "temp")
    monkeypatch.setattr(settings, "LEGACY_ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(send, "OUTBOX_DIR", tmp_path / "outbox")
    monkeypatch.setattr(costs, "record_design", lambda *a, **k: None)
    arr = np.zeros((60, 80, 4), dtype=np.uint8)
    arr[10:30, 20:50] = (200, 50, 50, 255)
    art = tmp_path / "temp" / "job" / "in.png"
    save_rgba(arr, art)
    return tmp_path, here, there, art


def names(d):
    return sorted(p.name for p in d.iterdir())


def test_finish_to_saves_only_there(net, capsys):
    tmp, here, there, art = net
    assert cli.main(["finish", str(art), "--name", "לב", "--to", "new"]) == 0
    assert names(there) == ["לב.png"] and names(here) == []
    assert names(tmp / "outbox" / "new") == []
    assert "OK  send" in capsys.readouterr().out
    assert library.load()[0]["final"] == str(there / "לב.png")
    assert cli.main(["finish", str(art), "--name", "לב", "--to", "new"]) == 2  # name taken there


def test_finish_without_to_stays_here(net):
    _, here, there, art = net
    assert cli.main(["finish", str(art), "--name", "a"]) == 0
    assert names(here) == ["a.png"] and names(there) == []


def test_waits_while_off_and_goes_later(net, capsys):
    tmp, _, there, art = net
    there.rename(tmp / "off")
    assert cli.main(["finish", str(art), "--name", "a", "--to", "new"]) == 0
    assert "WAITING" in capsys.readouterr().out
    assert names(tmp / "outbox" / "new") == ["a.png"]
    (tmp / "off").rename(there)
    (there / "a.png").write_bytes(b"someone else's")
    assert cli.main(["clean-work"]) == 0
    assert names(there) == ["a.png", "a_2.png"] and names(tmp / "outbox" / "new") == []
    assert (there / "a.png").read_bytes() == b"someone else's"


def test_broken_copy_keeps_the_design(net, monkeypatch):
    tmp, here, there, _ = net
    f = here / "a.png"
    f.write_bytes(b"x" * 100)

    def cut(src, dst):
        open(dst, "wb").write(b"x")
        raise OSError("network name no longer available")

    send.queue(f, "new")
    monkeypatch.setattr(send.shutil, "copyfile", cut)
    assert send.send_waiting()[0].path is None
    assert names(there) == [] and names(tmp / "outbox" / "new") == ["a.png"]


def test_send_existing_and_unknown_computer(net):
    _, here, there, art = net
    (here / "a.png").write_bytes(b"x")
    assert cli.main(["send", str(here / "a.png"), "--to", "new"]) == 0
    assert names(there) == ["a.png"] and names(here) == ["a.png"]
    assert cli.main(["finish", str(art), "--name", "b", "--to", "laser"]) == 2
    assert cli.main(["finish", str(art), "--name", "b", "--to", "new", "-o", str(here)]) == 2


def test_set_tests_the_folder_first(net):
    tmp, here, _, _ = net
    assert cli.main(["send", "--set", "laser", str(tmp / "missing")]) == 2
    assert "laser" not in send.computers()
    assert cli.main(["send", "--set", "laser", str(here)]) == 0
    assert send.computers()["laser"] == here and "new" in send.computers()
    assert settings.ready_dir() == here and names(here) == []
