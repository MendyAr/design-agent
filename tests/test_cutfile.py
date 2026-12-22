"""Tests for the laser cut file workflow (dtf.py cut-file). Run: python -m pytest -q"""
import os
import re
import sys

import cv2
import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dtf_designer import cutfile  # noqa: E402
from dtf_designer.cli import main  # noqa: E402


def _ring(tmp_path, name="ring.png"):
    """Black disc, radius 200 px, with a hole of radius 80, on transparent."""
    big = np.zeros((2000, 2400), np.uint8)
    cv2.circle(big, (1200, 1000), 800, 255, -1)
    cv2.circle(big, (1200, 1000), 320, 0, -1)
    alpha = cv2.resize(big, (600, 500), interpolation=cv2.INTER_AREA)
    arr = np.zeros((500, 600, 4), np.uint8)
    arr[..., 3] = alpha
    p = tmp_path / name
    Image.fromarray(arr, "RGBA").save(p)
    return p


def _radii(points):
    c = (points.min(axis=0) + points.max(axis=0)) / 2
    return np.hypot(*(points - c).T)


def _dxf(path):
    """[(layer, colour, closed, points)] read back from the file."""
    rows = path.read_text(encoding="ascii").split("\n")
    pairs = list(zip([r.strip() for r in rows[0::2]], [r.strip() for r in rows[1::2]]))
    out, kind = [], None
    for code, value in pairs:
        if code == "0":
            kind = value
            if kind == "POLYLINE":
                out.append([None, None, False, []])
        elif kind == "POLYLINE" and code in ("8", "62", "70"):
            out[-1][{"8": 0, "62": 1, "70": 2}[code]] = value == "1" if code == "70" else value
        elif kind == "VERTEX" and code == "10":
            out[-1][3].append([float(value)])
        elif kind == "VERTEX" and code == "20":
            out[-1][3][-1].append(float(value))
    return [(a, b, c, np.array(p)) for a, b, c, p in out]


def test_true_size_and_hole_first(tmp_path):
    lines, info = cutfile.build(_ring(tmp_path), (4, 0))
    assert len(lines) == 2
    hole, outer = (_radii(ln.points) for ln in lines)
    assert abs(outer - 20).max() < 0.06
    assert abs(hole - 8).max() < 0.06
    assert info["size_mm"] == pytest.approx((40, 40), abs=0.05)
    assert len(lines[1].points) < 200


def test_plain_background_jpg_gives_the_same(tmp_path):
    rgba = Image.open(_ring(tmp_path))
    flat = Image.new("RGB", rgba.size, (250, 250, 250))
    flat.paste((190, 150, 110), mask=rgba.split()[3])
    p = tmp_path / "ring.jpg"
    flat.save(p, quality=60)
    lines, _ = cutfile.build(p, (4, 0))
    assert len(lines) == 2
    assert abs(_radii(lines[1].points) - 20).max() < 0.12


def test_busy_background_is_refused(tmp_path):
    p = tmp_path / "noise.png"
    Image.fromarray(np.random.default_rng(0).integers(0, 255, (80, 80, 3), np.uint8)).save(p)
    with pytest.raises(ValueError, match="background"):
        cutfile.build(p, (4, 0))


def test_size_comes_from_dpi_or_is_required(tmp_path):
    p = _ring(tmp_path)
    with pytest.raises(ValueError, match="--size"):
        cutfile.build(p)
    Image.open(p).save(p, dpi=(300, 300))
    _, info = cutfile.build(p)
    assert info["art_mm"][0] == pytest.approx(400 / 300 * 25.4, abs=0.15)


def test_offset_and_engrave(tmp_path):
    lines, info = cutfile.build(_ring(tmp_path), (4, 0), offset_mm=3, engrave=True)
    assert [ln.layer for ln in lines] == ["ENGRAVE", "ENGRAVE", "CUT"]
    assert abs(_radii(lines[-1].points) - 23).max() < 0.12
    assert info["art_mm"][0] == pytest.approx(40, abs=0.05)
    # offset grows the material: the hole gets smaller
    lines, _ = cutfile.build(_ring(tmp_path), (4, 0), offset_mm=1)
    assert abs(_radii(lines[0].points) - 7).max() < 0.12
    lines, _ = cutfile.build(_ring(tmp_path), (4, 0), holes=False)
    assert len(lines) == 1


