"""Tests for tidying temp/ and the library (storage.py). Run: python -m pytest -q"""
import json
import os
import sys
import time

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dtf_designer import cli, library, settings, storage  # noqa: E402
from dtf_designer.core import load_rgba, save_rgba  # noqa: E402


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """A project folder of its own: temp/, library/ and ready/."""
    ready = tmp_path / "ready"
    ready.mkdir()
    conf = {"ready_dir": str(ready), "library_dir": str(tmp_path / "library")}
    monkeypatch.setattr(storage, "MAX_SIDE", 400)  # small pictures keep the tests quick
    monkeypatch.setattr(settings, "TEMP_DIR", tmp_path / "temp")
    monkeypatch.setattr(settings, "LEGACY_ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(settings, "load_settings", lambda path=None: conf)
    from dtf_designer import costs
    monkeypatch.setattr(costs, "record_design", lambda *a, **k: None)
    (tmp_path / "temp" / "job").mkdir(parents=True)
    return tmp_path


def art(path, side=200):
    """A disc with a colour ramp, transparent around it."""
    y, x = np.mgrid[0:side, 0:side]
    arr = np.zeros((side, side, 4), np.uint8)
    arr[..., 0], arr[..., 1] = x * 255 // side, y * 255 // side
    arr[..., 2] = np.random.default_rng(1).integers(0, 60, (side, side))  # like a real picture, not free to pack
    arr[..., 3] = ((x - side / 2) ** 2 + (y - side / 2) ** 2 < (side * 0.45) ** 2) * 255
    path.parent.mkdir(parents=True, exist_ok=True)
    save_rgba(arr, path)
    return path


def upscale(src, out, side=600):
    """Stand-in for the billed upscale, noted the way the command notes it."""
    Image.fromarray(load_rgba(src)).resize((side, side)).save(out)
    storage.note("upscale", out, [src])
    return out


def age(folder, days):
    t = time.time() - days * 86400
    for p in folder.rglob("*"):
        if p.is_file() and p.name != storage.STEPS_FILE:
            os.utime(p, (t, t))
    for s in folder.rglob(storage.STEPS_FILE):
        rows = [json.loads(x) for x in s.read_text(encoding="utf-8").splitlines()]
        for r in rows:
            r["time"] -= days * 86400 - 1
        s.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def names(folder):
    return sorted(p.name for p in folder.iterdir() if p.name != storage.STEPS_FILE)


def test_a_job_in_use_is_left_alone(pc):
    job = pc / "temp" / "job"
    upscale(art(job / "ai.png"), job / "up.png")
    storage.tidy()
    assert names(job) == ["ai.png", "up.png"]


def test_idle_job_drops_upscale_and_keeps_the_ai_picture_exactly(pc):
    job = pc / "temp" / "job"
    before = load_rgba(art(job / "ai.png"))
    upscale(job / "ai.png", job / "up.png")
    age(job, 3)
    old = (job / "ai.png").stat().st_mtime
    storage.tidy()
    assert names(job) == ["ai.webp"]
    after = load_rgba(job / "ai.png")  # the old name still opens it
    seen = before[..., 3] > 0
    assert np.array_equal(before[..., 3], after[..., 3]) and np.array_equal(before[seen], after[seen])
    assert abs((job / "ai.webp").stat().st_mtime - old) < 1  # its 30 days go on


def test_big_file_nobody_noted_is_shrunk_not_deleted(pc):
    job = pc / "temp" / "job"
    art(job / "handmade.png", 600)
    age(job, 3)
    storage.tidy()
    assert names(job) == ["handmade.webp"]
    assert Image.open(job / "handmade.webp").size == (400, 400)


def test_upscale_is_kept_small_when_its_source_is_gone_or_changed(pc):
    job = pc / "temp" / "job"
    upscale(art(job / "a.png"), job / "a_up.png")
    upscale(art(job / "b.png"), job / "b_up.png")
    (job / "a.png").unlink()
    age(job, 3)
    t = time.time() - 2.5 * 86400
    os.utime(job / "b.png", (t, t))  # b was drawn again after its upscale
    storage.tidy()
    assert names(job) == ["a_up.webp", "b.webp", "b_up.webp"]


def test_rebuild_repeats_the_steps(pc, monkeypatch, capsys):
    from dtf_designer import workflows
    job = pc / "temp" / "job"
    upscale(art(job / "ai.png"), job / "up.png")
    assert cli.main(["run", "outline", "-i", str(job / "up.png"), "-o", str(job / "line.png"), "--width", "9"]) == 0
    want = load_rgba(job / "line.png")
    age(job, 3)
    storage.tidy()
    assert names(job) == ["ai.webp"]
    assert cli.main(["run", "grayscale", "-i", str(job / "line.png"), "-o", str(job / "g.png")]) == 2
    assert "rebuild" in capsys.readouterr().err
    monkeypatch.setattr(workflows, "ai_upscale", lambda s, o: upscale(s, o))
    assert cli.main(["rebuild", str(job / "line.png")]) == 0
    assert np.array_equal(load_rgba(job / "line.png"), want)


def test_free_files_go_but_a_frame_used_directly_stays(pc):
    job = pc / "temp" / "job"
    v = job / "video"
    for n in ("01", "02", "03"):
        storage.note("frame", art(v / f"{n}.png"))
    (v / "clip.mp4").write_bytes(b"x" * 100)
    storage.note("video", v / "clip.mp4")
    storage.note("sheet", art(v / "sheet.png"), [])
    storage.note("fal", art(job / "redraw_1.png"), [v / "02.png"])
    storage.note("fal", art(job / "redraw_2.png"), [v / "02.png"])
    storage.note("green_to_alpha", art(job / "cut.png"), [job / "redraw_1.png"])
    age(job, 3)
    storage.tidy()
    assert names(v) == ["02.webp"]
    assert names(job) == ["cut.webp", "redraw_2.webp", "video"]  # the option not picked was paid for


def test_crop_drops_the_video_and_finish_the_frames(pc):
    job = pc / "temp" / "job"
    v = job / "video"
    for n in ("01", "02"):
        storage.note("frame", art(v / f"{n}.png"))
    (v / "clip.mp4").write_bytes(b"x")
    storage.note("video", v / "clip.mp4")
    storage.note("sheet", art(v / "sheet.png"), [])
    assert cli.main(["run", "crop", "-i", str(v / "01.png"), "-o", str(job / "crop.png"),
                     "--left", "10", "--top", "10", "--right", "90", "--bottom", "90"]) == 0
    assert names(v) == ["01.png", "02.png", "sheet.png"]
    upscale(job / "crop.png", job / "up.png")
    assert cli.main(["finish", str(job / "up.png"), "--name", "עיגול"]) == 0
    assert not v.exists() and names(job) == ["crop.png"]
    assert max(Image.open(pc / "ready" / "עיגול.png").size) > 500  # the final is untouched
    e = library.load()[0]
    assert e["file"] == "design/עיגול.webp"
    assert max(Image.open(library.path_of(e)).size) == 400


def test_halftone_design_keeps_the_picture_before_the_dots(pc):
    job = pc / "temp" / "job"
    upscale(art(job / "ai.png"), job / "up.png")
    assert cli.main(["run", "halftone", "-i", str(job / "up.png"), "-o", str(job / "dots.png"), "--cell", "24"]) == 0
    assert cli.main(["finish", str(job / "dots.png"), "--name", "dots"]) == 0
    e = library.load()[0]
    assert (library.library_dir() / e["before_dots"]).is_file()
    library.remove(e["id"])
    assert not list((library.library_dir() / "design").iterdir())


def test_received_pictures_are_never_shrunk(pc):
    p = art(pc / "temp" / "received" / "photo.png", 600)
    age(p.parent, 3)
    storage.tidy()
    assert Image.open(p.with_suffix(".webp")).size == (600, 600)


def test_cap_deletes_oldest_first_and_never_recent_work(pc):
    settings.load_settings()["temp_max_mb"] = 0.0015
    job = pc / "temp" / "job"
    for n, d in (("old", 9), ("mid", 6), ("new", 0)):
        p = job / f"{n}.txt"
        p.write_bytes(b"x" * 1000)
        t = time.time() - d * 86400
        os.utime(p, (t, t))
    storage.tidy()
    assert names(job) == ["new.txt"]


def test_old_library_designs_shrink_only_while_the_final_exists(pc):
    a = art(pc / "ready" / "a.png", 600)
    b = art(pc / "b.png", 600)
    library.add(a, "design", "a")
    library.add(b, "design", "b")
    storage.tidy()
    assert [e["file"] for e in library.load()] == ["design/a.webp", "design/b.png"]
    assert a.is_file() and names(library.library_dir() / "design") == ["a.webp", "b.png"]


def test_clean_work_now_for_one_job(pc):
    job = pc / "temp" / "job"
    upscale(art(job / "ai.png"), job / "up.png")
    art(pc / "temp" / "other" / "x.png")
    assert cli.main(["clean-work", "--now", "job"]) == 0
    assert names(job) == ["ai.webp"] and names(pc / "temp" / "other") == ["x.png"]
    assert cli.main(["clean-work", "--now", "../x"]) == 2


def test_models_get_a_png_even_from_a_compressed_file(pc):
    p = art(pc / "temp" / "job" / "ai.png")
    age(p.parent, 3)
    storage.tidy()
    with storage.as_png(p) as send:
        assert Image.open(send).format == "PNG"


def test_project_inside_the_finished_folder_is_still_tidied(pc):
    settings.load_settings()["ready_dir"] = str(pc)
    job = pc / "temp" / "job"
    upscale(art(job / "ai.png"), job / "up.png")
    age(job, 3)
    storage.tidy()
    assert names(job) == ["ai.webp"]


def test_a_design_added_while_the_library_shrinks_is_not_lost(pc, monkeypatch):
    a = art(pc / "ready" / "a.png", 600)
    library.add(a, "design", "a")
    real = storage.write_compact

    def slow(src, target, side):
        monkeypatch.setattr(storage, "write_compact", real)
        library.add(pc / "ready" / "a.png", "design", "meanwhile")
        return real(src, target, side)

    monkeypatch.setattr(storage, "write_compact", slow)
    library.compact_designs()
    assert [e["name"] for e in library.load()] == ["a", "meanwhile"]
    assert library.load()[0]["file"] == "design/a.webp"
