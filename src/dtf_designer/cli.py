"""Command-line interface for DTF Designer.

Subcommands:
  list                     Show all operations and workflows.
  manifest                 Print the JSON capability manifest (for agents).
  run <op> -i IN -o OUT    Apply an operation. Extra --key value pairs are
                           passed to the operation as parameters.
  pdf2png PDF [options]    PDF design -> print-ready PNG(s).
  underbase PNG [options]  RGBA PNG -> five white-underbase variants.
  upscale PNG -o OUT      AI upscale (fal, billed) keeping transparency.
  clean-work [DAYS]        Delete temporary files older than DAYS (default 7) under assets/
                           (received pictures, intermediates, previews). finish
                           also does this after every saved design.
  clean-work --job NAME    Delete one request's folder assets/output/work/NAME.
  finish PNG --name NAME [-o DIR] [--size W_CM H_CM] [--pad 1] [--preview PATH]
                           Final touch: crop to the design with a 1 px margin
                           and save as DIR/NAME.png (DIR defaults to ready_dir
                           in settings.json, else the project's ready folder). Never overwrites.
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
from typing import Dict, List, Tuple

from . import operations  # noqa: F401  (registers all built-in operations)
from .manifest import manifest_json
from .registry import all_operations, get
from .runner import coerce_params, run_operation
from .workflows import ai_upscale, clean_work, finish, pdf_to_png, underbase_set
from . import fal_api
from .refs_cli import REFS_COMMANDS, library_parser, refs_main, video_parser, web_search_parser


def _pdf2png_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py pdf2png",
                                description="Convert a PDF design to print-ready PNG(s).")
    p.add_argument("pdf", help="source PDF")
    p.add_argument("-o", "--outdir", default="assets/output", help="output folder")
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
    p.add_argument("-o", "--outdir", default="assets/output", help="output folder")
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


WORKFLOWS = {
    "pdf2png": ("PDF design -> print-ready PNG(s): vector supersampling or lossless raster "
                "extraction, optional watermark strip, crop, print-size scaling, DPI metadata.",
                _pdf2png_parser),
    "underbase": ("RGBA PNG -> <stem>_opaque / _reluctant / _partial / _surrounded / _white "
                  "white-ink underbase variants.", _underbase_parser),
    "finish": ("Final touch: crop to the design with a 1 px transparent margin (verified) and save "
               "as <outdir>/<name>.png under a short simple name. Never overwrites.", _finish_parser),
    "upscale": ("AI upscale (fal recraft crisp, ~4x, one billed call) that keeps the transparency: "
                "edge colours are spread under transparent pixels first, the alpha is resized back.",
                lambda: _upscale_parser()),
    "web-search": ("Find pictures on the web (free, no key), download the best N as 01.png ... and a "
                   "numbered sheet.png to choose from (show it to the user to pick a style).",
                   web_search_parser),
    "video": ("Download a video from a link (TikTok, Instagram, YouTube, Facebook; free, no key) or open "
              "a video file, and save its N sharpest frames spread over the video as 01.png ... plus a "
              "numbered sheet.png labelled with each frame's time.", video_parser),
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
    outdir, stem = "assets/output", "fal"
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


def main(argv: List[str] | None = None) -> int:
    try:
        return _main(argv)
    except (KeyError, ValueError, RuntimeError, FileNotFoundError) as exc:
        msg = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        print(f"ERROR  {msg}", file=sys.stderr)
        return 2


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
        out = finish(a.image, a.name, a.outdir, padding=a.pad, alpha_threshold=a.alpha_threshold,
                     preview=a.preview, preview_color=a.preview_color,
                     size_cm=tuple(a.size) if a.size else None, dpi=a.dpi,
                     grow_only=a.grow_only)
        from PIL import Image as _Im
        with _Im.open(out) as im:
            w, h = im.size
        print(f"OK  finish  ->  {out}  ({w}x{h} px = {w/a.dpi*2.54:.1f} x {h/a.dpi*2.54:.1f} cm at {a.dpi} DPI)")
        if not a.no_library:
            from . import library as lib
            try:
                e = lib.add(out, "design", out.stem, tags=a.tags, recipe=a.recipe,
                            source=f"made from {a.image}", liked=True)
                print(f"OK  library  ->  design #{e['id']} kept in {lib.library_dir()}")
            except Exception as exc:  # the design itself is saved; the library copy is a bonus
                print(f"WARNING  library copy failed: {exc}")
        try:  # temporary files are kept a week, so the user can still ask for changes
            removed = clean_work()
            if removed:
                print(f"OK  clean-work  ->  removed {len(removed)} temporary file(s) older than 7 days")
        except Exception as exc:
            print(f"WARNING  clean-work failed: {exc}")
        return 0

    if command in REFS_COMMANDS:
        return refs_main(command, argv[1:])

    if command == "clean-work":
        rest = argv[1:]
        if rest[:1] == ["--job"]:
            if len(rest) < 2:
                raise ValueError("clean-work --job needs a job folder name")
            removed = clean_work(job=rest[1])
            print(f"OK  clean-work  ->  removed assets/output/work/{rest[1]} ({len(removed)} file(s))")
            return 0
        days = float(rest[0]) if rest else 7
        removed = clean_work(days)
        print(f"OK  clean-work  ->  removed {len(removed)} file(s) older than {days:g} days from assets")
        return 0

    if command == "upscale":
        a = _upscale_parser().parse_args(argv[1:])
        out = ai_upscale(a.image, a.output)
        from PIL import Image as _Im
        with _Im.open(out) as im:
            print(f"OK  upscale  ->  {out}  ({im.size[0]}x{im.size[1]} px)")
        return 0

    if command == "fal-status":
        for line in fal_api.status_lines():
            print(line)
        return 0 if fal_api.key_state() == "present" else 1
    if command == "fal":
        endpoint, args, files, outdir, stem = _parse_fal_args(argv[1:])
        result = fal_api.run_model(endpoint, args, files)
        written = fal_api.download_results(result, outdir, stem)
        for path in written:
            print(f"OK  fal {endpoint}  ->  {path}")
        if not written:
            import json
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print(f"Unknown command {command!r}. Use: list | manifest | run | pdf2png | underbase | finish | upscale | clean-work | "
          "web-search | web-get | sheet | library | video | fal-status | fal | help")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
