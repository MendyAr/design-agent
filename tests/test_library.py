"""Tests for the reference library, contact sheet and web helpers (offline)."""
import json
import os
import sys

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dtf_designer import library as lib  # noqa: E402
from dtf_designer import web  # noqa: E402
from dtf_designer.sheet import contact_sheet  # noqa: E402


def _png(path, color=(200, 50, 50, 255), size=(40, 30)):
    arr = np.zeros((size[1], size[0], 4), np.uint8)
    arr[5:-5, 5:-5] = color
    Image.fromarray(arr).save(path)
    return path


def test_add_find_update_use_remove(tmp_path):
    base = tmp_path / "lib"
    jeans = lib.add(_png(tmp_path / "a.png"), "fabric", "ג'ינס כחול", tags="jeans, denim", base=base)
    lib.add(_png(tmp_path / "b.png"), "fabric", "פשתן", tags="linen", base=base)
    simba = lib.add(_png(tmp_path / "c.png"), "character", "סימבה יושב", tags="simba, lion king", base=base)
    assert (base / "fabric" / "ג'ינס כחול.png").is_file()
    # Hebrew prefix ("הג'ינס") and English tag both find it; kind filter works
    assert [e["id"] for e in lib.find("הג'ינס", base=base)] == [jeans["id"]]
    assert [e["id"] for e in lib.find("denim", base=base)] == [jeans["id"]]
    assert lib.find("simba", kind="fabric", base=base) == []
    assert lib.find("lion simba", base=base)[0]["id"] == simba["id"]
    # update + use
    e = lib.update(simba["id"], add_tags="Disney", notes="the user liked this style", liked=True, base=base)
    assert "Disney" in e["tags"] and e["liked"] is True
    e = lib.update(simba["id"], used=True, base=base)
    assert e["used"] == 1 and e["last_used"]
    e = lib.update(simba["id"], liked=None, base=base)
    assert e["liked"] is None
    # never overwrites: same name gets " 2"
    again = lib.add(_png(tmp_path / "d.png"), "fabric", "פשתן", base=base)
    assert again["file"].endswith("פשתן 2.png")
    gone = lib.remove(again["id"], base=base)
    assert not (base / gone["file"]).exists()
    assert len(lib.load(base)) == 3


def test_import_marks_generic_names(tmp_path):
    src = tmp_path / "refs"
    src.mkdir()
    _png(src / "download (12).png")
    _png(src / "מנומר.png")
    (src / "notes.txt").write_text("x")
    base = tmp_path / "lib"
    added = lib.import_folder(src, "fabric", tags="pattern", base=base)
    assert len(added) == 2
    by_name = {e["name"]: e for e in added}
    assert "to-describe" in by_name["download (12)"]["tags"]
    assert by_name["מנומר"]["tags"] == ["pattern"]
    # importing again adds nothing
    assert lib.import_folder(src, "fabric", base=base) == []


def test_bad_kind(tmp_path):
    with pytest.raises(ValueError):
        lib.add(_png(tmp_path / "a.png"), "shoes", "x", base=tmp_path)


def test_contact_sheet(tmp_path):
    paths = [_png(tmp_path / f"{i}.png") for i in range(5)]
    out = contact_sheet(paths, tmp_path / "sheet.png", cell=100)
    with Image.open(out) as im:
        assert im.size[0] > 4 * 100 and im.size[1] > 2 * 100


def test_page_image_and_bing_parse(monkeypatch):
    page = b'<html><head><meta property="og:image" content="/img/simba.png"></head></html>'
    assert web._page_image(page, "https://example.com/a/b") == "https://example.com/img/simba.png"
    m = {"murl": "https://x.com/simba.png", "turl": "https://x.com/t.jpg", "t": "Simba", "purl": "https://x.com/p"}
    fake = ('<a m="' + json.dumps(m).replace('"', "&quot;") + '">').encode()
    monkeypatch.setattr(web, "_get", lambda *a, **k: (fake, "text/html", "https://www.bing.com"))
    res = web._search_bing_builtin("simba", 5, False)
    assert res[0]["image"] == "https://x.com/simba.png" and res[0]["title"] == "Simba"


def test_download_image_from_page(tmp_path, monkeypatch):
    import io
    buf = io.BytesIO()
    Image.new("RGB", (500, 400), (10, 20, 30)).save(buf, format="JPEG")
    pages = {
        "https://site.com/page": (b'<!DOCTYPE html><meta content="https://site.com/i.jpg" property="og:image">', "text/html"),
        "https://site.com/i.jpg": (buf.getvalue(), "image/jpeg"),
    }
    monkeypatch.setattr(web, "_get", lambda url, **k: (*pages[url], url))
    out = web.download_image("https://site.com/page", tmp_path / "x.jpg")
    assert out.suffix == ".png"
    with Image.open(out) as im:
        assert im.size == (500, 400) and im.mode == "RGBA"
    with pytest.raises(ValueError):
        web.download_image("https://site.com/page", tmp_path / "y", min_side=1000)
