"""Find and download pictures from the web (no account or key needed).

search_images() asks an image search engine for pictures that match a query:
the `ddgs` package when it is installed (DuckDuckGo/Bing, maintained), else a
small built-in DuckDuckGo client, else Bing's public image page.
download_image() fetches one picture (a direct image link, or a web page whose
main picture is taken from its og:image tag) and saves it as PNG.
web_search() does both and writes a numbered contact sheet to choose from.
"""
from __future__ import annotations

import html
import io
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image

Image.MAX_IMAGE_PIXELS = None

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
MAX_BYTES = 40 * 1024 * 1024
TIMEOUT = 20


def _get(url: str, referer: Optional[str] = None, accept: str = "*/*") -> tuple:
    headers = {"User-Agent": UA, "Accept": accept, "Accept-Language": "en-US,en;q=0.8"}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = resp.read(MAX_BYTES + 1)
        dbg = os.environ.get("DTF_WEB_DEBUG")
        if dbg and "html" in resp.headers.get("Content-Type", "") or (dbg and "json" in resp.headers.get("Content-Type", "")):
            Path(dbg).mkdir(parents=True, exist_ok=True)
            n = len(list(Path(dbg).iterdir())) + 1
            (Path(dbg) / f"{n:02d}_{resp.status}_{urllib.parse.urlparse(url).netloc}.txt").write_bytes(
                url.encode() + b"\n" + str(resp.headers).encode() + b"\n\n" + data)
        if len(data) > MAX_BYTES:
            raise ValueError(f"file is larger than {MAX_BYTES // 2**20} MB: {url}")
        return data, resp.headers.get("Content-Type", ""), resp.geturl()


def _norm(r: Dict) -> Dict:
    return {
        "image": r.get("image") or r.get("murl") or "",
        "thumbnail": r.get("thumbnail") or r.get("turl") or "",
        "title": r.get("title") or r.get("t") or "",
        "page": r.get("url") or r.get("purl") or "",
        "width": int(r.get("width") or 0),
        "height": int(r.get("height") or 0),
    }


def _search_ddgs(query: str, n: int, transparent: bool) -> List[Dict]:
    from ddgs import DDGS  # optional dependency

    kw = {"max_results": n, "safesearch": "moderate"}
    if transparent:
        kw["type_image"] = "transparent"
    return [_norm(r) for r in DDGS().images(query, **kw)]


def _search_ddg_builtin(query: str, n: int, transparent: bool) -> List[Dict]:
    page, _, _ = _get("https://duckduckgo.com/?" + urllib.parse.urlencode({"q": query, "iax": "images", "ia": "images"}),
                      accept="text/html")
    m = re.search(rb'vqd=["\']?([\d-]+)', page)
    if not m:
        raise RuntimeError("duckduckgo: no search token")
    params = {"o": "json", "q": query, "l": "us-en", "vqd": m.group(1).decode(), "p": "1", "ct": "AT"}
    if transparent:
        params["f"] = ",,,type:transparent,,"
    data, _, _ = _get("https://duckduckgo.com/i.js?" + urllib.parse.urlencode(params),
                      referer="https://duckduckgo.com/", accept="application/json")
    return [_norm(r) for r in json.loads(data).get("results", [])[:n]]


def _search_bing_builtin(query: str, n: int, transparent: bool) -> List[Dict]:
    q = {"q": query, "form": "HDRSC2", "first": "1"}
    if transparent:
        q["qft"] = "+filterui:photo-transparent"
    page, _, _ = _get("https://www.bing.com/images/search?" + urllib.parse.urlencode(q), accept="text/html")
    out = []
    for raw in re.findall(rb'\bm="(\{.*?\})"', page):
        try:
            d = json.loads(html.unescape(raw.decode("utf-8", "replace")))
        except ValueError:
            continue
        if d.get("murl"):
            out.append(_norm(d))
        if len(out) >= n:
            break
    return out


ENGINES = {"ddgs": _search_ddgs, "duckduckgo": _search_ddg_builtin, "bing": _search_bing_builtin}
last_engine = ""
last_errors: List[str] = []


