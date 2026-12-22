"""Command-line interface for DTF Designer.

Subcommands:
  list                     Show all operations and workflows.
  manifest                 Print the JSON capability manifest (for agents).
  run <op> -i IN -o OUT    Apply an operation. Extra --key value pairs are
                           passed to the operation as parameters.
  pdf2png PDF [options]    PDF design -> print-ready PNG(s).
  underbase PNG [options]  RGBA PNG -> five white-underbase variants.
  upscale PNG -o OUT      AI upscale (fal, billed) keeping transparency.
  clean-work [DAYS]        Delete temporary files older than DAYS (default 30) under temp/
                           (received pictures, each request's work). finish
                           also does this after every saved design.
                           It also tidies jobs untouched for 2 days: print-size
                           files that can be made again, videos, previews ... go,
                           the rest is compressed without loss (storage.py).
  clean-work --now [NAME]  Tidy now, without waiting 2 days (all jobs, or one).
  rebuild FILE             Make a file that was cleaned up again from its noted
                           steps (an upscale among them is one billed call).
  clean-work --job NAME    Delete one request's folder temp/NAME now.
  finish PNG --name NAME [-o DIR] [--size W_CM H_CM] [--pad 1] [--preview PATH]
                           Final touch: crop to the design with a 1 px margin
                           and save as DIR/NAME.png (DIR defaults to ready_dir
                           in settings.json, else the project's ready folder). Never overwrites.
                           --to COMPUTER instead of -o: save it on another
                           computer on the network (see send).
  send [FILE ... --to COMPUTER]
                           Copy finished files to another computer's folder
                           (named in settings.json); without FILE, send what is
                           still waiting for a computer that was off.
                           --check, --set NAME FOLDER: setup.
  cut-file IMG --name NAME [--size W_CM H_CM] [-o DIR]
                           Picture -> file for the laser-cutting program (DXF in
                           true mm; red = cut, blue = engrave). Lines only: a
                           person sets power and speed and runs the laser.
  web-search "QUERY" [-n 8] [--transparent] [-o DIR]
                           Find pictures on the web, download them as 01.png ...
                           and write a numbered sheet.png + candidates.json.
  web-get URL -o OUT       Download one picture (image link or page) as PNG.
  sheet IMG [IMG ...] -o OUT  Numbered contact sheet of several pictures.
  video LINK|FILE -o DIR [-n 8]
                           Download a video (TikTok, Instagram, YouTube ...) or
                           open a video file; save its sharpest frames as
                           01.png ... and a numbered sheet.png with their times.
  library add|find|list|show|update|use|remove|import ...
                           Reference library (fabrics, logos, characters,
                           finished designs). `library -h` for details.
  costs [sync|list] [--by design|job|day|month|model] [--since D] [--until D]
                           What fal calls cost: estimate + real charge per call,
                           summed per finished design, request, day, month, model.
  fal-status               Check the fal.ai setup (local only, nothing billed).
  fal <endpoint> [options] Call a fal.ai model: --file NAME=PATH uploads a local
                           image into input NAME, other --key value pairs are
                           model inputs, -o DIR saves the result files.

The `run` parser accepts arbitrary --key value pairs after the operation name so
new operations' parameters work without touching this file.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from . import operations  # noqa: F401  (registers all built-in operations)
from .manifest import manifest_json
from .registry import all_operations, get
from .runner import coerce_params, run_operation
from .settings import resolve_texture
from .workflows import ai_upscale, clean_name, clean_work, finish, pdf_to_png, underbase_set
from . import fal_api, send, storage
from .refs_cli import REFS_COMMANDS, library_parser, refs_main, video_parser, web_search_parser


def _pdf2png_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py pdf2png",
                                description="Convert a PDF design to print-ready PNG(s).")
    p.add_argument("pdf", help="source PDF")
    p.add_argument("-o", "--outdir", default="temp", help="output folder")
    p.add_argument("--dpi", type=int, default=300, help="output DPI (default 300)")
    p.add_argument("--print-size", nargs=2, type=float, metavar=("W", "H"),
                   help="fit artwork inside a W x H cm canvas, e.g. --print-size 15 12")
    p.add_argument("--transparent", action="store_true",
                   help="also write a tight-cropped transparent PNG")
    p.add_argument("--pad", type=int, default=5,
                   help="transparent pixels around the crop (default 5)")
    p.add_argument("--strip-white", action="store_true",
                   help="remove white vector shapes / invisible watermarks")
    return p


def _underbase_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py underbase",
                                description="Write the five white-underbase variants of an RGBA PNG.")
    p.add_argument("image", help="source RGBA PNG")
    p.add_argument("-o", "--outdir", default="temp", help="output folder")
    p.add_argument("--cutoff", type=int, default=128,
                   help="alpha threshold for the 'partial' variant (1-254)")
    p.add_argument("--radius", type=int, default=2,
                   help="neighbourhood radius for 'surrounded' (2 = 5x5)")
    return p


def _finish_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py finish", description="Crop to the design + margin, save under a simple name.")
    p.add_argument("image")
    p.add_argument("--name", required=True, help="Short file name, e.g. a simple Hebrew description")
    p.add_argument("-o", "--outdir", default=None, help="Output folder (default: ready_dir in settings.json)")
    p.add_argument("--to", default=None, metavar="COMPUTER",
                   help="Save on another computer on the network (a name from settings.json) instead of -o; "
                        "if it is off, the design waits here and goes later by itself")
    p.add_argument("--pad", type=int, default=1, help="Transparent margin in px (default 1)")
    p.add_argument("--alpha-threshold", type=int, default=10, help="Alpha at/below this counts as empty")
    p.add_argument("--preview", default=None, help="Also save a flattened preview PNG here")
    p.add_argument("--preview-color", default="#000000", help="Preview background colour")
    p.add_argument("--size", nargs=2, type=float, metavar=("W_CM", "H_CM"), default=None,
                   help="Fit the cropped design inside W x H cm (0 = set by the other side)")
    p.add_argument("--dpi", type=int, default=300, help="Print DPI (default 300)")
    p.add_argument("--grow-only", action="store_true",
                   help="With --size: only enlarge to the box, never shrink a bigger design")
    p.add_argument("--tags", default="", help="Library tags for this design (comma-separated, any language)")
    p.add_argument("--recipe", default="", help="How it was made (sources, steps), kept in the library")
    p.add_argument("--no-library", action="store_true", help="Don't add a copy to the reference library")
    return p


def _cut_file_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py cut-file",
                                description="Picture -> lines for the laser-cutting program, true mm size.")
    p.add_argument("image", help="Transparent PNG, or a picture on one plain background colour")
    p.add_argument("--name", required=True, help="File name without extension")
    p.add_argument("-o", "--outdir", default=None, help="Output folder (default: ready_dir in settings.json)")
    p.add_argument("--size", nargs=2, type=float, metavar=("W_CM", "H_CM"), default=None,
                   help="Fit the design inside W x H cm (0 = set by the other side). Default: the "
                        "picture's own print size, if it has a DPI")
    p.add_argument("--source", choices=["shape", "lines"], default="shape",
                   help="shape = cut the edge of what is drawn; lines = a line drawing: cut every "
                        "closed area as its own part, along the middle of the drawn line")
    p.add_argument("--offset", type=float, default=0.0, metavar="MM",
                   help="Cut this far outside the design (negative = inside)")
    p.add_argument("--engrave", action="store_true",
                   help="With --offset: the design itself as a blue engrave layer, one red cut around it")
    p.add_argument("--no-holes", action="store_true", help="Only the outside outline, no inner holes")
    p.add_argument("--mirror", action="store_true", help="Flip left-right (film that is printed mirrored)")
    p.add_argument("--copies", type=int, default=1, help="How many copies, laid out in rows")
    p.add_argument("--gap", type=float, default=3.0, metavar="MM", help="Space between copies (default 3)")
    p.add_argument("--sheet-width", type=float, default=None, metavar="CM",
                   help="Widest row / machine width (default: laser_width_cm in settings.json)")
    p.add_argument("--smooth", type=float, default=None, metavar="MM",
                   help="Edge smoothing (default: by picture quality; 0 = none)")
    p.add_argument("--min-mm", type=float, default=1.0, help="Drop bits smaller than this square (default 1 mm)")
    p.add_argument("--threshold", type=int, default=None,
                   help="1-254: how different from the background counts as shape (default: automatic)")
    p.add_argument("--format", default="dxf", help="dxf, plt, svg; several with commas (default dxf)")
    p.add_argument("--preview", default=None, help="Also save a picture of the lines here (PNG)")
    return p


WORKFLOWS = {
    "pdf2png": ("PDF design -> print-ready PNG(s): vector supersampling or lossless raster "
                "extraction, optional watermark strip, crop, print-size scaling, DPI metadata.",
                _pdf2png_parser),
    "underbase": ("RGBA PNG -> <stem>_opaque / _reluctant / _partial / _surrounded / _white "
                  "white-ink underbase variants.", _underbase_parser),
    "finish": ("Final touch: crop to the design with a 1 px transparent margin (verified) and save "
               "as <outdir>/<name>.png under a short simple name. Never overwrites.", _finish_parser),
    "send": ("Copy finished files to another computer on the local network, or send what still waits for "
             "one that was off. Never overwrites.", send.parser),
    "upscale": ("AI upscale (fal recraft crisp, ~4x, one billed call) that keeps the transparency: "
                "edge colours are spread under transparent pixels first, the alpha is resized back.",
                lambda: _upscale_parser()),
    "cut-file": ("Picture -> file for the laser-cutting program (RDWorks and others): closed lines in true "
                 "millimetres as DXF (also PLT, SVG), red = cut, blue = engrave, holes first, optional "
                 "copies in rows. No power or speed: a person checks it and runs the laser.",
                 _cut_file_parser),
    "web-search": ("Find pictures on the web (free, no key), download the best N as 01.png ... and a "
                   "numbered sheet.png to choose from (show it to the user to pick a style).",
                   web_search_parser),
    "video": ("Download a video from a link (TikTok, Instagram, YouTube, Facebook; free, no key) or open "
              "a video file, and save its N sharpest frames spread over the video as 01.png ... plus a "
              "numbered sheet.png labelled with each frame's time.", video_parser),
    "costs": ("What fal calls cost: a free price estimate before every billed call and the real "
              "charge from fal billing afterwards (`costs sync`), summed per finished design, "
              "request, day, month or model. Ledger: learning/costs.jsonl on this PC.",
              lambda: _costs_parser()),
    "library": ("Reference library on this PC (fabric, logo, character, design, inspiration): add, "
                "find by words in any language (with --sheet for a numbered picture), update, use, import.",
                library_parser),
}


def _upscale_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py upscale",
                                description="AI upscale with fal (billed), keeping transparency.")
    p.add_argument("image")
    p.add_argument("-o", "--output", required=True)
    return p


def _print_list() -> None:
    print("DTF Designer — available operations\n")
    for op in all_operations():
        alpha = "keeps alpha" if op.preserves_alpha else "writes alpha"
        print(f"  {op.name:<16} {op.summary}  [{alpha}]")
        for p in op.params:
            req = " (required)" if p.required else ""
            dflt = "" if p.default is None else f" default={p.default!r}"
            print(f"      --{p.name:<14} {p.type:<6} {p.help}{dflt}{req}")
    print("\nRun one with:  python dtf.py run <operation> -i IN.png -o OUT.png [--param value]")
    print("\nWorkflows (multi-file):\n")
    for name, (summary, _) in WORKFLOWS.items():
        print(f"  {name:<16} {summary}")
    print("\nSee options with:  python dtf.py <workflow> --help")


def _parse_run_args(argv: List[str]) -> Tuple[str, str, str, Dict[str, str]]:
    """Parse: <op> (-i|--input) IN (-o|--output) OUT [--key value ...]."""
    if not argv:
        raise SystemExit("run: missing operation name. Try `python dtf.py list`.")
    op_name = argv[0]
    rest = argv[1:]
    input_path = output_path = None
    params: Dict[str, str] = {}
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok in ("-i", "--input"):
            input_path = rest[i + 1]
            i += 2
        elif tok in ("-o", "--output"):
            output_path = rest[i + 1]
            i += 2
        elif tok.startswith("--"):
            key = tok[2:]
            if i + 1 >= len(rest) or rest[i + 1].startswith("--"):
                params[key] = "true"  # bare flag => boolean true
                i += 1
            else:
                params[key] = rest[i + 1]
                i += 2
        else:
            raise SystemExit(f"run: unexpected argument {tok!r}")
    if not input_path or not output_path:
        raise SystemExit("run: both --input and --output are required.")
    return op_name, input_path, output_path, params


def _parse_fal_args(argv: List[str]):
    """Parse: <endpoint> [--file NAME=PATH ...] [-o DIR] [--name STEM] [--key value ...]."""
    if not argv or argv[0].startswith("-"):
        raise SystemExit("fal: missing model endpoint, e.g. fal-ai/flux/dev")
    endpoint, rest = argv[0], argv[1:]
    args: Dict[str, object] = {}
    files: Dict[str, str] = {}
    outdir, stem = "temp", "fal"
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok in ("-o", "--outdir"):
            outdir = rest[i + 1]
            i += 2
        elif tok == "--name":
            stem = rest[i + 1]
            i += 2
        elif tok == "--file":
            name, _, path = rest[i + 1].partition("=")
            if not name or not path:
                raise SystemExit("fal: --file needs NAME=PATH, e.g. --file image_url=in.png")
            files[name] = path
            i += 2
        elif tok.startswith("--"):
            key = tok[2:]
            if i + 1 >= len(rest) or rest[i + 1].startswith("--"):
                args[key] = True
                i += 1
            else:
                args[key] = fal_api.parse_value(rest[i + 1])
                i += 2
        else:
            raise SystemExit(f"fal: unexpected argument {tok!r}")
    return endpoint, args, files, outdir, stem


def _print_cost(track: Dict, files: List[str]) -> None:
    """One line about the call's price; attach the result files to its ledger line."""
    if not track:
        return
    from . import costs
    if track.get("request_id") and files:
        try:
            costs.add_files(str(track["request_id"]), files)
        except Exception:
            pass
    est = track.get("estimate_usd")
    if est is None:
        print("COST  estimate unavailable; real charge: `dtf.py costs sync` later")
    else:
        print(f"COST  estimate ${est:.4f} ({track.get('estimate_confidence')}); "
              "real charge: `dtf.py costs sync` later")


