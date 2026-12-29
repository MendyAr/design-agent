# CLAUDE.md — DTF Designer

When working for the agent's user (chats in their language, finished designs to the output folder chosen at setup), read **AGENT.md** and `learning/profile.md` first; this file is the toolkit reference.

Image-manipulation toolkit for DTF (direct-to-film) printing. When asked to
manipulate an image, **use `dtf.py` — don't write ad-hoc image code.** If
nothing in the manifest fits, say so (or add an operation, see below) rather
than improvising.

## Routing a request

1. **Discover.** `python dtf.py manifest` prints live JSON — never hard-code the
   list. `operations[]`: one image in → one image out (`name`, `summary`,
   `preserves_alpha`, typed `params`). `workflows[]`: multi-file jobs
   (`usage`, `options`).
2. **Pick** by intent (quick map below, confirm against the manifest).
3. **Run.**
   ```
   python dtf.py run <op> -i IN -o OUT [--param value ...]
   python dtf.py pdf2png <PDF> [-o DIR] [--print-size W H] [--dpi N] [--transparent] [--pad N] [--strip-white]
   python dtf.py underbase <PNG> [-o DIR] [--cutoff N] [--radius N]
   python dtf.py upscale <PNG> -o OUT
   python dtf.py clean-work [DAYS] | --now [JOB] | --job JOB
   python dtf.py rebuild FILE
   python dtf.py web-search "QUERY" [-n 8] [--transparent] [-o DIR]
   python dtf.py web-get URL -o OUT
   python dtf.py sheet IMG [IMG ...] -o OUT
   python dtf.py video LINK|FILE -o DIR [-n 8] [--every 0.2]
   python dtf.py library add|find|list|show|update|use|remove|import ...
   python dtf.py finish <PNG> --name NAME [-o DIR] [--size W_CM H_CM [--grow-only]] [--dpi 300] [--pad 1] [--preview PATH]
   ```
   Param types: `int`, `float`, `bool` (`true`/`false`; bare `--flag` = true),
   `str`, `color` (`#RRGGBB`). Pass only params the manifest lists.
4. **Check the result line.** Success: `OK  <name>  ->  <path>`. Failure:
   `ERROR ...` + exit code 2, with the valid names/params listed — fix and retry,
   or report back.

On Windows use `py` instead of `python` if `python` isn't on PATH.

## Intent → command

