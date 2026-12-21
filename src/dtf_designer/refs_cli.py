"""Commands for web pictures, videos and the reference library (dtf.py web-search,
web-get, sheet, library, video). Kept apart from cli.py so it stays small."""
from __future__ import annotations

import argparse
import json
from typing import List

REFS_COMMANDS = ("web-search", "web-get", "sheet", "library", "video")


def web_search_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py web-search",
                                description="Find pictures on the web and download the best ones.")
    p.add_argument("query", help="What to look for, in English works best (e.g. 'Simba Lion King cartoon')")
    p.add_argument("-n", type=int, default=8, help="How many pictures to download (default 8)")
    p.add_argument("--transparent", action="store_true", help="Prefer pictures with a transparent background")
    p.add_argument("--min-side", type=int, default=400, help="Skip pictures smaller than this (px)")
    p.add_argument("-o", "--outdir", default=None,
                   help="Folder for the pictures (default temp/web/<query>)")
    p.add_argument("--engine", choices=["ddgs", "bing"], default=None,
                   help="Use only this search engine (default: the first that works)")
    return p


def video_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py video",
                                description="Download a video (or open a video file) and save its sharpest frames.")
    p.add_argument("source", help="A video link (TikTok, Instagram, YouTube, Facebook ...) or a video file")
    p.add_argument("-o", "--outdir", required=True, help="Folder for video.mp4, 01.png ... and sheet.png")
    p.add_argument("-n", type=int, default=8, help="How many frames to keep (default 8)")
    p.add_argument("--every", type=float, default=0.2, help="Check a frame every N seconds (default 0.2)")
    return p


def library_parser() -> argparse.ArgumentParser:
    from .library import KINDS
    p = argparse.ArgumentParser(prog="dtf.py library", description="Reference library on this PC.")
    sub = p.add_subparsers(dest="action", required=True)
    a = sub.add_parser("add", help="Copy a picture into the library")
    a.add_argument("file")
    a.add_argument("--kind", required=True, choices=KINDS)
    a.add_argument("--name", required=True, help="Short name in the user's language")
    a.add_argument("--tags", default="", help="Comma-separated words in any language")
    a.add_argument("--notes", default="")
    a.add_argument("--source", default="", help="Where it came from (web link, chat, file)")
    a.add_argument("--recipe", default="")
    a.add_argument("--liked", choices=["yes", "no"], default=None)
    f = sub.add_parser("find", help="Search by words (name, tags, notes)")
    f.add_argument("query", nargs="?", default="")
    f.add_argument("--kind", choices=KINDS)
    f.add_argument("-n", type=int, default=12)
    f.add_argument("--sheet", default=None, help="Also write a numbered sheet of the results here")
    ls = sub.add_parser("list", help="Newest entries (optionally of one kind)")
    ls.add_argument("--kind", choices=KINDS)
    ls.add_argument("-n", type=int, default=30)
    ls.add_argument("--sheet", default=None)
    sh = sub.add_parser("show", help="One entry in full")
    sh.add_argument("id", type=int)
    u = sub.add_parser("update", help="Change an entry")
    u.add_argument("id", type=int)
    u.add_argument("--name")
    u.add_argument("--tags", help="Replace all tags")
    u.add_argument("--add-tags")
    u.add_argument("--remove-tags")
    u.add_argument("--notes")
    u.add_argument("--recipe")
    u.add_argument("--source")
    u.add_argument("--liked", choices=["yes", "no", "unknown"])
    us = sub.add_parser("use", help="Count one use of an entry and print its file path")
    us.add_argument("id", type=int)
    r = sub.add_parser("remove", help="Delete an entry and its file from the library")
    r.add_argument("id", type=int)
    im = sub.add_parser("import", help="Copy every picture of a folder into the library")
    im.add_argument("folder")
    im.add_argument("--kind", required=True, choices=KINDS)
    im.add_argument("--tags", default="")
    return p


def _liked(v):
    return {"yes": True, "no": False, "unknown": None}.get(v) if v else None