def search_images(query: str, n: int = 20, transparent: bool = False,
                  engine: Optional[str] = None) -> List[Dict]:
    """Up to `n` results: dicts with image, thumbnail, title, page, width, height.
    `engine` = ddgs | duckduckgo | bing to use only that one (default: first that works)."""
    global last_engine, last_errors
    errors = []
    names = [engine] if engine else list(ENGINES)
    for name in names:
        fn = ENGINES[name]
        try:
            res = [r for r in fn(query, n, transparent) if r["image"].startswith("http")]
            if res:
                last_engine, last_errors = name, errors
                return res
            errors.append(f"{name}: no results")
        except ImportError:
            errors.append(f"{name}: not installed")
            continue
        except Exception as exc:  # network / format change: try the next engine
            errors.append(f"{name}: {exc}")
    raise RuntimeError("web search found nothing (" + "; ".join(errors) + ")")


def _page_image(page: bytes, base: str) -> Optional[str]:
    text = page.decode("utf-8", "replace")
    for prop in ("og:image", "twitter:image", "og:image:url"):
        m = (re.search(r'<meta[^>]+(?:property|name)=["\']' + re.escape(prop) + r'["\'][^>]*content=["\']([^"\']+)', text, re.I)
             or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']' + re.escape(prop) + r'["\']', text, re.I))
        if m:
            return urllib.parse.urljoin(base, html.unescape(m.group(1)))
    return None


def download_image(url: str, out: Path, min_side: int = 0) -> Path:
    """Download `url` (an image, or a page with an og:image) and save it as PNG at `out`."""
    data, ctype, final = _get(url, accept="image/avif,image/webp,image/png,image/*,text/html;q=0.8,*/*;q=0.5")
    if "html" in ctype.lower() or data[:15].lstrip().lower().startswith((b"<!doctype", b"<html")):
        img_url = _page_image(data, final)
        if not img_url:
            raise ValueError(f"no picture found on the page: {url}")
        data, ctype, final = _get(img_url, referer=url, accept="image/*")
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as exc:
        raise ValueError(f"not a picture ({ctype or 'unknown type'}): {url}") from exc
    if getattr(im, "n_frames", 1) > 1:
        im.seek(0)
    if min(im.size) < min_side:
        raise ValueError(f"too small ({im.size[0]}x{im.size[1]}): {url}")
    out = Path(out).with_suffix(".png")
    out.parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGBA").save(out)
    return out


def slug(text: str) -> str:
    s = re.sub(r"[^\w]+", "-", text.strip().lower(), flags=re.UNICODE).strip("-")
    return s[:40] or "search"


def web_search(query: str, outdir, n: int = 8, transparent: bool = False,
               min_side: int = 400, engine: Optional[str] = None) -> Dict:
    """Search, download up to `n` usable pictures to `outdir`, write candidates.json
    and sheet.png (numbered like the files 01.png, 02.png ...)."""
    from .sheet import contact_sheet

    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    results = search_images(query, n=max(n * 3, 30), transparent=transparent, engine=engine)
    # bigger pictures first when the engine reports sizes
    results.sort(key=lambda r: -min(r["width"], r["height"]) if r["width"] else 0)
    saved, skipped = [], []
    for r in results:
        if len(saved) >= n:
            break
        if r["width"] and min(r["width"], r["height"]) < min_side:
            skipped.append({"image": r["image"], "why": "too small"})
            continue
        target = outdir / f"{len(saved) + 1:02d}.png"
        try:
            p = download_image(r["image"], target, min_side=min_side)
        except Exception as exc:
            skipped.append({"image": r["image"], "why": str(exc)[:120]})
            continue
        with Image.open(p) as im:
            w, h = im.size
            has_alpha = im.mode == "RGBA" and im.getextrema()[3][0] < 250
        saved.append({"n": len(saved) + 1, "file": str(p), "width": w, "height": h,
                      "transparent": has_alpha, "title": r["title"],
                      "source": r["image"], "page": r["page"]})
    if not saved:
        raise RuntimeError(f"web search: could not download any picture for {query!r}")
    sheet = contact_sheet([s["file"] for s in saved], outdir / "sheet.png")
    info = {"query": query, "engine": last_engine, "engine_errors": last_errors, "found": len(results),
            "sheet": str(sheet), "candidates": saved, "skipped": skipped}
    (outdir / "candidates.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return info
