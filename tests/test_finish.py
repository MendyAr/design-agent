"""Tests for the final-touch workflow (dtf.py finish). Run: python -m pytest -q"""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dtf_designer import operations  # noqa: F401,E402
from dtf_designer.core import load_rgba, save_rgba  # noqa: E402
from dtf_designer.workflows import clean_name, finish, measure_margins  # noqa: E402


def _art(tmp_path):
    arr = np.zeros((60, 80, 4), dtype=np.uint8)
    arr[10:30, 20:50] = (200, 50, 50, 255)
    arr[5, 5, 3] = 8          # faint speck: below the threshold, must be cropped away
    p = tmp_path / "in.png"
    save_rgba(arr, p)
    return p


def test_finish_crops_to_one_pixel_and_uses_hebrew_name(tmp_path):
    out = finish(_art(tmp_path), "לב אדום", tmp_path)
    assert out.name == "לב אדום.png"
    res = load_rgba(out)
    assert res.shape[:2] == (22, 32)
    assert measure_margins(res) == (1, 1, 1, 1)


def test_finish_never_overwrites(tmp_path):
    src = _art(tmp_path)
    finish(src, "לב", tmp_path)
    with pytest.raises(ValueError):
        finish(src, "לב", tmp_path)


def test_finish_writes_preview(tmp_path):
    prev = tmp_path / "prev.png"
    finish(_art(tmp_path), "כוכב", tmp_path, preview=prev)
    assert load_rgba(prev)[..., 3].min() == 255


def test_clean_name_strips_windows_bad_chars():
    assert clean_name('  מיקי: יושב?.png ') == "מיקי יושב"
    with pytest.raises(ValueError):
        clean_name(" ?? ")


def test_finish_scales_to_size_in_cm_at_300_dpi(tmp_path):
    out = finish(_art(tmp_path), "לב גדול", tmp_path, size_cm=(10, 0))
    res = load_rgba(out)
    assert measure_margins(res) == (1, 1, 1, 1)
    # design 30x20 px -> 10 cm wide at 300 DPI = 1181 px (+2 margin)
    assert abs(res.shape[1] - 2 - 1181) <= 2
    assert abs(res.shape[0] - 2 - 787) <= 2


def test_finish_grow_only_never_shrinks(tmp_path):
    out = finish(_art(tmp_path), "קטן", tmp_path, size_cm=(0.1, 0.1), grow_only=True)
    assert load_rgba(out).shape[:2] == (22, 32)
    out = finish(_art(tmp_path), "גדל", tmp_path, size_cm=(20, 20), grow_only=True)
    res = load_rgba(out)
    assert abs(max(res.shape[:2]) - 2 - 2362) <= 2


def test_bleed_colors_keeps_alpha_and_fills_transparent_rgb():
    from dtf_designer.workflows import bleed_colors
    arr = np.zeros((20, 20, 4), dtype=np.uint8)
    arr[5:15, 5:15] = (200, 10, 10, 255)
    out = bleed_colors(arr)
    assert np.array_equal(out[..., 3], arr[..., 3])
    assert np.abs(out[0, 0, :3].astype(int) - (200, 10, 10)).max() <= 2


def test_clean_work_removes_only_old_files(tmp_path):
    import time
    from dtf_designer.workflows import clean_work
    old = tmp_path / "old.png"; new = tmp_path / "new.png"
    old.write_bytes(b"x"); new.write_bytes(b"x")
    t = time.time() - 10 * 86400
    os.utime(old, (t, t))
    removed = clean_work(7, tmp_path)
    assert removed == [old] and new.exists() and not old.exists()


def test_clean_work_job_removes_one_request_folder(tmp_path):
    from dtf_designer.workflows import clean_work
    (tmp_path / "job_a").mkdir(); (tmp_path / "job_b").mkdir()
    (tmp_path / "job_a" / "1.png").write_bytes(b"x")
    (tmp_path / "job_b" / "1.png").write_bytes(b"x")
    removed = clean_work(work_dir=tmp_path, job="job_a")
    assert len(removed) == 1 and not (tmp_path / "job_a").exists() and (tmp_path / "job_b").exists()
    with pytest.raises(ValueError):
        clean_work(work_dir=tmp_path, job="../job_b")


