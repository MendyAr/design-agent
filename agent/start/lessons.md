# Lessons: what works

Read at the start of every chat. Rules for using and changing these: AGENT.md section 5.
This is the starting point for a new profile (copied to learning/lessons.md, which is synced with the private profile repository).

## A. How-to (tools that work)

- Prompts: "t-shirt print design" gives a T-shirt MOCKUP; "sticker artwork" gives a die-cut sticker with white border and shadow on a textured background. Recraft v3 ignores an exact background colour (asked #00FF00, got pastel). Recraft `vector_illustration` returns an SVG (can't finish it). Say "standalone flat graphic artwork"; for a background you can key out, prefer Kontext text-to-image with bright green, else plan birefnet.
- `dtf.py upscale IN -o OUT` = crisp upscale that keeps transparency (crisp alone returns RGB, alpha lost). Low-res screenshot: birefnet first, autocrop, then upscale.
- Logo-style glam designs (gold, glitter, 3D, pop): `fal-ai/flux-pro/kontext/text-to-image` with `--num_images 2 --aspect_ratio 1:1 --output_format png --safety_tolerance 5`, prompt asking for a plain bright green background, spelled the logo text right.
- Green-background art: local `green_to_alpha` beat birefnet (birefnet dropped small sparkle stars and left green fringes). Upscale (`recraft/upscale/crisp`, returns .webp) the GREEN original first, then green_to_alpha (the upscaler may not keep transparency).
- Copying a pattern from a fabric photo: DON'T redraw it by code (letters, shapes and colours come out wrong). DO: `fal-ai/flux-pro/kontext` with the clearest photo as image_url, prompt "turn this photo of fabric into a perfectly flat, straight-on, print-ready seamless pattern swatch, keep exactly the same motifs, shapes, letters, spacing and arrangement, two flat colours, remove texture/sheen/lighting/folds/perspective, crisp vector-like edges", `--aspect_ratio 1:1 --output_format png --safety_tolerance 5` (1:2 not allowed; 9:16 is). Then locally: threshold to a two-tone mask, repeat rows/columns by the pattern period to reach the needed size, upscale the mask (2x Lanczos, blur 1.2, threshold, downsample) for crisp edges, and paint each colourway with colours sampled from the photos.
- Characters: `fal-ai/recraft/v3/text-to-image` with `--style digital_illustration --size square_hd` (~$0.04, returns 1024px+ .webp). It may add a ground shadow despite "no shadow"; `fal-ai/birefnet` with `--model "General Use (Heavy)" --operating_resolution 2048x2048 --output_format png` removes background AND shadow cleanly and keeps thin parts. Check cut-outs on a white background too (black outlines vanish on black).
- Outline after enlarging hairy/fringed art: raise `--ignore_wisps` with the enlargement (about 6 x scale, e.g. 20 at 3x), otherwise the outline traces each hair and gets bumpy blobs.
- Faces of real people (test Dec 2026, one fictional face, ask: turn head, laugh, arms crossed; face match by ArcFace, 1 = identical): gpt-image-2 edit 0.92 (turned only slightly), nano-banana-3 edit 0.79 (turned more), nano-banana-pro 0.72, flux-2-pro 0.67 (both turned most, face changed visibly), seedream v5 lite 0.93 (did not turn at all). Bigger pose change = more face drift. Keep the original face pixels whenever the pose may stay (cut out + build around it, or masked edit). Face swap back with `fal-ai/face-swap` (base_image_url = result, swap_image_url = original photo) after a pose change: 0.79 to 0.89 and 0.67 to 0.87, slightly softer JPG, small marks can vanish.
- Always look at the input before naming it.
- Halftone looks much better with the local `halftone` operation than asking an image model for it.
- Colour-based background removers fail on complex art; use fal `fal-ai/birefnet` for those.

## B. The user's taste (defaults with context, never rules)

(empty: filled from the user's feedback)
