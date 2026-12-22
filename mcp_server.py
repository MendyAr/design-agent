#!/usr/bin/env python3
"""Design tools for Claude Desktop: a local MCP server that runs on Windows itself.

Claude Desktop starts this file (see README, "Claude Desktop tools"). Because it
runs on the PC and not in Claude's command sandbox, fal calls and saving to
Downloads work even when the sandbox has no internet.

Tools: dtf, list_files, copy_file, save_image_base64, view_image, read_text, write_text.
"""
from __future__ import annotations

import base64
import io
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List

from mcp.server.fastmcp import FastMCP, Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from dtf_designer.settings import (  # noqa: E402
    RECEIVED_DIR, TEMP_DIR, downloads_dir, load_settings, ready_dir)

from dtf_designer.storage import as_png, resolve_input  # noqa: E402

CUT_EXT = {".dxf", ".plt", ".svg"}  # made by cut-file for the laser program
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".pdf"}

mcp = FastMCP(
    "design-tools",
    instructions=(
        "DTF design tools on this PC. Use `dtf` for every image step (same commands as "
        "dtf.py: manifest, run, finish, fal, fal-status, web-search, library, sheet, video, ...). Read the "
        "manifest before choosing an operation. Every `dtf fal` call is billed: never "
        "repeat one whose result is unclear. Use view_image to check each result."
    ),
)


def _folders() -> dict:
    s = load_settings()
    f = {
        "downloads": downloads_dir(),
        "received": RECEIVED_DIR,  # pictures the user sends
        "temp": TEMP_DIR,          # each request's work: temp/<job>/
        "project": ROOT,
    }
    # Older names, so old notes keep working.
    f["input"], f["output"] = f["received"], f["temp"]
    # Finished designs: chosen at setup, else Downloads.
    f["ready"] = ready_dir()
    if s.get("textures_dir"):
        f["textures"] = Path(s["textures_dir"])
    f["library"] = Path(s["library_dir"]) if s.get("library_dir") else ROOT / "library"
    return f


def _resolve(path: str) -> Path:
    """Absolute path, or relative to the project folder; must stay in a known folder."""
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    p = p.resolve()
    for root in _folders().values():
        try:
            p.relative_to(root.resolve())
            return p
        except ValueError:
            continue
    raise ValueError(f"{path} is outside the allowed folders: "
                     + ", ".join(f"{k}={v}" for k, v in _folders().items()))


def _unique(p: Path) -> Path:
    if not p.exists():
        return p
    n = 2
    while (p.with_name(f"{p.stem}_{n}{p.suffix}")).exists():
        n += 1
    return p.with_name(f"{p.stem}_{n}{p.suffix}")


@mcp.tool()
def dtf(args: List[str]) -> str:
    """Run dtf.py with these arguments in the project folder and return its output.

    Examples: ["manifest"], ["fal-status"],
    ["run", "outline", "-i", "temp/received/a.png", "-o", "temp/<job>/a_outline.png", "--width", "20"],
    ["fal", "fal-ai/flux/schnell", "--prompt", "...", "-o", "temp/<job>", "--name", "x"],
    ["finish", "temp/<job>/a.png", "--name", "<simple name>", "-o", "<ready folder>"].
    Success lines start with OK; failures with ERROR.
    """
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "dtf.py"), *args],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=900,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    return f"exit code {proc.returncode}\n{out.strip()}"


@mcp.tool()
def list_files(where: str = "downloads", pattern: str = "*", newest_first: bool = True,
               limit: int = 30) -> str:
    """List image and laser-cut files in a folder: downloads, received, temp, ready, textures, library or project.

    Also accepts a sub-folder path inside one of those. Shows size and modified time.
    """
    folders = _folders()
    base = folders[where] if where in folders else _resolve(where)
    if not base.is_dir():
        return f"{base}\n(folder does not exist yet)"
    files = [p for p in base.glob(pattern) if p.is_file() and p.suffix.lower() in IMAGE_EXT | CUT_EXT]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=newest_first)
    from datetime import datetime
    lines = [f"{base}"]
    for p in files[:limit]:
        st = p.stat()
        t = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        lines.append(f"{t}  {st.st_size:>10,}  {p.name}")
    if len(files) > limit:
        lines.append(f"... {len(files) - limit} more")
    return "\n".join(lines)


