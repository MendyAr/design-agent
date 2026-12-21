"""Tests for `dtf.py video` (frames from a video file) and the crop operation."""
import os
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from dtf_designer.registry import get  # noqa: E402
from dtf_designer.video import is_url, pick_frames, video_frames  # noqa: E402


def _make_video(path: Path, fps: int = 10, seconds: int = 4) -> list:
    """Checkerboard video; frames are blurred except around 1.0s and 3.0s."""
    w, h = 160, 120
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (w, h))
    if not vw.isOpened():
        pytest.skip("OpenCV cannot write test videos here")
    yy, xx = np.mgrid[0:h, 0:w]
    board = ((((xx // 8) + (yy // 8)) % 2) * 255).astype(np.uint8)
    frame = cv2.cvtColor(board, cv2.COLOR_GRAY2BGR)
    blurred = cv2.GaussianBlur(frame, (0, 0), 6)
    sharp_at = {fps * 1, fps * 3}
    for i in range(fps * seconds):
        vw.write(frame if i in sharp_at else blurred)
    vw.release()
    return sorted(s / fps for s in sharp_at)


def test_is_url():
    assert is_url("https://vt.tiktok.com/abc/")
    assert not is_url("C:/Users/x/video.mp4")


def test_pick_frames_spreads_and_orders():
    scores = [(0.0, 1), (0.1, 9), (0.2, 8), (2.0, 7), (2.1, 6)]
    assert pick_frames(scores, 2, 0.5) == [(0.1, 9), (2.0, 7)]


def test_pick_frames_covers_every_part():
    # the sharpest frames are all at the start; the end must still get a pick
    scores = [(t / 10, 100 - t) for t in range(0, 30)] + [(t / 10, 5) for t in range(30, 60)]
    picks = pick_frames(scores, 4, 0.3, duration=6.0)
    assert len(picks) == 4
    assert max(t for t, _ in picks) >= 4.5


def test_video_frames_finds_sharp_frames(tmp_path):
    vid = tmp_path / "clip.avi"
    sharp = _make_video(vid)
    info = video_frames(str(vid), tmp_path / "out", n=2, every=0.1, min_gap=0.5)
    times = [f["time"] for f in info["frames"]]
    assert times == pytest.approx(sharp, abs=0.01)
    for f in info["frames"]:
        assert Image.open(f["file"]).size == (160, 120)
    assert Path(info["sheet"]).exists()


def test_video_cli(tmp_path):
    vid = tmp_path / "clip.avi"
    _make_video(vid)
    out = tmp_path / "frames"
    r = subprocess.run([sys.executable, str(ROOT / "dtf.py"), "video", str(vid), "-o", str(out), "-n", "3"],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK  video" in r.stdout
    assert (out / "01.png").exists() and (out / "sheet.png").exists()


def test_video_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        video_frames(str(tmp_path / "nope.mp4"), tmp_path / "o")


def test_crop_percent():
    arr = np.zeros((100, 200, 4), np.uint8)
    arr[20:60, 50:150] = 255
    out = get("crop").fn(arr, left=25, top=20, right=75, bottom=60)
    assert out.shape == (40, 100, 4)
    assert out.min() == 255


def test_crop_rejects_bad_box():
    arr = np.zeros((10, 10, 4), np.uint8)
    with pytest.raises(ValueError):
        get("crop").fn(arr, left=60, right=40)


def test_remove_specks_drops_small_pieces():
    arr = np.zeros((200, 200, 4), np.uint8)
    arr[50:150, 50:150] = (60, 100, 255, 255)   # main shape
    arr[10:14, 10:14] = (60, 100, 255, 255)     # small dot
    out = get("remove_specks").fn(arr, min_pct=2, grow=2)
    assert out[12, 12, 3] == 0
    assert out[100, 100, 3] == 255


def test_remove_specks_green_fringe_detaches_and_recolours():
    arr = np.zeros((200, 200, 4), np.uint8)
    arr[50:150, 50:150] = (60, 100, 255, 255)
    arr[95:105, 150:170] = (70, 170, 180, 255)  # teal bridge to a dot
    arr[95:105, 170:176] = (60, 100, 255, 255)  # dot only touching through the bridge
    out = get("remove_specks").fn(arr, min_pct=2, grow=4, green_fringe=True)
    assert out[100, 174, 3] == 0                 # dot gone
    assert out[100, 152, 3] == 255               # fringe right at the edge kept
    assert tuple(out[100, 152, :3]) == (60, 100, 255)  # and recoloured
