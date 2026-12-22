"""Tests for DTF Designer operations. Run with: python -m pytest -q"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dtf_designer import operations  # noqa: F401,E402  (registers ops)
from dtf_designer.core import assert_alpha_preserved  # noqa: E402
from dtf_designer.registry import all_operations, get  # noqa: E402


def sample() -> np.ndarray:
    """A small RGBA fixture with varied colour and alpha."""
    arr = np.zeros((4, 4, 4), dtype=np.uint8)
    arr[..., 0] = [[255, 200, 100, 0]] * 4      # R
    arr[..., 1] = [[255, 150, 50, 0]] * 4       # G
    arr[..., 2] = [[255, 100, 0, 0]] * 4        # B
    arr[..., 3] = [[255, 128, 64, 5]] * 4       # A (varied, incl. near-transparent)
    return arr


def test_invert_rgb_maps_white_to_black_and_keeps_alpha():
    arr = sample()
    out = get("invert_rgb").fn(arr)
    assert np.array_equal(out[..., :3], 255 - arr[..., :3])
    assert_alpha_preserved(arr, out)
    # pure white -> pure black
    assert tuple(out[0, 0, :3]) == (0, 0, 0)


def test_invert_non_white_is_not_pure_black():
    arr = sample()
    out = get("invert_rgb").fn(arr)
    # the (200,150,100)-ish pixel must not collapse to pure black
    assert tuple(out[0, 1, :3]) != (0, 0, 0)


def test_grayscale_keeps_alpha_and_equalizes_channels():
    arr = sample()
    out = get("grayscale").fn(arr)
    assert_alpha_preserved(arr, out)
    assert np.array_equal(out[..., 0], out[..., 1])
    assert np.array_equal(out[..., 1], out[..., 2])


def test_threshold_is_binary():
    arr = sample()
    out = get("threshold").fn(arr, level=128)
    vals = np.unique(out[..., :3])
    assert set(vals.tolist()).issubset({0, 255})


def test_recolor_paints_solid_and_keeps_alpha():
    arr = sample()
    out = get("recolor").fn(arr, color="#FF0000")
    assert_alpha_preserved(arr, out)
    assert (out[..., 0] == 255).all() and (out[..., 1] == 0).all() and (out[..., 2] == 0).all()


def test_color_to_alpha_knocks_out_white():
    arr = sample()
    out = get("color_to_alpha").fn(arr, color="#FFFFFF", tolerance=0)
    assert out[0, 0, 3] == 0          # white pixel became transparent
    assert out[0, 2, 3] == arr[0, 2, 3]  # non-white pixel alpha unchanged


def test_color_to_alpha_feather_softens_edge_and_decontaminates():
    # A near-white pixel just outside tolerance simulates an anti-aliased /
    # JPEG-blurred edge between artwork and the knocked-out background.
    arr = np.zeros((1, 1, 4), dtype=np.uint8)
    arr[0, 0] = [230, 230, 230, 255]
    out = get("color_to_alpha").fn(arr, color="#FFFFFF", tolerance=10, feather=40)
    # feathered: partially transparent rather than left fully opaque
    assert 0 < out[0, 0, 3] < 255
    # decontaminated: colour pulled further from the knocked-out white,
    # not left tinted toward it
    assert out[0, 0, 0] < 230


def test_color_to_alpha_feather_zero_matches_old_hard_edge():
    arr = sample()
    out = get("color_to_alpha").fn(arr, color="#FFFFFF", tolerance=0, feather=0)
    assert out[0, 0, 3] == 0
    assert out[0, 2, 3] == arr[0, 2, 3]
    assert tuple(out[0, 2, :3]) == tuple(arr[0, 2, :3])  # no decontamination


def test_color_to_alpha_defringe_sweeps_adjacent_halo():
    # Simulates JPEG ringing: a mid-grey pixel right next to the knocked-out
    # background, far outside tolerance+feather on its own.
    arr = np.zeros((1, 3, 4), dtype=np.uint8)
    arr[0, 0] = [0, 0, 0, 255]         # pure background
    arr[0, 1] = [40, 40, 40, 255]      # compression ring, outside tolerance+feather
    arr[0, 2] = [255, 255, 255, 255]   # real artwork
    out = get("color_to_alpha").fn(arr, color="#000000", tolerance=10, feather=10)
    assert out[0, 0, 3] == 0
    assert 0 < out[0, 1, 3] < 255      # ring pixel swept despite being far outside the base ramp
    assert out[0, 1, 0] > 40           # decontaminated brighter, not left dark
    assert out[0, 2, 3] == 255         # real artwork untouched


def test_color_to_alpha_defringe_can_be_disabled():
    arr = np.zeros((1, 3, 4), dtype=np.uint8)
    arr[0, 0] = [0, 0, 0, 255]
    arr[0, 1] = [40, 40, 40, 255]
    arr[0, 2] = [255, 255, 255, 255]
    out = get("color_to_alpha").fn(
        arr, color="#000000", tolerance=10, feather=10, defringe=False
    )
    assert out[0, 1, 3] == 255         # ring pixel left untouched when disabled


def test_alpha_harden_snaps_alpha():
    arr = sample()
    out = get("alpha_harden").fn(arr, cutoff=128)
    assert set(np.unique(out[..., 3]).tolist()).issubset({0, 255})


def test_autocrop_trims_transparent_margins():
    arr = np.zeros((10, 10, 4), dtype=np.uint8)
    arr[3:6, 4:7, 3] = 255  # opaque block
    out = get("autocrop").fn(arr, alpha_threshold=0, padding=0)
    assert out.shape[:2] == (3, 3)


def test_autocrop_default_padding_is_15():
    arr = np.zeros((10, 10, 4), dtype=np.uint8)
    arr[3:6, 4:7, 3] = 255
    out = get("autocrop").fn(arr)
    assert out.shape[:2] == (3 + 2 * 15, 3 + 2 * 15)


def test_autocrop_padding():
    arr = np.zeros((10, 10, 4), dtype=np.uint8)
    arr[3:6, 4:7, 3] = 255
    out = get("autocrop").fn(arr, padding=5)
    assert out.shape[:2] == (13, 13)
    assert out[:5, :, 3].max() == 0


def test_alpha_mask_modes():
    arr = sample()  # alpha columns: 255, 128, 64, 5
    expected = {"opaque": [255, 0, 0, 0], "any": [255, 255, 255, 255], "partial": [255, 255, 0, 0]}
    for mode, alpha_row in expected.items():
        out = get("alpha_mask").fn(arr, mode=mode, cutoff=128)
        assert out[0, :, 3].tolist() == alpha_row, mode
        assert (out[out[..., 3] == 255][:, :3] == 255).all()   # selected -> white
        assert (out[out[..., 3] == 0] == 0).all()               # rest -> transparent


def test_surrounded_erodes_edges_only():
    arr = np.zeros((9, 9, 4), dtype=np.uint8)
    arr[..., 0] = 10
    arr[1:8, 1:8, 3] = 200  # 7x7 blob inside a transparent frame
    out = get("surrounded").fn(arr, radius=2)
    painted = (out[..., 3] == 255) & (out[..., 0] == 255)
    assert painted.sum() == 9 and painted[3:6, 3:6].all()      # 3x3 core only
    assert out[1, 1, 3] == 200 and out[1, 1, 0] == 10           # edge left as-is
    out1 = get("surrounded").fn(arr, radius=1)
    assert ((out1[..., 3] == 255)).sum() == 25                   # 5x5 core


def test_strip_white_removes_near_white_only():
    arr = sample()
    out = get("strip_white").fn(arr, cutoff=225)
    assert tuple(out[0, 0]) == (0, 0, 0, 0)                      # white removed
    assert np.array_equal(out[:, 1:], arr[:, 1:])                # rest untouched


def test_white_to_alpha_ramp():
    arr = np.full((1, 4, 4), 255, dtype=np.uint8)
    arr[0, :, :3] = np.array([250, 235, 225, 100])[:, None]
    out = get("white_to_alpha").fn(arr)
    assert out[0, :, 3].tolist() == [0, 127, 255, 255]


def test_underbase_workflow_writes_five_files(tmp_path):
    from dtf_designer.core import save_rgba
    from dtf_designer.workflows import underbase_set

    src = save_rgba(sample(), tmp_path / "art.png")
    paths = underbase_set(src, tmp_path / "out", log=lambda *_: None)
    assert sorted(p.name for p in paths) == sorted(
        f"art_{s}.png" for s in ("opaque", "reluctant", "partial", "surrounded", "white"))


def test_runner_preserves_dpi(tmp_path):
    from PIL import Image
    from dtf_designer.runner import run_operation

    src = tmp_path / "in.png"
    Image.fromarray(sample(), "RGBA").save(src, dpi=(300, 300))
    out = run_operation("invert_rgb", src, tmp_path / "out.png")
    assert round(Image.open(out).info["dpi"][0]) == 300


def test_every_operation_is_discoverable():
    names = {op.name for op in all_operations()}
    assert {"invert_rgb", "grayscale", "threshold", "recolor", "color_to_alpha",
            "autocrop", "alpha_harden", "alpha_mask", "surrounded",
            "strip_white", "white_to_alpha"} <= names


def test_manifest_lists_workflows():
    from dtf_designer.manifest import build_manifest

    assert {w["name"] for w in build_manifest()["workflows"]} == {"pdf2png", "underbase", "finish", "send", "upscale",
                                                                  "web-search", "video", "library", "costs",
                                                                  "cut-file"}


def test_manifest_file_is_up_to_date():
    """operations_manifest.json must match the live registry.

    Regenerate with: python dtf.py manifest > operations_manifest.json
    """
    import json
    from pathlib import Path
    from dtf_designer.manifest import build_manifest

    saved = Path(__file__).resolve().parent.parent / "operations_manifest.json"
    assert json.loads(saved.read_text(encoding="utf-8")) == build_manifest()


def test_print_resize_hits_300dpi_canvas():
    arr = np.full((10, 10, 4), 255, dtype=np.uint8)
    out = get("print_resize").fn(arr, width_cm=2.54, height_cm=2.54, dpi=300)
    assert out.shape == (300, 300, 4)


def test_background_to_alpha_only_removes_border_connected_background():
    arr = np.zeros((20, 20, 4), dtype=np.uint8)
    arr[..., :3] = (135, 180, 212)   # background
    arr[..., 3] = 255
    arr[5:15, 5:15, :3] = (200, 30, 30)       # artwork
    arr[8:10, 8:10, :3] = (135, 180, 212)     # bg-coloured detail inside artwork
    out = get("background_to_alpha").fn(arr, color="#87B4D4", tolerance=10, feather=0)
    assert out[0, 0, 3] == 0                   # border background removed
    assert out[6, 6, 3] == 255                 # artwork kept
    assert out[8, 8, 3] == 255                 # enclosed same-colour detail kept


def test_fill_enclosed_fills_holes_not_outside():
    arr = np.zeros((9, 9, 4), dtype=np.uint8)
    arr[2:7, 2:7] = (0, 0, 0, 255)      # black ring...
    arr[4, 4] = (0, 0, 0, 0)            # ...with a closed hole
    out = get("fill_enclosed").fn(arr)
    assert tuple(out[4, 4]) == (255, 255, 255, 255)
    assert out[0, 0, 3] == 0 and out[8, 8, 3] == 0   # outside untouched
    assert np.array_equal(out[2:7, 2:7][arr[2:7, 2:7, 3] == 255], arr[2:7, 2:7][arr[2:7, 2:7, 3] == 255])


def test_fill_enclosed_open_gap_is_not_filled():
    arr = np.zeros((9, 9, 4), dtype=np.uint8)
    arr[2:7, 2:7] = (0, 0, 0, 255)
    arr[4, 4:7] = (0, 0, 0, 0)          # channel to the outside
    out = get("fill_enclosed").fn(arr)
    assert out[4, 4, 3] == 0


def test_fill_enclosed_faint_ring_does_not_enclose():
    arr = np.zeros((9, 9, 4), dtype=np.uint8)
    arr[2:7, 2:7] = (0, 0, 0, 40)       # wispy ring (alpha 40) ...
    arr[3:6, 3:6] = (0, 0, 0, 0)        # ... around a pocket
    out = get("fill_enclosed").fn(arr)
    assert out[4, 4, 3] == 0            # faint haze is not a wall


def test_fill_enclosed_wall_colour_not_whitened():
    arr = np.zeros((9, 9, 4), dtype=np.uint8)
    arr[2:7, 2:7] = (10, 10, 10, 200)   # fairly solid, anti-aliased wall
    arr[4, 4] = (0, 0, 0, 0)
    out = get("fill_enclosed").fn(arr)
    assert tuple(out[4, 4]) == (255, 255, 255, 255)
    assert tuple(out[4, 3]) == (10, 10, 10, 255)   # seam: colour kept, made opaque
    assert tuple(out[2, 2]) == (10, 10, 10, 200)   # elsewhere untouched


def test_flatten_bg_composites_onto_colour_and_is_opaque():
    arr = sample()
    out = get("flatten_bg").fn(arr, color="#FFFFFF")
    assert (out[..., 3] == 255).all()
    # fully opaque pixel keeps its colour
    assert tuple(out[0, 0, :3]) == (255, 255, 255)
    # transparent-ish pixel becomes (almost) background white
    assert out[0, 3, :3].min() >= 250
    # fully transparent black -> background
    z = np.zeros((1, 1, 4), dtype=np.uint8)
    assert tuple(get("flatten_bg").fn(z, color="#FFFFFF")[0, 0]) == (255, 255, 255, 255)


def test_background_to_alpha_seed_edges_limits_where_removal_starts():
    arr = np.zeros((10, 10, 4), dtype=np.uint8)
    arr[..., :3] = 255
    arr[..., 3] = 255
    arr[4:, :, :3] = (200, 30, 30)     # artwork cropped by the bottom edge
    arr[9, 3:7, :3] = 255              # white pixels touching the bottom edge
    out = get("background_to_alpha").fn(arr, color="#FFFFFF", tolerance=5, feather=0, seed_edges="t")
    assert out[0, 0, 3] == 0
    assert out[9, 4, 3] == 255


def _dashed_fixture() -> np.ndarray:
    """dashes | centre block | dashes, with wobbly dashed lines."""
    arr = np.zeros((90, 700, 4), dtype=np.uint8)
    arr[..., :3] = (10, 12, 30)
    def dashes(x0, x1, tilt):
        for y0 in (20, 45, 70):
            for x in range(x0, x1 - 20, 34):
                yy = y0 + int((x - x0) * tilt)
                arr[yy - 2:yy + 3, x:x + 22, 3] = 255
    dashes(10, 250, 0.01)
    dashes(450, 690, -0.01)
    arr[10:80, 300:400, 3] = 255
    return arr


def test_mirror_dashed_bars_is_exact_mirror_and_keeps_centre():
    arr = _dashed_fixture()
    out = get("mirror_dashed_bars").fn(arr, side="right")
    assert out.shape == arr.shape
    assert np.array_equal(out[:, 300:400], arr[:, 300:400])
    cx2 = 300 + 399
    left = out[:, :290, 3]
    right_mirrored = np.zeros_like(left)
    for x in range(410, 700):
        if 0 <= cx2 - x < 290:
            right_mirrored[:, cx2 - x] = out[:, x, 3]
    assert np.array_equal(left, right_mirrored)


def test_fit_aspect_is_exact_ratio():
    arr = np.zeros((10, 120, 4), dtype=np.uint8)
    arr[..., 3] = 255
    out = get("fit_aspect").fn(arr, ratio_w=55, ratio_h=4)
    assert out.shape[1] * 4 == out.shape[0] * 55
    assert out.shape[1] >= 120 and out.shape[0] >= 10


def test_sharpen_keeps_shape_and_flat_areas():
    arr = np.zeros((20, 20, 4), dtype=np.uint8)
    arr[5:15, 5:15] = (20, 30, 60, 255)
    out = get("sharpen").fn(arr)
    assert out.shape == arr.shape
    assert tuple(out[10, 10]) == (20, 30, 60, 255)


def test_ink_to_alpha_makes_flat_shape_and_scales():
    arr = np.full((20, 40, 4), 255, dtype=np.uint8)
    arr[5:15, 10:30, :3] = 20          # dark rectangle on white
    out = get("ink_to_alpha").fn(arr, scale=2.0, color="#112233")
    assert out.shape == (40, 80, 4)
    assert tuple(out[20, 40]) == (0x11, 0x22, 0x33, 255)
    assert out[0, 0, 3] == 0


def test_replace_centre_art_keeps_sides_and_swaps_centre(tmp_path):
    from PIL import Image
    arr = _dashed_fixture()
    art = np.zeros((10, 40, 4), dtype=np.uint8)
    art[..., 0] = 255
    art[..., 3] = 255
    p = tmp_path / "art.png"
    Image.fromarray(art, "RGBA").save(p)
    out = get("replace_centre_art").fn(arr, art=str(p), min_gap=40)
    assert np.array_equal(out[:, :290], arr[:, :290])
    assert np.array_equal(out[:, 410:], arr[:, 410:])
    assert (out[45, 350] == (255, 0, 0, 255)).all()


def test_straighten_stripes_makes_wavy_stripes_straight_and_even():
    h, w = 360, 420
    yy, xx = np.mgrid[0:h, 0:w]
    wave = 5 * np.sin(xx / 45.0) + 0.03 * (xx - w / 2)        # wavy + tilted
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[..., 3] = 255
    arr[(((yy - wave - 20) % 30) < 14) & (yy > 30) & (yy < 330)] = 255
    out = get("straighten_stripes").fn(arr)
    assert out.shape == arr.shape
    white = out[..., :3].min(2) > 128
    tops = []
    for x in range(30, w - 30, 10):
        col = white[60:300, x].astype(np.int8)
        d = np.diff(np.r_[0, col, 0])
        st, en = np.where(d == 1)[0], np.where(d == -1)[0]
        tops.append(st[(st > 0) & (en < len(col))])           # whole stripes only
    assert len({len(t) for t in tops}) == 1                    # same stripes in every column
    t = np.array(tops)
    assert (t.max(0) - t.min(0)).max() <= 2                    # straight and horizontal
    assert set(np.diff(np.median(t, axis=0)).astype(int)) == {30}   # evenly spaced


def test_white_to_color_repaints_white_only_and_keeps_alpha():
    arr = sample()
    arr[0, 2, :3] = (217, 150, 170)  # pink stays pink
    out = get("white_to_color").fn(arr, color="#000000")
    assert_alpha_preserved(arr, out)
    assert tuple(out[0, 0, :3]) == (0, 0, 0)          # white -> black
    assert tuple(out[0, 2, :3]) == (217, 150, 170)    # colour untouched
    assert tuple(out[0, 1, :3]) == (200, 150, 100)    # saturated orange untouched


def test_tint_maps_black_to_colour_keeps_white_and_alpha():
    arr = np.zeros((1, 3, 4), np.uint8)
    arr[0, 0, :3] = 0
    arr[0, 1, :3] = 255
    arr[0, 2, :3] = 128
    arr[..., 3] = [255, 200, 50]
    out = get("tint").fn(arr, color="#FF0000")
    assert tuple(out[0, 0, :3]) == (255, 0, 0)
    assert tuple(out[0, 1, :3]) == (255, 255, 255)
    assert out[0, 2, 1] == out[0, 2, 2] and 0 < out[0, 2, 1] < 255
    assert (out[..., 3] == arr[..., 3]).all()


def test_texture_fill_uses_texture_keeps_white_and_alpha(tmp_path):
    from PIL import Image as _I
    tex = np.zeros((40, 40, 3), np.uint8); tex[..., 2] = 200; tex[::2, :, 0] = 50
    p = tmp_path / "tex.png"; _I.fromarray(tex).save(p)
    arr = np.zeros((90, 70, 4), np.uint8); arr[:, 35:, :3] = 255; arr[..., 3] = 180
    out = get("texture_fill").fn(arr, texture=str(p))
    assert (out[:, 35:, :3] == 255).all()
    assert out[:, :35, 2].mean() > 150 and out[:, :35, 1].max() < 10
    assert (out[..., 3] == arr[..., 3]).all()


def _fog_fixture() -> np.ndarray:
    """White fog: alpha ramps 0 -> 255 left to right, with a clear 'letter' hole."""
    arr = np.full((60, 120, 4), 255, dtype=np.uint8)
    arr[..., 3] = np.tile(np.linspace(0, 255, 120).astype(np.uint8), (60, 1))
    arr[20:40, 90:110, 3] = 0  # knocked-out shape inside the dense area
    return arr


def test_halftone_alpha_is_binary_and_follows_density():
    arr = _fog_fixture()
    for shape in ("round", "square", "line", "stipple"):
        out = get("halftone").fn(arr, cell=8, shape=shape)
        assert set(np.unique(out[..., 3]).tolist()) <= {0, 255}
        cov = out[..., 3] > 0
        assert cov[:, :15].mean() < 0.05          # faint side is (almost) empty
        assert cov[:, 60:80].mean() > cov[:, 25:45].mean()  # more ink where denser
        assert cov[:5, 112:].all()                 # alpha >= high prints solid
        assert not cov[20:40, 90:110].any()        # knocked-out hole stays clear
        assert np.array_equal(out[..., :3], arr[..., :3])  # colour untouched


def test_halftone_rejects_bad_shape():
    import pytest
    with pytest.raises(ValueError):
        get("halftone").fn(_fog_fixture(), shape="hexagon")


def _badge_fixture() -> np.ndarray:
    """Fog disc: solid core, soft outer edge, noisy specks, a cut-out letter."""
    h = w = 200
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(yy - 100, xx - 100)
    alpha = np.clip((90 - r) / 40.0, 0, 1) * 235  # solid inside r<50, fades to 0 at r=90
    rng = np.random.default_rng(0)
    alpha[rng.random((h, w)) < 0.01] = 0           # 1-px noise specks in the fog
    alpha[85:115, 90:110] = 0                       # knocked-out "letter"
    arr = np.full((h, w, 4), 240, dtype=np.uint8)
    arr[..., 3] = alpha.astype(np.uint8)
    return arr


def test_halftone_fade_keeps_core_solid_and_letter_clear():
    arr = _badge_fixture()
    out = get("halftone").fn(arr, cell=8, fade=25, color="#FFFFFF")
    ink = out[..., 3] == 255
    assert set(np.unique(out[..., 3]).tolist()) <= {0, 255}
    yy, xx = np.mgrid[0:200, 0:200]
    r = np.hypot(yy - 100, xx - 100)
    letter = np.zeros_like(ink); letter[85:115, 90:110] = True
    core = (r < 55) & ~letter
    core[83:117, 88:112] = False                    # ignore the letter's 2-px edge
    assert ink[core].all()                          # specks filled, core uniform
    assert not ink[letter].any()                    # letter stays clear
    band = (r > 70) & (r < 85)
    assert 0.02 < ink[band].mean() < 0.9            # dots only in the outer band
    assert (out[ink][:, :3] == 255).all()           # uniform colour


def test_halftone_hold_and_fade_pct():
    arr = _badge_fixture()
    letter = np.zeros((200, 200), bool); letter[85:115, 90:110] = True
    yy, xx = np.mgrid[0:200, 0:200]
    r = np.hypot(yy - 100, xx - 100)
    # hold: solid envelope hugging the letter, dots further out
    out = get("halftone").fn(arr, cell=8, hold=10, color="#FFFFFF")
    ink = out[..., 3] == 255
    ring = np.zeros_like(letter); ring[79:121, 84:116] = True; ring &= ~letter
    ring[83:117, 88:112] = False                      # skip the 2-px anti-aliased edge
    assert ink[ring].all() and not ink[letter].any()
    assert ink[(r > 60) & (r < 85)].mean() < 0.9      # fading towards the edge
    # fade_pct=100: fade reaches the centre, so the core is NOT fully solid
    out = get("halftone").fn(arr, cell=8, fade_pct=100)
    ink = out[..., 3] == 255
    assert not ink[(r > 35) & (r < 45)].all()
    assert not ink[letter].any()


def test_defog_removes_smooth_white_fade_keeps_dark_and_other_shapes():
    arr = np.zeros((300, 300, 4), dtype=np.uint8)
    arr[20:280, 20:200] = [40, 40, 40, 255]          # dark subject
    arr[200:280, 20:200, :3] = 235                    # opaque white fog at its bottom
    arr[100:110, 230:290] = [0, 0, 0, 255]            # separate small shape (text)
    out = get("defog").fn(arr, from_y=150)
    assert out[260, 100, 3] < 20                      # fog gone
    assert out[60, 100, 3] == 255 and out[60, 100, 0] == 40   # top of subject untouched
    assert (out[100:110, 230:290] == arr[100:110, 230:290]).all()  # text untouched


def test_defog_keeps_solid_black_touching_the_edge():
    arr = np.zeros((300, 300, 4), dtype=np.uint8)
    arr[20:260, 20:200] = [40, 40, 40, 255]
    arr[180:260, 20:200, :3] = 235                    # fog
    arr[260:275, 100:115] = [0, 0, 0, 255]            # black dot touching the fog edge
    out = get("defog").fn(arr, from_y=150, edge_fade=80)
    assert (out[260:275, 100:115, 3] == 255).all()


def test_recolor_except_largest_keeps_main_shape():
    arr = np.zeros((50, 50, 4), dtype=np.uint8)
    arr[5:35, 5:35] = [10, 80, 30, 255]               # main picture
    arr[40:45, 40:48] = [0, 0, 0, 200]                # text
    out = get("recolor_except_largest").fn(arr, color="#FFFFFF")
    assert (out[5:35, 5:35] == arr[5:35, 5:35]).all()
    assert (out[40:45, 40:48, :3] == 255).all() and (out[40:45, 40:48, 3] == 200).all()


def test_erase_shape_removes_only_that_shape():
    arr = np.zeros((40, 40, 4), dtype=np.uint8)
    arr[5:35, 5:8] = [0, 0, 0, 255]                   # bar
    arr[5:15, 20:30] = [0, 0, 0, 255]                 # letter
    out = get("erase_shape").fn(arr, x=6, y=20)
    assert out[5:35, 5:8, 3].max() == 0 and (out[5:15, 20:30] == arr[5:15, 20:30]).all()


def test_scale_main_shrinks_picture_keeps_text():
    arr = np.zeros((200, 200, 4), dtype=np.uint8)
    arr[20:120, 50:150] = [90, 90, 90, 255]           # main picture
    arr[10, 30] = [90, 90, 90, 40]                     # loose faint wisp
    arr[150:170, 40:60] = [0, 0, 0, 255]              # solid text
    out = get("scale_main").fn(arr, factor=0.5)
    assert (out[150:170, 40:60] == arr[150:170, 40:60]).all()
    ys, xs = np.where(out[..., 3][:140] > 128)
    assert abs((ys.max() - ys.min() + 1) - 50) <= 2 and ys.max() == 119   # half height, bottom kept
    assert out[10, 30, 3] == 0                         # wisp moved with the picture


def test_pattern_color_styles_keep_alpha():
    arr = np.zeros((120, 140, 4), np.uint8); arr[..., :3] = 255
    arr[::6, ::6, 3] = 255; arr[40:80, 40:100, 3] = 255
    for style in ("winter", "winter_dots", "leopard", "solid"):
        out = get("pattern_color").fn(arr, style=style, size=20)
        assert (out[..., 3] == arr[..., 3]).all()
        assert out.shape == arr.shape
    out = get("pattern_color").fn(arr, style="solid", color="#F3EBDC")
    assert tuple(out[50, 50, :3]) == (0xF3, 0xEB, 0xDC)
    out = get("pattern_color").fn(arr, style="winter_dots", size=20)
    assert len({tuple(out[y, x, :3]) for y in range(0, 36, 6) for x in range(0, 36, 6)}) > 1
    out = get("pattern_color").fn(arr, style="leopard", size=20)
    assert out[..., :3].reshape(-1, 3).std(axis=0).mean() > 10


def test_hue_swap_moves_olive_keeps_other_colours_and_ratio():
    arr = np.zeros((1, 4, 4), np.uint8)
    arr[0, 0, :3] = (85, 95, 40)    # olive
    arr[0, 1, :3] = (120, 135, 60)  # lighter olive
    arr[0, 2, :3] = (100, 60, 30)   # brown - must stay
    arr[0, 3, :3] = (20, 20, 20)    # black - must stay
    arr[..., 3] = 255
    out = get("hue_swap").fn(arr, color="#7B1E2E")
    for k in (0, 1):
        r, g, b = out[0, k, :3].astype(int)
        assert r > g and r > b  # now red family
    assert out[0, 1, :3].astype(int).sum() > out[0, 0, :3].astype(int).sum()  # still lighter
    assert (out[0, 2:] == arr[0, 2:]).all()
    assert (out[..., 3] == arr[..., 3]).all()


def test_pattern_color_new_styles_and_protect(tmp_path):
    from PIL import Image as _I
    arr = np.zeros((120, 140, 4), np.uint8); arr[..., :3] = 255; arr[10:110, 10:130, 3] = 255
    arr[50:70, 60:80, 3] = 0  # cut-out "letter"
    for style in ("stripes", "swirl", "marble", "patches", "rings", "leopard_real"):
        out = get("pattern_color").fn(arr, style=style, size=20)
        assert (out[..., 3] == arr[..., 3]).all()
    out = get("pattern_color").fn(arr, style="leopard_real", size=20, protect=6)
    import cv2 as _cv
    hole = (arr[..., 3] == 0).astype(np.uint8); hole[:5] = hole[-5:] = 0; hole[:, :5] = hole[:, -5:] = 0
    hole[:10] = hole[110:] = 0; hole[:, :10] = hole[:, 130:] = 0
    near = _cv.dilate(hole, _cv.getStructuringElement(_cv.MORPH_ELLIPSE, (9, 9))).astype(bool) & (arr[..., 3] > 0)
    lum = 0.299 * out[..., 0] + 0.587 * out[..., 1] + 0.114 * out[..., 2]
    assert (lum[near] >= 109).all()
    tex = np.zeros((40, 40, 3), np.uint8); tex[..., 0] = 200
    p = tmp_path / "t.png"; _I.fromarray(tex).save(p)
    out = get("pattern_color").fn(arr, style="image", texture=str(p))
    assert out[20, 20, 0] == 200 and (out[..., 3] == arr[..., 3]).all()


def test_make_fog_surrounds_and_knocks_out_logo():
    arr = np.zeros((60, 80, 4), np.uint8); arr[20:40, 30:50, 3] = 255
    out = get("make_fog").fn(arr, spread=5, fade=20, rough=0, margin=30)
    assert out.shape == (120, 140, 4)
    assert (out[50:70, 60:80, 3] == 0).all()            # logo cut out
    assert out[45, 70, 3] == 255                          # solid fog next to it
    assert out[0, 0, 3] == 0 and (out[..., :3][out[..., 3] > 0] == 255).all()


def test_shrink_middle_band_reaches_ratio_and_keeps_bands():
    arr = np.zeros((60, 80, 4), dtype=np.uint8)
    arr[..., :3] = (10, 20, 60); arr[..., 3] = 255       # navy patch 80x60
    arr[15:45, 4:76] = (220, 20, 40, 255)                # red block in a 30-row middle band
    out = get("shrink_middle_band").fn(arr, ratio_w=2, ratio_h=1, band_y0=15, band_y1=44,
                                       art_x0=4, art_x1=75, fill_y0=5, fill_y1=14)
    assert out.shape[:2] == (40, 80)                     # 20 rows removed, band keeps 10
    assert np.array_equal(out[:15], arr[:15])            # top band untouched
    assert np.array_equal(out[-15:], arr[-15:])          # bottom band untouched
    assert tuple(out[20, 5, :3]) == (10, 20, 60)         # navy added at the side
    assert tuple(out[20, 40, :3]) == (220, 20, 40)       # art kept in the centre


def test_overlay_art_centres_art_on_top(tmp_path):
    from PIL import Image
    base = np.zeros((20, 30, 4), dtype=np.uint8)
    base[..., 2] = 255
    base[..., 3] = 255
    art = np.zeros((4, 6, 4), dtype=np.uint8)
    art[..., 0] = 255
    art[..., 3] = 255
    art[0, 0, 3] = 0
    p = tmp_path / "art.png"
    Image.fromarray(art, "RGBA").save(p)
    out = get("overlay_art").fn(base, art=str(p))
    assert (out[9, 13] == (255, 0, 0, 255)).all()      # centre is the art
    assert (out[8, 12] == (0, 0, 255, 255)).all()      # transparent art pixel shows base
    assert (out[0, 0] == base[0, 0]).all()


def test_border_hue_swap_only_touches_edge():
    arr = np.zeros((40, 40, 4), dtype=np.uint8)
    arr[5:35, 5:35] = (12, 26, 73, 255)
    out = get("border_hue_swap").fn(arr, color="#212A38", width=4, feather=1)
    assert_alpha_preserved(arr, out)
    assert tuple(out[20, 20]) == tuple(arr[20, 20])     # centre untouched
    assert tuple(out[5, 20, :3]) != tuple(arr[5, 20, :3])  # edge recoloured


def test_recolor_shape_paints_only_that_shape_inside_box():
    arr = np.zeros((40, 60, 4), dtype=np.uint8)
    arr[10:30, 5:15] = [120, 120, 120, 255]           # letter (grey fringe)
    arr[10:30, 15:40] = [90, 60, 30, 255]             # picture touching it
    arr[10:30, 45:55] = [120, 120, 120, 200]          # other letter
    out = get("recolor_shape").fn(arr, x=8, y=20, color="#000000", x1=15)
    assert (out[10:30, 5:15, :3] == 0).all()
    assert (out[10:30, 15:40] == arr[10:30, 15:40]).all()
    assert (out[10:30, 45:55] == arr[10:30, 45:55]).all()
    assert_alpha_preserved(arr, out)


def _ring():
    arr = np.zeros((40, 40, 4), dtype=np.uint8)
    arr[10:30, 10:30] = (200, 0, 0, 255)                 # red square
    arr[17:23, 17:23] = 0                                # hole in the middle
    return arr


def test_outline_adds_border_and_keeps_art():
    arr = _ring()
    out = get("outline").fn(arr, width=4, color="#00FF00", smooth=0, ignore_wisps=0, inside="fill")
    pad = 4 + 0 + 1
    assert out.shape[:2] == (40 + 2 * pad, 40 + 2 * pad)
    inner = out[pad:pad + 40, pad:pad + 40]
    solid = arr[..., 3] == 255
    assert np.array_equal(inner[solid], arr[solid])      # art pixels identical
    assert tuple(inner[8, 20]) == (0, 255, 0, 255)       # 2px above the square = border
    assert inner[2, 20, 3] == 0                          # beyond the width = empty
    assert tuple(inner[20, 20]) == (0, 255, 0, 255)      # hole filled with inside=fill


def test_outline_default_borders_outside_only():
    arr = _ring()
    out = get("outline").fn(arr, width=2, color="#00FF00", smooth=0, ignore_wisps=0)
    pad = 3
    assert tuple(out[pad + 8, pad + 20]) == (0, 255, 0, 255)   # outside border
    assert out[pad + 18, pad + 20, 3] == 0                      # hole edge: no border
    assert out[pad + 20, pad + 20, 3] == 0                      # hole stays empty
    solid = arr[..., 3] == 255
    assert np.array_equal(out[pad:pad + 40, pad:pad + 40][solid], arr[solid])


def test_outline_inner_edges_when_asked():
    out = get("outline").fn(_ring(), width=2, color="#00FF00", smooth=0, ignore_wisps=0, inside="outline")
    pad = 3
    assert out[pad + 20, pad + 20, 3] == 0               # centre of the hole stays empty
    assert tuple(out[pad + 18, pad + 20]) == (0, 255, 0, 255)  # hole edge gets a border


def test_outline_rejects_zero_width():
    import pytest
    with pytest.raises(ValueError):
        get("outline").fn(_ring(), width=0)


def test_resolve_texture_looks_in_textures_dir(tmp_path, monkeypatch):
    from dtf_designer import settings
    (tmp_path / "swatch.png").write_bytes(b"x")
    monkeypatch.setattr(settings, "load_settings", lambda path=None: {"textures_dir": str(tmp_path)})
    assert settings.resolve_texture("swatch.png") == str(tmp_path / "swatch.png")
    assert settings.resolve_texture("missing.png") == "missing.png"
