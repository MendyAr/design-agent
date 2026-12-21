"""fal.ai connection: key loading, model calls, result download.

The key lives only in the `.env` file next to dtf.py (one line `FAL_KEY=...`),
or in a FAL_KEY environment variable. It is never printed or logged.

Read a model's input schema on its fal.ai page before calling it, and pass
only the fields that model lists.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Iterable, List, Optional
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent.parent
ENV_FILE = ROOT / ".env"

# Result files are only downloaded from fal's own hosts.
_FAL_HOSTS = ("fal.media", "fal.ai", "fal.run")


def load_env(path: Path | None = None) -> None:
    """Load KEY=value lines from .env into os.environ; existing values win."""
    p = Path(path) if path else ENV_FILE
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:  # an empty KEY= line sets nothing
            os.environ[key] = value


def key_state() -> str:
    """'present' or 'absent'. Never returns or prints the key itself."""
    load_env()
    if os.environ.get("FAL_KEY", "").strip():
        return "present"
    if os.environ.get("FAL_KEY_ID") and os.environ.get("FAL_KEY_SECRET"):
        return "present"
    return "absent"


def status_lines() -> List[str]:
    """Local check only: no network call, nothing billable."""
    lines = []
    try:
        import fal_client  # noqa: F401
        lines.append(f"fal-client  installed ({getattr(fal_client, '__version__', '?')})")
    except ImportError:
        lines.append("fal-client  MISSING  (pip install -r requirements.txt)")
    lines.append(f".env file   {'found' if ENV_FILE.is_file() else 'not found'}  ({ENV_FILE})")
    lines.append(f"FAL_KEY     {key_state()}")
    billing = "present" if os.environ.get("FAL_BILLING_KEY", "").strip() else \
        "absent (costs show estimates; real charges need a BILLING-preset key)"
    lines.append(f"FAL_BILLING_KEY  {billing}")
    return lines


def _require_client():
    if key_state() != "present":
        raise RuntimeError(f"no fal key: put FAL_KEY=... in {ENV_FILE}")
    try:
        import fal_client
    except ImportError as exc:
        raise RuntimeError("fal-client is not installed: pip install -r requirements.txt") from exc
    return fal_client


def _is_fal_url(url: str) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in _FAL_HOSTS)


def _find_files(obj) -> Iterable[dict]:
    """Yield every {'url': ...} file object in a fal result."""
    if isinstance(obj, dict):
        if isinstance(obj.get("url"), str):
            yield obj
        for v in obj.values():
            yield from _find_files(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _find_files(v)


def split_list_name(name: str):
    """'image_urls.2' -> ('image_urls', 2); 'image_url' -> ('image_url', None)."""
    base, dot, num = name.rpartition(".")
    if dot and base and num.isdigit():
        return base, int(num)
    return name, None


def run_model(endpoint: str, arguments: Dict, files: Optional[Dict[str, str]] = None,
              timeout: float = 600, job: str = "", track: Optional[Dict] = None) -> Dict:
    """Upload local files, call `endpoint` through fal's queue, return the result.

    files: {argument_name: local_path}; each is uploaded and its URL put in
    arguments[argument_name]. A name like "image_urls.1", "image_urls.2"
    collects those uploads, in number order, into the list argument
    "image_urls" (models that take several reference pictures). One submit
    per call: if the outcome is unclear, do not just call again (every submit
    is billed).

    Cost: the price is estimated first (free) and the call is written to the
    cost ledger with its request id (costs.py), under `job` (the temp/<job>
    request folder). `track`, if given, receives the ledger line.
    """
    from . import costs
    from .storage import as_png, resolve_input

    fal_client = _require_client()
    args = dict(arguments)
    for name, path in (files or {}).items():
        if not resolve_input(path).is_file():
            raise FileNotFoundError(path)
    lists: Dict[str, list] = {}
    for name, path in (files or {}).items():
        with as_png(path) as send:
            url = fal_client.upload_file(str(send))
        base, idx = split_list_name(name)
        if idx is None:
            args[name] = url
        else:
            lists.setdefault(base, []).append((idx, url))
    for base, items in lists.items():
        args[base] = [u for _, u in sorted(items)]
    est = costs.estimate(endpoint, args)
    request_ids: List[str] = []
    try:
        result = fal_client.subscribe(endpoint, arguments=args, client_timeout=timeout,
                                      tags={"app": "design-agent"},
                                      on_enqueue=request_ids.append)
    except Exception as exc:
        rid = request_ids[0] if request_ids else None
        if rid:  # it reached fal: keep it, a failed call may still be charged
            _safe_record(costs, endpoint, job, rid, est, "failed", error=str(exc))
        if isinstance(exc, fal_client.FalClientError):
            text = str(exc)
            if "xhausted balance" in text or "balance" in text.lower():
                raise RuntimeError("fal account is out of credit: add credit at "
                                   "https://fal.ai/dashboard/billing") from exc
            raise RuntimeError(f"fal call to {endpoint} failed: {text}") from exc
        raise
    entry = _safe_record(costs, endpoint, job, request_ids[0] if request_ids else None, est, "ok")
    if track is not None and entry:
        track.update(entry)
    return result


def _safe_record(costs, endpoint, job, rid, est, status, error=""):
    """Write the ledger line; a ledger problem never fails the design."""
    try:
        return costs.record_call(endpoint, job, rid, est, status=status, error=error)
    except Exception as exc:
        print(f"WARNING  cost ledger not written: {exc}")
        return None


def download_results(result: Dict, outdir: str, stem: str = "fal") -> List[str]:
    """Save every file in the result to outdir; returns the written paths."""
    import httpx

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for i, f in enumerate(_find_files(result), 1):
        url = f["url"]
        if url.startswith("data:") or not _is_fal_url(url):
            continue
        suffix = Path(urlparse(url).path).suffix or ".png"
        target = out / f"{stem}_{i}{suffix}"
        n = 1
        while target.exists():
            n += 1
            target = out / f"{stem}_{i}_{n}{suffix}"
        r = httpx.get(url, timeout=120, follow_redirects=True)
        r.raise_for_status()
        target.write_bytes(r.content)
        written.append(str(target))
    return written


def parse_value(raw: str):
    """CLI value: JSON if it parses (numbers, true/false, lists), else a string."""
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return raw
