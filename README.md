# Design Agent (built on DTF Designer)

A phone-first design agent for DTF printing, for people who are not technical:
they describe what they want (in their own language, from the Claude app) and
the agent makes a print-ready transparent PNG in the folder chosen at setup (default Downloads).
The agent's playbook is `AGENT.md`, setup steps are `agent/SETUP.md`, what it
learns about its user is in `learning/` (synced with a separate private repository,
never in this one).
The toolkit below does the image work.

## Install on a new PC (Windows)

1. On GitHub: **Code > Download ZIP**, unzip to a dedicated folder
   (e.g. `C:\Users\<name>\Projects\Design Agent`), or `git clone` it there.
2. Double-click **`install.bat`**. It installs Python if missing, the packages,
   asks for the fal key (saved only in `.env`, never uploaded), writes
   `settings.json` (asks where finished designs go: Downloads by default, the project's `ready` folder, or any path), and opens the
   extension folder with the folder path on the clipboard.
3. install.bat also links `learning/` to your **private profile repository** (address +
   a read/write key; Enter skips). Finish the rest in `agent/SETUP.md` (the
   extension, the Claude project, or the setup interview that writes
   `learning/profile.md`).

**New version:** merge to `main` on GitHub. The user's PC takes it by itself: a Windows
task runs `dtf.py update` once a day in the background, outside every chat.
**`update.bat`** does it at once. A change in `mcp_server.py` starts working when Claude
Desktop is reopened. If the agent changed a tool on that PC, the same task sends the change
to the private repository as a patch, to be checked before it goes public. install.bat links the folder to GitHub (installs
Git; the repository is public, so no key is needed), so updates replace code and docs,
and `agent/sync-learning.ps1` syncs `learning/` with the private profile repository
both ways (lessons and history keep both sides' lines; for the profile, what reached
GitHub first wins). The Claude project's instructions
(`agent/project-instructions.md`) say who does what and point at `agent/rules.md`, so
they rarely need pasting again. In a project with a main chat and threads, write
"refresh" there after an update to use it at once.

Not on GitHub on purpose: `.env` (fal key), `settings.json` (this PC's paths)
all images (`temp/`, `library/`, `*.png`, `*.jpg`, `*.webp`) and what the agent learns on each PC
(the `learning/` folder, a checkout of the private profile repository; new profiles start
from `agent/start/`). `tests/test_private.py` fails if such a file, a key, an e-mail
address or a real user folder gets into this repository.

Tooling for preparing artwork for **DTF (direct-to-film) printing**, with the
alpha channel treated as sacred.

One package, one CLI (`dtf.py`), two layers:

- **Operations** — one RGBA image in, one RGBA image out. Self-describing
  (name, summary, typed params, whether they may touch alpha), so a Claude agent
  can discover and call them. Alpha-preserving ops are verified after every run.
- **Workflows** — multi-file jobs built on the operations:
  `pdf2png` (PDF → print-ready PNG), `underbase` (RGBA PNG → five white-ink
  underbase variants), `finish` (1 px crop, 300 DPI, Hebrew name), `upscale`
  (fal, keeps transparency), `send` (finished designs to another computer on the
  local network), `clean-work` (deletes, shrinks and
  compresses temporary files by fixed rules) and `rebuild` (makes a cleaned-up
  file again).
- **References** — `web-search` / `web-get` (free picture search and download,
  numbered contact sheet to pick from), `sheet` (numbered grid of any
  pictures) and `library` (this PC's reference library of fabrics, logos,
  characters and every finished design, searchable by words in any language).

Runs from its own folder. Machine-specific folders (pattern references, the
DTF Ready output folder) are set in `settings.json` (made by `install.bat`, see
`settings.example.json`); on a new computer, edit only that file.

## Setup

```
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

No install step is needed to run — `dtf.py` puts `src/` on the path itself.

`pdf2png` additionally needs **poppler** (`pdftocairo`, `pdfimages`, `pdfinfo`):

- Windows: install the [poppler binaries](https://github.com/oschwartz10612/poppler-windows/releases) and add the `bin` folder to `PATH`
- Linux/WSL: `apt install poppler-utils`

Everything else needs only numpy + Pillow.

## fal.ai connection

AI models (image generation/editing, background removal, upscaling) run on
fal.ai through `fal-client` (in `requirements.txt`).

1. Create a key at https://fal.ai/dashboard/keys (API scope).
2. Copy `.env.example` to `.env` in this folder and put the key after `FAL_KEY=`.
   `.env` stays on this computer only (it is in `.gitignore`).
   Optional: a second key with the **BILLING** preset after `FAL_BILLING_KEY=`, so
   `py dtf.py costs` shows the real charge of each call, not only the estimate.
3. `py dtf.py fal-status` should say `FAL_KEY present` (no call is made).

Call a model: `py dtf.py fal <endpoint> [--file image_url=IN.png] [--prompt "..."] [-o DIR]`.

## Claude Desktop tools (mcp_server.py)

Claude Desktop runs commands in a sandbox that may have no internet, so fal
calls and saving to Downloads fail there. `mcp_server.py` is a small tool
program that Claude Desktop starts on Windows itself. Tools:

- `dtf(args)`: runs `dtf.py` with these arguments (run, finish, fal, fal-status, manifest, ...)
- `list_files(where)`: images in downloads / received / temp / ready / textures
- `copy_file(source, destination)`: e.g. Downloads -> temp/received, never overwrites
- `save_image_base64(data, file_name)`: saves image bytes into temp/received
- `view_image(path)`: preview of a result (transparency on a checkerboard)
- `read_text(path)` / `write_text(path, content, mode)`: .md/.txt/.json in this folder; `append` anywhere, `replace` only under learning/

Paths must be inside this folder, Downloads (or `downloads_dir` in
settings.json), `ready_dir` or `textures_dir`.

Install once:

1. `py -m pip install -r requirements.txt`
2. In Claude Desktop: Settings > Desktop app > Extensions "Manage" (or
   Settings > Extensions), drag `extension\design-tools.mcpb` from this folder
   onto the page and Install. When asked for the "Design Agent folder", paste
   this folder's full path.
3. It should then be listed under Local MCP servers on the same page.

The extension only starts this folder's `mcp_server.py` (with `py -3`), so
changes to `mcp_server.py` need no new extension. Rebuild it after changing
`extension/manifest.json`: `npx @anthropic-ai/mcpb pack extension extension/design-tools.mcpb`.
Claude Desktop no longer reads `claude_desktop_config.json`, so use the extension.

## Use

```
py dtf.py list        # every operation + workflow and its parameters
py dtf.py manifest    # machine-readable JSON (what agents read)
py dtf.py run <operation> -i IN.png -o OUT.png [--param value ...]
py dtf.py pdf2png <PDF> [options]
py dtf.py underbase <PNG> [options]
```

## Operations (`dtf.py run`)

| Operation        | What it does                                                            | Alpha  |
|------------------|-------------------------------------------------------------------------|--------|
| `invert_rgb`     | `255 - value` per channel; white ↔ black                                | kept   |
| `grayscale`      | Perceptual (Rec.601) grayscale                                          | kept   |
| `threshold`      | Binarize to pure black/white by a luminance cutoff                      | kept   |
| `recolor`        | Paint every pixel one solid colour; shape defined by alpha              | kept   |
| `color_to_alpha` | Knock a background colour out to transparency (with tolerance)          | writes |
| `white_to_alpha` | Knock a white background out with a soft anti-aliased edge ramp         | writes |
| `strip_white`    | Remove near-white drawn pixels (invisible white watermarks)             | writes |
| `alpha_harden`   | Snap partial alpha to 0/255 for clean printable edges                   | writes |
| `alpha_mask`     | Pixels selected by opacity (`opaque` / `any` / `partial`) → solid colour, rest transparent | writes |
| `surrounded`     | Pixels whose whole neighbourhood is non-transparent → solid white (eroded interior) | writes |
| `autocrop`       | Trim transparent margins to the artwork's bounding box (+padding)       | writes |
| `straighten_stripes` | Redraw wavy/tilted light stripes as straight, parallel, horizontal, evenly spaced bars (coloured art on top is kept) | writes |
| `background_to_alpha` | Remove a solid background colour only where it connects to the image border; same-coloured details inside the artwork are kept. | writes |
| `defog` | Remove a baked-in white fog/vignette fade at the bottom of a cut-out subject; fur fades to transparent instead of white. | writes |
| `erase_shape` | Erase the single separate shape that contains pixel (x, y), e.g. a divider line; everything else untouched. | writes |
| `fill_enclosed` | Fill background pockets closed in by solid artwork (not connected to the image border) with white; the outside background stays transparent and artwork edges are never whitened. | writes |
| `fit_aspect` | Crop to the artwork, then centre it on a transparent canvas of an exact W:H aspect ratio (smallest canvas that fits). | writes |
| `flatten_bg` | Composite onto a solid background colour (default white); output is fully opaque. | writes |
| `green_to_alpha` | Make every green pixel (any shade) transparent by hue; other colours stay opaque, edge green tint is despilled. | writes |
| `halftone` | Turn soft/semi-transparent areas (fog, glow) into solid printable dots; cut-out lettering stays crisp; alpha becomes 0/255. | writes |
| `ink_to_alpha` | Dark art on light paper (scan / low-res JPG) -> clean flat single-colour shape on transparency, upscaled with crisp edges. | writes |
| `mirror_dashed_bars` | Redraw the dashed lines beside a centre logo perfectly straight and make the left side an exact mirror of the right (or vice versa). | writes |
| `outline` | Add a solid contour/border (colour, width) around the design behind the art; outside edge only by default (`--inside fill/outline` for holes); canvas grows so nothing is cut off. | writes |
| `print_resize` | Scale to a physical print size at a given DPI (Lanczos), writing DPI metadata. | writes |
| `recolor_except_largest` | Recolour every separate shape (e.g. text) to one solid colour, leaving the largest shape (the main picture) untouched; alpha kept. | kept |
| `replace_centre_art` | Replace the centre artwork (between two side blocks) with another image, scaled to fit the old bounding box; side blocks untouched. | writes |
| `scale_main` | Scale the main picture (largest shape + its loose wisps) by a factor in place; text and other solid shapes stay put. | writes |
| `sharpen` | Alpha-aware unsharp mask (works on premultiplied colour so edges don't halo); also crisps the alpha edge. | writes |
| `texture_fill` | Fill dark art with a texture image (e.g. denim): black -> texture, white stays white, greys in between; alpha kept. | kept |
| `tint` | Recolour dark art keeping its shading/texture: black -> colour, white stays white, greys in between; alpha kept. | kept |
| `white_to_color` | Repaint only white/near-white pixels with one colour (default black); other colours and alpha are kept. | kept |

Every `run` carries the input's DPI metadata over to the output.

```
py dtf.py run invert_rgb     -i art.png -o art_inverted.png
py dtf.py run recolor        -i art.png -o art_gold.png --color "#C9A227"
py dtf.py run color_to_alpha -i art.png -o knockout.png --color "#FFFFFF" --tolerance 12
py dtf.py run alpha_mask     -i art.png -o base.png --mode partial --cutoff 160
py dtf.py run surrounded     -i art.png -o core.png --radius 1
py dtf.py run autocrop       -i art.png -o tight.png --padding 24
```

---

## Workflow: `pdf2png` — PDF to print-ready PNG

The converter inspects each PDF first, because the right strategy depends on what's inside:

| PDF type | Strategy | Why |
|---|---|---|
| **Vector** (paths only) | `pdftocairo` at 1200 DPI, then Lanczos downsample to the target size | Resolution is unlimited; supersampling keeps edges crisp |
| **Raster** (embedded image) | `pdfimages` lossless extraction at native resolution, then `white_to_alpha` | Rendering above the embedded image's own PPI only interpolates — it adds pixels, not detail |

It then optionally runs `strip_white`, `autocrop`s to the artwork, scales to a
physical print size, and writes a transparent and/or white-background PNG with
the DPI embedded.

| Option | Meaning |
|---|---|
| `-o, --outdir` | Output folder. Default `temp`. |
| `--dpi N` | Output DPI. Default 300. |
| `--print-size W H` | Fit artwork inside a W×H cm canvas, proportions preserved. |
| `--transparent` | Also write a tight-cropped PNG with an alpha background. |
| `--pad N` | Exactly N transparent pixels around the crop. Default 5. |
| `--strip-white` | Remove white vector shapes / invisible watermarks. |

**Why `--strip-white`:** some Illustrator PDFs carry a white vector watermark.
It's invisible on a white page, but once rendered with transparency it shows up
as opaque white blobs and inflates the crop box. DTF palettes never contain pure
white, so dropping any drawn pixel with `min(R,G,B) > 225` removes it cleanly.

## Workflow: `underbase` — white-ink underbase variants

"Background" means a fully transparent pixel (`alpha == 0`). Writes five files:

| Output | Rule | Same as |
|---|---|---|
| `*_opaque` | Only fully opaque pixels (`alpha == 255`) → white | `alpha_mask --mode opaque` |
| `*_reluctant` | Every pixel with any opacity (`alpha > 0`) → white | `alpha_mask --mode any` |
| `*_partial` | Pixels with `alpha >= --cutoff` → white | `alpha_mask --mode partial` |
| `*_surrounded` | Pixel → white only if **every** pixel within `--radius` is non-background (binary erosion); others untouched | `surrounded` |
| `*_white` | Original alpha kept, RGB forced to white | `recolor --color #FFFFFF` |

| Option | Meaning |
|---|---|
| `-o, --outdir` | Output folder. Default `temp`. |
| `--cutoff N` | Alpha threshold (1..254) for *partial*. Default 128. |
| `--radius N` | Neighbourhood radius for *surrounded*. Default 2 (5×5 = 24 px); 1 loosens it. |

White-on-transparent output looks invisible on a white page — view it against a
dark background.

## Full pipeline

```
py dtf.py pdf2png "temp\received\פיזור לאחורי.pdf" ^
    --print-size 15 12 --dpi 300 --strip-white --transparent --pad 5

py dtf.py underbase "temp\פיזור_לאחורי_transparent.png"
```

## Project layout

```
DTF Designer/
├── dtf.py                       # CLI entry point
├── operations_manifest.json     # generated: py dtf.py manifest > operations_manifest.json
├── requirements.txt
├── README.md
├── CLAUDE.md                    # how a Claude agent should drive this toolkit
├── src/dtf_designer/
│   ├── core.py                  # RGBA load/save (+DPI), alpha helpers, padding
│   ├── registry.py              # self-describing operation registry
│   ├── runner.py                # applies an op + enforces the alpha guarantee
│   ├── workflows.py             # pdf2png + underbase (multi-file jobs)
│   ├── manifest.py              # JSON manifest from registry + workflows
│   ├── cli.py                   # list / manifest / run / pdf2png / underbase / finish ...
│   ├── refs_cli.py              # web-search / web-get / sheet / library commands
│   ├── web.py                   # picture search + download (ddgs, or Bing read directly)
│   ├── library.py               # reference library (library/index.json + kind folders)
│   ├── storage.py               # what stays in temp/ and the library, and how small
│   ├── sheet.py                 # numbered contact sheets
│   └── operations/              # one module per operation (+ _template.py)
├── tests/test_operations.py     # pytest suite
├── library/                     # references + finished designs (this PC only)
└── temp/                        # temporary, deleted after 30 days (this PC only)
    ├── received/                # pictures the user sends
    └── <job>/                   # one request's steps
```

## Adding an operation

1. Copy `src/dtf_designer/operations/_template.py` to a new name.
2. Write the logic; take and return an `(H, W, 4)` uint8 array.
3. Decorate it with `@register(name=..., summary=..., params=[...])`. Leave
   `preserves_alpha=True` if it never touches transparency; set `False` if it must.
4. Add the module to the import list in `operations/__init__.py`.
5. Regenerate the manifest: `py dtf.py manifest > operations_manifest.json`.

## Tests

```
py -m pytest -q
```