def test_line_drawing_becomes_separate_parts(tmp_path):
    big = np.full((1600, 3200), 255, np.uint8)
    for x in (800, 2400):  # line 24 px wide after scaling back: 6
        cv2.circle(big, (x, 800), 600, 0, 24)
    p = tmp_path / "drawing.png"
    Image.fromarray(cv2.resize(big, (800, 400), interpolation=cv2.INTER_AREA)).save(p)
    lines, _ = cutfile.build(p, (0, 3), source="lines")
    assert len(lines) == 2  # not four: one cut per area, in the middle of the line
    for ln in lines:
        r = _radii(ln.points)
        assert abs(r - 15).max() < 0.15
    assert lines[0].points[:, 0].max() < lines[1].points[:, 0].min()


def test_specks_are_dropped(tmp_path):
    p = _ring(tmp_path)
    arr = np.array(Image.open(p))
    arr[5:9, 5:9, 3] = 255                # 0.4 mm dot
    arr[250:253, 420:423, 3] = 0          # pinhole in the ring
    Image.fromarray(arr, "RGBA").save(p)
    lines, info = cutfile.build(p, (0, 4.9))
    assert len(lines) == 2 and info["dropped"] == 2


def test_smoothing_hairs_away_keeps_the_scale(tmp_path):
    p = _ring(tmp_path)
    arr = np.array(Image.open(p))
    arr[249:251, 40:560, 3] = 255         # hairs sticking out 60 px on both sides
    Image.fromarray(arr, "RGBA").save(p)
    for offset in (0, 2):                 # 520 px = 52 mm, the disc stays 40 mm
        lines, _ = cutfile.build(p, (5.2, 0), offset_mm=offset, smooth_mm=1.0, holes=False)
        assert np.ptp(lines[0].points[:, 1]) == pytest.approx(40 + 2 * offset, abs=0.3)


def test_mirror(tmp_path):
    arr = np.zeros((200, 300, 4), np.uint8)
    arr[20:180, 20:60, 3] = 255
    arr[140:180, 20:280, 3] = 255         # an L
    p = tmp_path / "l.png"
    Image.fromarray(arr, "RGBA").save(p)

    def tall_side(mirror):
        pts = cutfile.build(p, (5, 0), mirror=mirror)[0][0].points
        return pts[pts[:, 1] < 5][:, 0].mean()
    assert tall_side(False) < 10 and tall_side(True) > 40


def test_copies_fill_rows(tmp_path):
    lines, _ = cutfile.build(_ring(tmp_path), (4, 0))
    out, per_row = cutfile.lay_out(lines, 5, 2, 126)   # 3 x 40 + 2 x 2 = 124 mm
    assert per_row == 3 and len(out) == 10
    every = np.concatenate([ln.points for ln in out])
    assert every.max(axis=0) == pytest.approx((124, 82), abs=0.2)
    with pytest.raises(ValueError, match="wider"):
        cutfile.lay_out(lines, 2, 2, 30)


def test_files_agree_and_nothing_is_overwritten(tmp_path, capsys):
    src = _ring(tmp_path)
    args = ["cut-file", str(src), "--name", "טבעת", "-o", str(tmp_path), "--size", "4", "0",
            "--offset", "3", "--engrave", "--format", "dxf,plt,svg", "--preview", str(tmp_path / "p.png")]
    assert main(args) == 0
    assert "OK  cut-file" in capsys.readouterr().out
    shapes = _dxf(tmp_path / "טבעת.dxf")
    assert [(s[0], s[1], s[2]) for s in shapes] == [("ENGRAVE", "5", True)] * 2 + [("CUT", "1", True)]
    dxf = np.concatenate([s[3] for s in shapes])
    assert np.ptp(dxf, axis=0) == pytest.approx((46, 46), abs=0.2)
    plt = (tmp_path / "טבעת.plt").read_text()
    xy = [list(map(int, m.split(","))) for m in re.findall(r"P[UD]([\d,]+);", plt)]
    pts = np.array([v for row in xy for v in row]).reshape(-1, 2) / 40
    assert np.ptp(pts, axis=0) == pytest.approx(np.ptp(dxf, axis=0), abs=0.05)
    assert Image.open(tmp_path / "p.png").size[0] > 500
    assert main(args) == 2  # name taken


def test_dxf_opens_in_a_real_reader(tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    cutfile.cut_file(_ring(tmp_path), "r", tmp_path, size_cm=(4, 0))
    doc = ezdxf.readfile(tmp_path / "r.dxf")
    assert doc.dxfversion == "AC1009" and not doc.audit().errors
    assert all(e.is_closed for e in doc.modelspace())