def _costs_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dtf.py costs",
        description="What the fal calls cost: estimate before each call, real charge from fal "
                    "billing. `costs sync` fills in real charges; `costs` prints a summary.")
    p.add_argument("action", nargs="?", choices=["summary", "sync", "list"], default="summary")
    p.add_argument("--by", choices=["design", "job", "day", "month", "model"], default="design")
    p.add_argument("--since", default="", help="YYYY-MM-DD (inclusive)")
    p.add_argument("--until", default="", help="YYYY-MM-DD (inclusive)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    return p


def _costs_main(argv: List[str]) -> int:
    import json
    from . import costs
    a = _costs_parser().parse_args(argv)
    if a.action in ("sync", "summary"):
        r = costs.sync()
        if r["error"]:
            print(f"WARNING  real charges not read: {r['error']}")
        elif a.action == "sync" or r["filled"]:
            print(f"OK  costs sync  ->  {r['filled']} real charge(s) filled, {r['pending']} still pending")
        if a.action == "sync":
            return 0
    if a.action == "list":
        rows = [r for r in costs.read_ledger() if r.get("type") == "call"
                and (not a.since or r.get("time", "")[:10] >= a.since)
                and (not a.until or r.get("time", "")[:10] <= a.until)]
        if a.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        for r in rows:
            est = "-" if r.get("estimate_usd") is None else f"{r['estimate_usd']:.4f}"
            act = "-" if r.get("actual_usd") is None else f"{r['actual_usd']:.4f}"
            print(f"{r.get('time', '')[:16]}  {r.get('job') or '-':<20} {r.get('endpoint', ''):<40} "
                  f"est {est:>8}  real {act:>8}  {r.get('status', '')}")
        return 0
    s = costs.summary(a.by, a.since, a.until)
    if a.json:
        print(json.dumps(s, ensure_ascii=False, indent=2))
    else:
        for line in costs.format_summary(s):
            print(line)
    return 0


def main(argv: List[str] | None = None) -> int:
    try:
        return _main(argv)
    except (KeyError, ValueError, RuntimeError, FileNotFoundError) as exc:
        msg = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        print(f"ERROR  {msg}", file=sys.stderr)
        return 2


def _send_waiting() -> None:
    try:
        for line in send.report(send.send_waiting()):
            print(line)
    except Exception as exc:  # the file itself stays safe in outbox/
        print(f"WARNING  send failed: {exc}")


def _main(argv: List[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0

    command = argv[0]
    if command == "list":
        _print_list()
        return 0
    if command == "manifest":
        print(manifest_json())
        return 0
    if command == "run":
        op_name, input_path, output_path, raw = _parse_run_args(argv[1:])
        get(op_name)  # validates the name early with a helpful error
        params = coerce_params(op_name, raw)
        out = run_operation(op_name, input_path, output_path, **params)
        used = [p for p in (storage.resolve_input(resolve_texture(v)) for v in params.values()
                            if isinstance(v, str) and v and not v.startswith("#")) if p.is_file()]
        storage.note(op_name, out, [input_path, *used], **params)
        if op_name == "crop":
            storage.after_crop(input_path)
        print(f"OK  {op_name}  ->  {out}")
        return 0
    if command == "pdf2png":
        a = _pdf2png_parser().parse_args(argv[1:])
        written = pdf_to_png(a.pdf, a.outdir, dpi=a.dpi, print_size=a.print_size,
                             transparent=a.transparent, padding=a.pad, strip_white=a.strip_white)
        for path in written:
            print(f"OK  pdf2png  ->  {path}")
        return 0
    if command == "underbase":
        a = _underbase_parser().parse_args(argv[1:])
        for path in underbase_set(a.image, a.outdir, cutoff=a.cutoff, radius=a.radius):
            print(f"OK  underbase  ->  {path}")
        return 0

    if command == "finish":
        a = _finish_parser().parse_args(argv[1:])
        if a.to and a.outdir:
            raise ValueError("finish: use --to or -o, not both")
        outdir = a.outdir
        if a.to:
            there = send.folder_of(a.to) / f"{clean_name(a.name)}.png"
            if not send.problem(there.parent) and there.exists():
                raise ValueError(f"finish: name already taken on computer {a.to!r}, choose another: {there.name}")
            outdir = send.outbox(a.to)
        out = finish(a.image, a.name, outdir, padding=a.pad, alpha_threshold=a.alpha_threshold,
                     preview=a.preview, preview_color=a.preview_color,
                     size_cm=tuple(a.size) if a.size else None, dpi=a.dpi,
                     grow_only=a.grow_only)
        from PIL import Image as _Im
        with _Im.open(out) as im:
            w, h = im.size
        print(f"OK  finish  ->  {out}  ({w}x{h} px = {w/a.dpi*2.54:.1f} x {h/a.dpi*2.54:.1f} cm at {a.dpi} DPI)")
        from .workflows import film_note
        note = film_note(w / a.dpi * 2.54, h / a.dpi * 2.54)
        if note:
            print(f"NOTE  {note}")
        final = there if a.to else out
        from . import costs
        try:
            costs.record_design(out.stem, str(final), a.image)
        except Exception as exc:
            print(f"WARNING  cost ledger not written: {exc}")
        if not a.no_library:
            from . import library as lib
            try:
                e = lib.add(out, "design", out.stem, tags=a.tags, recipe=a.recipe,
                            source=f"made from {a.image}", liked=True, final=final,
                            before_dots=storage.before_dots(a.image))
                print(f"OK  library  ->  design #{e['id']} kept in {lib.library_dir()}")
            except Exception as exc:  # the design itself is saved; the library copy is a bonus
                print(f"WARNING  library copy failed: {exc}")
        _send_waiting()
        if a.preview:
            storage.note("preview", a.preview, [a.image])
        try:  # what is worth keeping for a later change stays, see storage.py
            storage.after_finish(a.image)
            removed = clean_work()
            if removed:
                print(f"OK  clean-work  ->  removed {len(removed)} temporary file(s) older than 30 days")
            stats = storage.tidy()
            if stats["saved"]:
                print(f"OK  clean-work  ->  {storage.report(stats)}")
        except Exception as exc:
            print(f"WARNING  clean-work failed: {exc}")
        return 0

    if command == "cut-file":
        from .cutfile import COARSE_MM, cut_file
        a = _cut_file_parser().parse_args(argv[1:])
        written, info = cut_file(
            a.image, a.name, a.outdir, formats=a.format.split(","), copies=a.copies, gap_mm=a.gap,
            sheet_cm=a.sheet_width, preview=a.preview, size_cm=tuple(a.size) if a.size else None,
            source=a.source, offset_mm=a.offset, engrave=a.engrave, holes=not a.no_holes,
            mirror=a.mirror, smooth_mm=a.smooth, min_mm=a.min_mm, threshold=a.threshold)
        if a.preview:
            storage.note("preview", a.preview, [a.image])
        for path in written:
            print(f"OK  cut-file  ->  {path}")
        (dw, dh), (tw, th) = info["art_mm"], info["total_mm"]
        print(f"SIZE  design {dw:.1f} x {dh:.1f} mm; all lines {tw:.1f} x {th:.1f} mm; "
              f"{info['copies']} cop{'y' if info['copies'] == 1 else 'ies'}, {info['per_row']} per row; "
              f"{info['cut']} cut and {info['engrave']} engrave line(s), {info['points']} points")
        if info["dropped"]:
            print(f"NOTE  {info['dropped']} bit(s) smaller than {a.min_mm:g} mm left out")
        if info["source_px_mm"] > COARSE_MM:
            print("WARNING  the picture is small for this size, so edges may look soft: "
                  "check the preview, or upscale first")
        if info["sheet_mm"] and tw > info["sheet_mm"] + 0.05:
            print(f"WARNING  wider than the {info['sheet_mm'] / 10:g} cm sheet")
        return 0

    if command in REFS_COMMANDS:
        return refs_main(command, argv[1:])

    if command == "clean-work":
        rest = argv[1:]
        if rest[:1] == ["--job"]:
            if len(rest) < 2:
                raise ValueError("clean-work --job needs a job folder name")
            removed = clean_work(job=rest[1])
            print(f"OK  clean-work  ->  removed temp/{rest[1]} ({len(removed)} file(s))")
            return 0
        from .settings import KEEP_DAYS
        if rest[:1] == ["--now"]:
            stats = storage.tidy(now=True, job=rest[1] if len(rest) > 1 else "")
            print(f"OK  clean-work  ->  {storage.report(stats)}")
            return 0
        days = float(rest[0]) if rest else KEEP_DAYS
        removed = clean_work(days)
        print(f"OK  clean-work  ->  removed {len(removed)} file(s) older than {days:g} days from temp")
        print(f"OK  clean-work  ->  {storage.report(storage.tidy())}")
        _send_waiting()
        return 0

    if command == "send":
        return send.main(argv[1:])

    if command == "rebuild":
        if len(argv) != 2:
            raise ValueError("rebuild: use  rebuild temp/<job>/FILE.png")
        for line in storage.rebuild(argv[1]):
            print(f"OK  {line}")
        print(f"OK  rebuild  ->  {argv[1]}")
        return 0

    if command == "upscale":
        a = _upscale_parser().parse_args(argv[1:])
        track: Dict[str, object] = {}
        out = ai_upscale(a.image, a.output, track=track)
        storage.note("upscale", out, [a.image])
        _print_cost(track, [str(out)])
        from PIL import Image as _Im
        with _Im.open(out) as im:
            print(f"OK  upscale  ->  {out}  ({im.size[0]}x{im.size[1]} px)")
        return 0

    if command == "fal-status":
        for line in fal_api.status_lines():
            print(line)
        return 0 if fal_api.key_state() == "present" else 1
    if command == "fal":
        from . import costs
        endpoint, args, files, outdir, stem = _parse_fal_args(argv[1:])
        track: Dict[str, object] = {}
        result = fal_api.run_model(endpoint, args, files,
                                   job=costs.job_of(Path(outdir) / "x"), track=track)
        written = fal_api.download_results(result, outdir, stem)
        for path in written:  # paid for: kept until the 30-day cleanup
            storage.note("fal", path, files.values(), endpoint=endpoint)
        for path in written:
            print(f"OK  fal {endpoint}  ->  {path}")
        _print_cost(track, written)
        if not written:
            import json
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if command == "costs":
        return _costs_main(argv[1:])

    print(f"Unknown command {command!r}. Use: list | manifest | run | pdf2png | underbase | finish | send | upscale | cut-file | clean-work | rebuild | "
          "web-search | web-get | sheet | library | video | fal-status | fal | costs | help")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