@mcp.tool()
def copy_file(source: str, destination: str) -> str:
    """Copy a file between the allowed folders (e.g. Downloads -> temp/received).

    Never overwrites: adds _2, _3 ... to the name if the target exists. If destination
    is a folder, the file keeps its name.
    """
    asked = _resolve(source)
    src = resolve_input(asked)
    dst = _resolve(destination)
    if not src.is_file():
        raise FileNotFoundError(source)
    if dst.is_dir():
        dst = dst / asked.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst = _unique(dst)
    if src.suffix.lower() == ".webp" and dst.suffix.lower() == ".png":
        with as_png(src) as png:  # compressed in temp/ or the library: give a real PNG
            shutil.copyfile(png, dst)
    else:
        shutil.copy2(src, dst)
    return f"OK  copied  ->  {dst}"


@mcp.tool()
def save_image_base64(data: str, file_name: str) -> str:
    """Save base64 image bytes (e.g. a chat attachment) into temp/received. Never overwrites."""
    raw = base64.b64decode(data.split(",", 1)[-1])
    name = Path(file_name).name or "attachment.png"
    dst = _folders()["received"] / name
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst = _unique(dst)
    dst.write_bytes(raw)
    return f"OK  saved  ->  {dst}"


@mcp.tool()
def view_image(path: str, max_size: int = 1024, background: str = "checker") -> Image:
    """Return a preview of an image so it can be checked by eye.

    Transparent areas are shown on a checkerboard (or 'white' / 'black').
    The file itself is not changed.
    """
    from PIL import Image as PILImage

    p = _resolve(path)
    im = PILImage.open(resolve_input(p))
    im.load()
    w, h = im.size
    im = im.convert("RGBA")
    im.thumbnail((max_size, max_size))
    if background == "white":
        bg = PILImage.new("RGBA", im.size, (255, 255, 255, 255))
    elif background == "black":
        bg = PILImage.new("RGBA", im.size, (0, 0, 0, 255))
    else:
        bg = PILImage.new("RGBA", im.size, (255, 255, 255, 255))
        sq = 16
        dark = PILImage.new("RGBA", (sq, sq), (204, 204, 204, 255))
        for y in range(0, im.size[1], sq):
            for x in range((y // sq) % 2 * sq, im.size[0], sq * 2):
                bg.paste(dark, (x, y))
    bg.alpha_composite(im)
    buf = io.BytesIO()
    bg.convert("RGB").save(buf, format="PNG")
    return Image(data=buf.getvalue(), format="png")


TEXT_EXT = {".md", ".txt", ".json"}


def _project_text(path: str) -> Path:
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    p = p.resolve()
    try:
        rel = p.relative_to(ROOT)
    except ValueError:
        raise ValueError(f"{path} is outside the project folder {ROOT}")
    if p.suffix.lower() not in TEXT_EXT:
        raise ValueError("only .md, .txt and .json files")
    return p


@mcp.tool()
def read_text(path: str) -> str:
    """Read a .md/.txt/.json file in the project folder (e.g. AGENT.md, learning/lessons.md)."""
    p = _project_text(path)
    if not p.is_file():
        raise FileNotFoundError(path)
    return p.read_text(encoding="utf-8")


@mcp.tool()
def write_text(path: str, content: str, mode: str = "append") -> str:
    """Write a .md/.txt/.json file in the project folder.

    mode "append" adds content on a new line at the end (creates the file if missing).
    mode "replace" rewrites the whole file and is allowed only under learning/.
    """
    p = _project_text(path)
    if p.parent == ROOT and p.name in ("settings.json", "operations_manifest.json"):
        raise ValueError(f"{p.name} is not writable from here")
    if mode not in ("append", "replace"):
        raise ValueError('mode must be "append" or "replace"')
    if mode == "replace" and p.relative_to(ROOT).parts[0] != "learning":
        raise ValueError("replace is allowed only under learning/")
    p.parent.mkdir(parents=True, exist_ok=True)
    if mode == "replace":
        p.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")
    else:
        old = p.read_text(encoding="utf-8") if p.is_file() else ""
        sep = "" if not old or old.endswith("\n") else "\n"
        with p.open("a", encoding="utf-8") as f:
            f.write(sep + content + ("" if content.endswith("\n") else "\n"))
    return f"OK  {mode}  ->  {p}"


if __name__ == "__main__":
    mcp.run()