| Request | Command |
|---|---|
| invert / make it white / flip black↔white | `run invert_rgb` |
| make it all one colour (gold, red…) | `run recolor --color #RRGGBB` |
| change one colour family to another, keep the shading (olive → burgundy, green camo → red camo) | `run hue_swap --color #RRGGBB [--hue_low 48 --hue_high 175] [--anchor 50]` — raise `--anchor` (75–90) if the result looks too bright/pink |
| colourway / pattern instead of plain white (winter colours, leopard/spotted, off-white) | `run pattern_color --style S [--palette P] [--size PX] [--seed N]` after `halftone`. S: winter · winter_dots (centre→out) · stripes/marble (`--angle`) · swirl · patches · rings · leopard_real (realistic) · image (`--texture "מנומר רפרנס.png" --size 150` = scale %; a bare file name is looked up in `textures_dir` from settings.json, where the pattern/fabric references live) · solid (`--color #F3EBDC` off-white). P presets (muted — DTF dislikes neon): winter, winter_out, aurora, icy_pastel, frost, nordic, berry_frost, pine, leopard_real, snow_leopard_real. Leopard/dark patterns: add `--protect 5` (up to 12 = more readable, less pattern) to keep black away from cut-out lettering. Alpha untouched. |
| clean scan to solid black & white | `run threshold --level N` |
| grayscale | `run grayscale` |
| remove white/solid background | `run color_to_alpha --color #FFFFFF --tolerance N` (hard edge) or `run white_to_alpha` (soft edge) |
| remove invisible white watermark | `run strip_white` |
| clean up fuzzy edges for printing | `run alpha_harden --cutoff N` |
| add contour / outline / border around the design | `run outline --width PX --color #RRGGBB` (default: border only around the outside, holes such as the inside of a hollow heart stay transparent; `--inside fill` fills holes with the border colour, `--inside outline` borders inner edges too; `--round false` for sharp corners). Fringe/hairs thinner than `--ignore_wisps` (6 px) are skipped so the border stays smooth; raise it for very hairy art, 0 to trace every hair. Canvas grows by the width. |
| clean up dots / specks / drips / crumbs around the design | `run remove_specks [--min_pct 2] [--grow 8] [--green_fringe true]` — drops loose pieces smaller than min_pct % of the biggest piece; `--green_fringe true` after a green-background cut-out (teal edge left by `green_to_alpha`): the fringe no longer holds dots on and is recoloured from the nearest art |
| trim empty space around it | `run autocrop --padding N` |
| final touch / finish / crop and name (always the last step for the user) | `finish IN --name "<simple name>" [-o DIR] [--size W_CM H_CM] [--preview P]` — crops to the design with a verified 1 px margin, saves `DIR/<name>.png` (DIR defaults to `ready_dir`), refuses to overwrite; `--size` scales the cropped design to fit W×H cm at 300 DPI (0 = set by the other side; `--grow-only` = only enlarge); output is always tagged 300 DPI; prints a `NOTE` (still saves) when both sides are over what the film takes, since the extra pixels are wasted (the "Max design width on the film (cm)" line in `learning/profile.md`, or `film_max_cm` in settings.json). See AGENT.md section 4 for naming. |
| save on another computer ("on the new computer") | `finish ... --to NAME` instead of `-o`; an existing file: `send FILE --to NAME`. Computers are named in settings.json (`computers`; setup: `send --set NAME "\\PC\Folder"`, `send --check`). If it is off the file waits in `outbox/` and goes with the next `finish`, `clean-work` or `send`. |
| AI upscale keeping transparency | `upscale IN -o OUT` — fal recraft crisp (~4x, one billed call); edge colours are spread under transparent pixels first, the alpha is resized back (crisp itself drops alpha). |
| find a character / logo / example picture on the web | `web-search "English words" [-n 8] [--transparent]` — downloads 01.png… + numbered `sheet.png` + `candidates.json` (source links) into `temp/web/<query>` (or `-o`). Free, no key: `ddgs` package if installed, else Bing read directly. One known link: `web-get URL -o OUT` (image link, or a page → its og:image). |
| design from a video / "the shirt in this TikTok" | `video LINK -o DIR [-n 8]` — downloads the video (yt-dlp: TikTok, Instagram, YouTube, Facebook …; or a local video file) and saves the N sharpest frames spread over it as 01.png… + numbered `sheet.png` with times. Then `run crop` the design, fal kontext flat redraw on green, `green_to_alpha`, `upscale` (AGENT.md section 7). |
| cut a rectangle out of a photo / frame | `run crop --left L --top T --right R --bottom B` (percent of width/height) |
| show a few options to pick from | `sheet A.png B.png … -o OUT` — numbered grid on a checkerboard |
| "like the one before", saved logos/fabrics/characters | `library find "words" [--kind fabric\|logo\|character\|design\|inspiration] [--sheet OUT]`; keep new ones with `library add FILE --kind K --name N --tags "..."`; `library use ID` prints the path. Library = `library_dir` in settings.json (default `library/`, never in git). `finish` adds every finished design (kind design) with `--tags`/`--recipe`; `--no-library` skips. `pattern_color --texture` also accepts a library fabric file name, entry name or `#ID`. |
| what did it cost / cost per design / monthly cost | `costs [--by design\|job\|day\|month\|model] [--since YYYY-MM-DD] [--until ...]` — every billed fal call (`fal`, `upscale`) is logged in `learning/costs.jsonl` with a free price estimate made before the call and its fal request id; `costs` (or `costs sync`) then reads the real charge from fal billing (needs `FAL_BILLING_KEY` in `.env`, a key with the BILLING preset; charges may appear late). `finish` links each design to its `temp/<job>` folder, so a design's cost = that job's calls. `costs list` = every call. |
| get the newest tools and rules from GitHub | `update` — a Windows task runs it once a day in the background (agent/daily-update.ps1); never run it in a chat with the user. Takes the newest `main`, installs new Python packages, saves changes made to the tools on this PC as `learning/tool-changes/<PC>.patch`, then `sync-learning`: `learning/` both ways through the private storage (`cloud.py`, keys in `.env`; without them it stays on this PC). Never touches `.env`, `settings.json`, `library/`, `temp/`. |
| clear old temporary files | `clean-work [DAYS]` — deletes files older than DAYS (default 30) anywhere under `temp/` (never the finished-designs folder or the library); `finish` runs it after every saved design. The same run tidies jobs untouched for 2 days (rules in `storage.py`, decided by script): print-size files that can be made again, videos, unused frames/web pictures, sheets, previews and cut-out green pictures are deleted; other big files shrink to 2048 px; PNGs become lossless WebP; `temp/` stays under `temp_max_mb` (settings.json, default 1024). `clean-work --now [JOB]` tidies without the 2-day wait. `clean-work --job NAME` deletes one request folder now. |
| a file in temp/ is gone or is now .webp | Give the old `.png` name: every command opens the `.webp` twin by itself (fal uploads and `copy_file` get a real PNG). "was cleaned up ... rebuild" = `rebuild temp/<job>/x.png` repeats its noted steps (an upscale among them is one billed call). |
| add fog / glow / cloud around a logo (logo cut out) | `run make_fog --spread PX --fade PX [--shape follow\|oval] [--rough 0-1]` (canvas grows), then `halftone --fade_pct 70` for dots, then `pattern_color` for a colourway |
| fog / glow / smoke → dots, halftone, "white dots instead of fog" | `run halftone --cell N --color #FFFFFF [--shape round\|square\|line\|stipple]` plus ONE fade control: `--fade PX` (dotted band of PX at the outer edge, core solid) · `--fade_pct P` (band = P% of edge→centre; 100 = fade from the centre) · `--hold PX` (solid PX around the cut-out art, then fade to the edge) · none = dot size follows the fog. Cut-out lettering stays crisp. Do it at final print size. |
| stripes are wavy / not straight / not parallel | `run straighten_stripes` (light stripes on dark; coloured art on top is kept) |
| PDF → PNG / at W×H cm | `pdf2png` (add `--strip-white` if white blobs appear once transparent) |
| dark logo/text on white or cream paper (JPG) → clean transparent shape | `run ink_to_alpha --scale 1 --color #000000` (then `recolor` for other colours) |
| white fog / vignette fade left at the bottom of a cut-out photo (e.g. animal fur fading to white) | `run defog --from_y Y` (Y = just below the face; add a 2nd pass first with `--reach 120 --edge_fade 80` for side fog) |
| remove one separate element (divider line, stray mark) | `run erase_shape --x X --y Y` (a pixel inside it) |
| make the picture bigger/smaller but keep the text where it is | `run scale_main --factor F [--anchor bottom\|center]` |
| text/other shapes one colour, keep the main picture as is | `run recolor_except_largest --color #RRGGBB` |
| preview on a solid background (e.g. black, for WhatsApp) | `run flatten_bg --color #000000` — display only, not for print |
| white underbase / white-ink layer | `underbase` for all five variants, or one: `run alpha_mask --mode opaque\|any\|partial`, `run surrounded --radius N`, `run recolor --color #FFFFFF` |

