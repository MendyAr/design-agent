"""Get designs out of a video: a link (TikTok, Instagram, YouTube, Facebook ...)
or a video file on this PC.

video_frames() downloads the video when given a link (yt-dlp, no account or
key), reads it with OpenCV, scores every sampled frame for sharpness, and
saves the sharpest frames, one from each equal part of the video, at full resolution,
as 01.png, 02.png ... plus a numbered sheet.png labelled with the time of
each frame. The agent looks at the sheet, picks the frames where the design
is clearest and works from those.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".3gp"}


def is_url(s: str) -> bool:
    return bool(re.match(r"^https?://", s.strip(), re.I))


def download_video(url: str, outdir) -> Path:
    """Download one video from a web page link and return the file path."""
    try:
        import yt_dlp  # type: ignore
    except ImportError as exc:  # pragma: no cover - depends on the install
        raise RuntimeError("yt-dlp is not installed (pip install -r requirements.txt)") from exc
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    opts = {
        "outtmpl": str(outdir / "video.%(ext)s"),
        # One file that already has picture (and sound): no ffmpeg merge needed.
        "format": "b[ext=mp4][vcodec!=none]/b[vcodec!=none]/bv*[ext=mp4]/bv*/b",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "overwrites": True,
        "retries": 3,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if info.get("_type") == "playlist" and info.get("entries"):
            info = info["entries"][0]
        path = Path(ydl.prepare_filename(info))
    if not path.exists():  # extension may differ from the template's guess
        found = sorted(p for p in outdir.glob("video.*") if p.suffix.lower() in VIDEO_EXT)
        if not found:
            raise RuntimeError(f"the video could not be downloaded from {url}")
        path = found[0]
    return path


def sharpness(frame_bgr: np.ndarray, width: int = 540) -> float:
    """Variance of the Laplacian on a downsized grey frame: higher = sharper.

    Washed-out or nearly blank frames (low contrast, e.g. a camera pointed at a
    light) are scored down so they are not picked over real content.
    """
    import cv2

    h, w = frame_bgr.shape[:2]
    if w > width:
        frame_bgr = cv2.resize(frame_bgr, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA)
    grey = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    contrast = min(1.0, float(grey.std()) / 40.0)
    return float(cv2.Laplacian(grey, cv2.CV_64F).var()) * contrast


def pick_frames(scores: List[tuple], n: int, min_gap: float, duration: Optional[float] = None) -> List[tuple]:
    """Pick up to `n` (time, score) pairs in time order.

    The video is split into `n` equal parts and the sharpest frame of each part
    is taken, so every part of the video is covered (a shirt's front and back
    are often shown at different moments). Picks closer than `min_gap` seconds
    are dropped; free places are then filled with the sharpest frames left.
    """
    if not scores or n <= 0:
        return []
    end = duration or max(t for t, _ in scores) + 1e-6
    chosen: List[tuple] = []

    def far(t: float) -> bool:
        return all(abs(t - c[0]) >= min_gap for c in chosen)

    for k in range(n):
        a, b = end * k / n, end * (k + 1) / n
        part = [x for x in scores if a <= x[0] < b or (k == n - 1 and x[0] >= b)]
        for t, s in sorted(part, key=lambda x: -x[1]):
            if far(t):
                chosen.append((t, s))
                break
    for t, s in sorted(scores, key=lambda x: -x[1]):
        if len(chosen) >= n:
            break
        if far(t):
            chosen.append((t, s))
    return sorted(chosen)


def video_frames(source: str, outdir, n: int = 8, every: float = 0.2,
                 min_gap: Optional[float] = None) -> Dict:
    """Save the `n` sharpest, well spread frames of a video link or file."""
    import cv2
    from PIL import Image

    from .sheet import contact_sheet

    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    if is_url(source):
        video = download_video(source.strip(), outdir)
    else:
        video = Path(source)
        if not video.exists():
            raise FileNotFoundError(f"video not found: {source}")

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open the video {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total / fps if total else 0.0
    step = max(1, round(every * fps))
    if min_gap is None:
        min_gap = 0.5  # never two picks closer than half a second

    scores: List[tuple] = []
    idx = 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if idx % step == 0:
            ok, frame = cap.retrieve()
            if ok and frame is not None:
                scores.append((idx / fps, sharpness(frame), idx))
        idx += 1
    if not scores:
        cap.release()
        raise RuntimeError(f"no frames could be read from {video}")
    if not duration:
        duration = idx / fps

    chosen = pick_frames([(t, s) for t, s, _ in scores], n, min_gap, duration)
    by_time = {t: i for t, _, i in scores}
    frames = []
    for k, (t, s) in enumerate(chosen, 1):
        cap.set(cv2.CAP_PROP_POS_FRAMES, by_time[t])
        ok, frame = cap.read()
        if not ok:
            continue
        out = outdir / f"{k:02d}.png"
        Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).save(out)
        frames.append({"n": k, "file": str(out), "time": round(t, 2), "sharpness": round(s, 1),
                       "width": frame.shape[1], "height": frame.shape[0]})
    cap.release()
    if not frames:
        raise RuntimeError(f"no frames could be saved from {video}")
    sheet = contact_sheet([f["file"] for f in frames], outdir / "sheet.png",
                          labels=[f"{f['n']}  {f['time']:.1f}s" for f in frames])
    from .storage import note
    if is_url(source):
        note("video", video)
    for f in frames:
        note("frame", f["file"])
    note("sheet", sheet)
    return {"video": str(video), "duration": round(duration, 2), "fps": round(fps, 2),
            "frames": frames, "sheet": str(sheet)}