def _library_main(argv: List[str]) -> int:
    from . import library as lib
    from .sheet import contact_sheet

    a = library_parser().parse_args(argv)
    if a.action == "add":
        e = lib.add(a.file, a.kind, a.name, tags=a.tags, notes=a.notes, source=a.source,
                    recipe=a.recipe, liked=_liked(a.liked))
        print(f"OK  library add  ->  {lib.describe(e)}")
    elif a.action in ("find", "list"):
        res = lib.find(getattr(a, "query", ""), kind=a.kind, n=a.n)
        print(f"{lib.library_dir()}  ({len(res)} found)")
        for e in res:
            print(lib.describe(e))
        if a.sheet and res:
            out = contact_sheet([lib.path_of(e) for e in res], a.sheet)
            from .storage import note
            note("sheet", out)
            print(f"OK  sheet  ->  {out}  (numbers 1..{len(res)} = the lines above, in order)")
    elif a.action == "show":
        print(json.dumps(lib.get(a.id), ensure_ascii=False, indent=1))
        print(lib.path_of(lib.get(a.id)))
    elif a.action == "update":
        fields = dict(name=a.name, tags=a.tags, notes=a.notes, recipe=a.recipe, source=a.source)
        if a.liked:
            fields["liked"] = _liked(a.liked)
        e = lib.update(a.id, add_tags=a.add_tags, remove_tags=a.remove_tags, **fields)
        print(f"OK  library update  ->  {lib.describe(e)}")
    elif a.action == "use":
        e = lib.update(a.id, used=True)
        print(f"OK  library use  ->  {lib.path_of(e)}")
        if e.get("before_dots"):
            print(f"before the dots (work from this one)  ->  {lib.library_dir() / e['before_dots']}")
    elif a.action == "remove":
        e = lib.remove(a.id)
        print(f"OK  library remove  ->  #{e['id']} {e['name']}")
    elif a.action == "import":
        added = lib.import_folder(a.folder, a.kind, tags=a.tags)
        for e in added:
            print(f"OK  library add  ->  {lib.describe(e)}")
        print(f"OK  library import  ->  {len(added)} new picture(s) from {a.folder}")
    return 0



def refs_main(command: str, argv: List[str]) -> int:
    if command == "web-search":
        from .web import slug, web_search
        a = web_search_parser().parse_args(argv)
        outdir = a.outdir or f"temp/web/{slug(a.query)}"
        info = web_search(a.query, outdir, n=a.n, transparent=a.transparent, min_side=a.min_side,
                          engine=a.engine)
        for c in info["candidates"]:
            t = " transparent" if c["transparent"] else ""
            print(f"{c['n']:>2}. {c['width']}x{c['height']}{t}  {c['title'][:70]}  <{c['page'] or c['source']}>")
        print(f"engine: {info['engine']}, found {info['found']}, skipped {len(info['skipped'])}"
              + (f" (other engines: {'; '.join(info['engine_errors'])})" if info["engine_errors"] else ""))
        print(f"OK  web-search  ->  {info['sheet']}  ({len(info['candidates'])} pictures in {outdir}; "
              f"numbers on the sheet = file names 01.png ...)")
        return 0

    if command == "web-get":
        from .web import download_image
        rest = argv
        if len(rest) != 3 or rest[1] not in ("-o", "--output"):
            raise ValueError("web-get: use  web-get URL -o OUT.png")
        out = download_image(rest[0], rest[2])
        from PIL import Image as _Im
        with _Im.open(out) as im:
            print(f"OK  web-get  ->  {out}  ({im.size[0]}x{im.size[1]} px)")
        return 0

    if command == "sheet":
        from .sheet import contact_sheet
        rest = argv
        if "-o" not in rest:
            raise ValueError("sheet: use  sheet IMG [IMG ...] -o OUT.png")
        i = rest.index("-o")
        pictures = rest[:i] + rest[i + 2:]
        out = contact_sheet(pictures, rest[i + 1])
        from .storage import note
        note("sheet", out, pictures)
        print(f"OK  sheet  ->  {out}")
        return 0

    if command == "library":
        return _library_main(argv)

    if command == "video":
        from .video import video_frames
        a = video_parser().parse_args(argv)
        info = video_frames(a.source, a.outdir, n=a.n, every=a.every)
        for f in info["frames"]:
            print(f"{f['n']:>2}. {f['time']:5.1f}s  {f['width']}x{f['height']}  sharpness {f['sharpness']}  {f['file']}")
        print(f"video: {info['video']}  ({info['duration']}s, {info['fps']} fps)")
        print(f"OK  video  ->  {info['sheet']}  ({len(info['frames'])} frames; "
              f"numbers on the sheet = file names 01.png ...)")
        return 0
    raise ValueError(f"unknown command {command}")