def test_clean_work_covers_all_temp_but_never_ready_or_library(tmp_path, monkeypatch):
    import time
    from dtf_designer import workflows, settings
    temp = tmp_path / "temp"
    ready = temp / "ready_here"
    lib = tmp_path / "lib"
    old = time.time() - 31 * 86400
    files = {
        "received": temp / "received" / "photo.jpg",
        "work": temp / "job" / "step1.png",
        "loose": temp / "fal_1.png",
        "ready": ready / "final.png",
        "lib": lib / "design" / "final.png",
        "recent": temp / "job2" / "new.png",
    }
    for k, f in files.items():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
        if k != "recent":
            os.utime(f, (old, old))
    monkeypatch.setattr(settings, "load_settings",
                        lambda path=None: {"ready_dir": str(ready), "library_dir": str(lib)})
    removed = workflows.clean_work(work_dir=temp)  # default 30 days
    assert set(removed) == {files["received"], files["work"], files["loose"]}
    assert files["ready"].exists() and files["lib"].exists() and files["recent"].exists()
    assert (temp / "received").is_dir() and not (temp / "job").exists()


def test_clean_work_job_cannot_remove_received(tmp_path):
    from dtf_designer.workflows import clean_work
    (tmp_path / "received").mkdir()
    with pytest.raises(ValueError):
        clean_work(work_dir=tmp_path, job="received")


def test_ready_dir_defaults_to_downloads(monkeypatch, tmp_path):
    from dtf_designer import settings
    monkeypatch.setattr(settings, "load_settings", lambda path=None: {"downloads_dir": str(tmp_path)})
    assert settings.ready_dir() == tmp_path


# --- film width -------------------------------------------------------------

def _film(monkeypatch, tmp_path, line, conf=None):
    from dtf_designer import settings
    profile = tmp_path / "profile.md"
    profile.write_text(f"## Their printing\n{line}\n- Default size: 20 x 20 cm\n", encoding="utf-8")
    monkeypatch.setattr(settings, "PROFILE_FILE", profile)
    monkeypatch.setattr(settings, "load_settings", lambda path=None: conf or {})
    return settings


@pytest.mark.parametrize("line, conf, expected", [
    ("- Max design width on the film (cm): 59", None, 59),
    ("- **Max design width on the film (cm):** 58,5 (note)", None, 58.5),
    ("- Max design width on the film (cm): 59", {"film_max_cm": 40}, 40),
    ("- Max design width on the film (cm): TODO (film is 60)", None, None),
    ("- something else 80 cm", None, None),
])
def test_film_limit_comes_from_profile_or_settings(monkeypatch, tmp_path, line, conf, expected):
    assert _film(monkeypatch, tmp_path, line, conf).film_max_cm() == expected


def test_film_width_is_a_hint_and_never_stops_a_design(monkeypatch, tmp_path, capsys):
    from dtf_designer import cli, costs
    _film(monkeypatch, tmp_path, "- Max design width on the film (cm): 5")
    monkeypatch.setattr(costs, "record_design", lambda *a, **k: None)
    src = str(_art(tmp_path))  # 30x20 px, so 3:2

    def run(name, *size):
        assert cli.main(["finish", src, "--name", name, "-o", str(tmp_path), "--no-library",
                         "--size", *size]) == 0
        assert (tmp_path / f"{name}.png").exists()
        return capsys.readouterr().out

    assert "NOTE" in (out := run("big", "12", "0")) and "--size 0 5" in out
    assert "NOTE" not in run("along", "0", "5")  # 7.5 x 5: the long side runs along the film


def test_size_with_other_proportions_never_stretches(tmp_path):
    out = finish(_art(tmp_path), "fit", tmp_path, size_cm=(10, 10))  # art is 3:2
    h, w = (n - 2 for n in load_rgba(out).shape[:2])
    assert abs(w - 1181) <= 2 and abs(w / h - 1.5) < 0.01