## fal.ai models (AI generation/editing, bg removal, upscale)

Use fal only when no local operation does the job (new art from an idea or
screenshot, AI edits, background removal on hard images, upscaling). Local ops
stay first for halftone, recolor, outline and the rest.

```
python dtf.py fal-status                      # local check, nothing billed
python dtf.py fal <endpoint> [--file NAME=PATH] [--key value ...] [-o DIR] [--name STEM]
```

- The key is `FAL_KEY` in `.env` next to dtf.py (see `.env.example`). Never
  print, copy or ask for it; if `fal-status` says absent, tell the user to add
  it there.
- Before calling a model, read its input schema on its fal.ai page and pass
  only the inputs it lists. `--file image_url=in.png` uploads a local file and
  passes its URL. For a list input (several reference pictures) number the
  name: `--file image_urls.1=a.png --file image_urls.2=b.png` sends
  `image_urls` as a list in that order.
- Every call is billed. Do not re-run a call whose result is unclear; check
  first. "out of credit" means the account needs credit.
- Every call is logged with an estimate and its request id (see `costs` above);
  the `COST` line after `OK` shows the estimate.
- Result files are saved to `-o DIR` (default `temp`) as
  `<name>_<n>.<ext>`; check them before handing over.

## Guarantees

- Input is converted to RGBA; output is always PNG RGBA.
- `preserves_alpha: true` ops are verified after running — if alpha changed the
  run fails instead of writing a bad file. When the user says "keep the
  transparency", prefer these.
- `preserves_alpha: false` ops rewrite alpha on purpose; use them only when the
  transparency itself should change.
- DPI metadata on the input is carried to the output.

## Conventions

- **The repository is public.** Never put in code, docs, tests, commit messages or pull
  requests: anything learned or known about the user or the helper, what they asked for,
  their pictures, keys, or real paths and computer names. That stays in `learning/`,
  `settings.json` and `.env` on each PC (all in .gitignore).
- **Tools changed on a user's PC** arrive through the private storage as
  `learning/tool-changes/<PC>.patch` (after `sync-learning`). To take one: read it,
  `check-private` it, `git apply --3way`, remove anything personal, improve it, add a
  test, and open a pull request here; the helper merges. A pull request is public the
  moment it opens, so check first. `learning/status/<PC>.txt` says when that PC last
  updated and what failed.
- `check-private FILE...` (or no file = the whole repository) finds keys, e-mail
  addresses, phone numbers, real user folders and the names in
  `learning/private-words.txt`. Run it before every push; it says where, not what.
- Machine-specific folders (pattern references, the DTF Ready folder) live only
  in `settings.json` next to `dtf.py`. Never write a laptop path anywhere else;
  on another computer only that file changes.

- Folders: `temp/received/` = pictures the user sends, `temp/<job>/` = one
  request's steps (workflows default to `temp/`); everything in `temp/` is
  deleted after 30 days (idle jobs are tidied and compressed earlier). `library/` = references and finished designs to keep.
  Finished designs go to `ready_dir` (default Downloads). Never overwrite the input; when chaining, write each
  step to a new file so intermediates can be inspected.
- White-on-transparent output looks blank on a white background — say so when
  handing it over.
- `pdf2png` needs poppler (`pdftocairo`, `pdfimages`, `pdfinfo`) on PATH; if it
  errors about poppler, tell the user rather than working around it.

## Adding an operation

Copy `src/dtf_designer/operations/_template.py`, implement
`(H, W, 4) uint8 -> (H, W, 4) uint8`, decorate with `@register(...)`
(`preserves_alpha=False` only if it must touch alpha), import it in
`operations/__init__.py`, add a test, then:

```
python dtf.py manifest > operations_manifest.json
python -m pytest -q
```

The test suite fails if `operations_manifest.json` is out of date.
