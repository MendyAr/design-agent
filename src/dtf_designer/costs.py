"""What each fal call cost: an estimate before the call, the real charge after.

Every billed fal call made through dtf.py (`fal`, `upscale`) adds one line to
the cost ledger, learning/costs.jsonl (stays on this PC, never in git):

    {"type": "call", "time": ..., "job": "heart", "endpoint": "fal-ai/...",
     "request_id": "...", "files": [...], "estimate_usd": 0.04,
     "estimate_confidence": "exact", "actual_usd": null, "status": "ok"}

`finish` adds a {"type": "design", "name": ..., "job": ...} line, so a
finished design is linked to the request folder (temp/<job>/) its calls
wrote into, and its cost is the sum of that job's calls.

- Estimate: fal's pricing estimate (POST /v1/models/pricing/estimate) with the
  same input as the call, priced at the account's own prices. Any key works.
- Real charge: fal's billing events (GET /v1/models/billing-events) by the
  call's request_id. That needs a key with billing permission (fal key preset
  BILLING or FULL): FAL_BILLING_KEY in .env, else FAL_KEY is tried. Charges can
  appear with a delay, so `costs sync` fills them in later.

Cost tracking never blocks or fails a design: a missing estimate or charge is
left empty and reported in the summary.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parent.parent.parent
LEDGER = ROOT / "learning" / "costs.jsonl"
API = "https://api.fal.ai/v1"
_TIMEOUT = 15


# ---------------------------------------------------------------------------
# ledger file
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_ledger(path: Optional[Path] = None) -> List[Dict]:
    p = Path(path) if path else LEDGER
    if not p.is_file():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a half-written line never stops the summary
    return rows


def append(entry: Dict, path: Optional[Path] = None) -> None:
    p = Path(path) if path else LEDGER
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _write_all(rows: List[Dict], path: Optional[Path] = None) -> None:
    p = Path(path) if path else LEDGER
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                   encoding="utf-8")
    os.replace(tmp, p)


def job_of(path) -> str:
    """'temp/<job>/x.png' -> '<job>'; anything outside temp/ -> ''."""
    from .settings import TEMP_DIR

    if not path:
        return ""
    try:
        rel = Path(path).resolve().relative_to(TEMP_DIR.resolve())
    except ValueError:
        return ""
    parts = rel.parts
    if len(parts) < 2 or parts[0] == "received":  # a file right in temp/ has no job
        return ""
    return parts[0]


# ---------------------------------------------------------------------------
# fal pricing / billing APIs
# ---------------------------------------------------------------------------

def _key(billing: bool = False) -> str:
    from . import fal_api

    fal_api.load_env()
    if billing and os.environ.get("FAL_BILLING_KEY", "").strip():
        return os.environ["FAL_BILLING_KEY"].strip()
    if os.environ.get("FAL_KEY", "").strip():
        return os.environ["FAL_KEY"].strip()
    kid, secret = os.environ.get("FAL_KEY_ID"), os.environ.get("FAL_KEY_SECRET")
    return f"{kid}:{secret}" if kid and secret else ""


def _headers(billing: bool = False) -> Dict[str, str]:
    return {"Authorization": f"Key {_key(billing)}"}


def _usd(value) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def estimate(endpoint: str, arguments: Dict) -> Dict:
    """Price of one call with this input, before sending it (nothing billed).

    Returns {"estimate_usd": float|None, "estimate_confidence": str,
    "estimate_error": str (only on failure)}."""
    import httpx

    try:
        r = httpx.post(f"{API}/models/pricing/estimate", params={"expand": "account_pricing"},
                       headers=_headers(), timeout=_TIMEOUT,
                       json={"items": [{"endpoint_id": endpoint, "input": arguments}]})
        r.raise_for_status()
        data = r.json()
    except Exception as exc:  # never block the call itself
        return {"estimate_usd": None, "estimate_confidence": "unavailable",
                "estimate_error": _short(exc)}
    item = (data.get("items") or [{}])[0]
    usd = _usd(item.get("cost_total"))
    if usd is None:  # discount unknown: list price is still a useful estimate
        usd = _usd(item.get("cost_subtotal"))
    out = {"estimate_usd": usd,
           "estimate_confidence": (item.get("per_request") or {}).get("confidence")
           or data.get("confidence") or "unknown"}
    if item.get("error"):
        err = item["error"]
        out["estimate_error"] = str(err.get("message", err) if isinstance(err, dict) else err)[:200]
    return out


def billing_events(request_ids: List[str], start: str) -> Dict[str, float]:
    """Real charges by request id: {request_id: usd}. Raises RuntimeError with a
    plain reason when the key has no billing permission."""
    import httpx

    found: Dict[str, float] = {}
    for i in range(0, len(request_ids), 50):
        chunk = request_ids[i:i + 50]
        params = {"request_id": ",".join(chunk), "start": start, "limit": 1000}
        cursor = None
        while True:
            if cursor:
                params["cursor"] = cursor
            r = httpx.get(f"{API}/models/billing-events", params=params,
                          headers=_headers(billing=True), timeout=_TIMEOUT)
            if r.status_code in (401, 403):
                raise RuntimeError(
                    "the fal key cannot read billing: make a key with the BILLING preset at "
                    "https://fal.ai/dashboard/keys and put it in .env as FAL_BILLING_KEY=...")
            r.raise_for_status()
            data = r.json()
            for ev in data.get("billing_events", []):
                rid = ev.get("request_id")
                usd = _usd(ev.get("cost_total"))
                if usd is None and ev.get("cost_estimate_nano_usd") is not None:
                    usd = ev["cost_estimate_nano_usd"] / 1e9
                if rid and usd is not None:
                    found[rid] = round(found.get(rid, 0.0) + usd, 9)
            cursor = data.get("next_cursor")
            if not data.get("has_more") or not cursor:
                break
    return found


def _short(exc: Exception) -> str:
    text = str(exc) or type(exc).__name__
    return text.splitlines()[0][:200]


# ---------------------------------------------------------------------------
# recording and syncing
# ---------------------------------------------------------------------------

def record_call(endpoint: str, job: str, request_id: Optional[str], est: Dict,
                status: str = "ok", files: Iterable[str] = (), error: str = "",
                path: Optional[Path] = None) -> Dict:
    entry = {"type": "call", "time": _now(), "job": job or "", "endpoint": endpoint,
             "request_id": request_id, "files": [str(f) for f in files],
             "estimate_usd": est.get("estimate_usd"),
             "estimate_confidence": est.get("estimate_confidence"),
             "actual_usd": None, "status": status}
    if est.get("estimate_error"):
        entry["estimate_error"] = est["estimate_error"]
    if error:
        entry["error"] = error[:300]
    append(entry, path)
    return entry


def add_files(request_id: str, files: Iterable[str], path: Optional[Path] = None) -> None:
    """Attach the downloaded result files to the call's ledger line."""
    rows = read_ledger(path)
    for r in rows:
        if r.get("type") == "call" and r.get("request_id") == request_id:
            r["files"] = sorted(set(r.get("files", [])) | {str(f) for f in files})
    _write_all(rows, path)


def record_design(name: str, output: str, source: str, path: Optional[Path] = None) -> Dict:
    entry = {"type": "design", "time": _now(), "name": name, "file": str(output),
             "job": job_of(source), "source": str(source)}
    append(entry, path)
    return entry


def sync(path: Optional[Path] = None, min_age_s: float = 60) -> Dict:
    """Fill in real charges for calls that don't have one yet.

    Returns {"filled": n, "pending": n, "error": str}."""
    rows = read_ledger(path)
    todo = [r for r in rows if r.get("type") == "call" and r.get("request_id")
            and r.get("actual_usd") is None
            and time.time() - _ts(r.get("time")) >= min_age_s]
    if not todo:
        return {"filled": 0, "pending": 0, "error": ""}
    start = min(r["time"] for r in todo)[:10]  # day of the oldest open call
    try:
        found = billing_events([r["request_id"] for r in todo], start)
    except Exception as exc:
        return {"filled": 0, "pending": len(todo), "error": _short(exc)}
    filled = 0
    checked = _now()
    for r in todo:
        if r["request_id"] in found:
            r["actual_usd"] = found[r["request_id"]]
            r["actual_checked"] = checked
            filled += 1
    if filled:
        _write_all(rows, path)
    return {"filled": filled, "pending": len(todo) - filled, "error": ""}


def _ts(iso: Optional[str]) -> float:
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------------------
# summaries
# ---------------------------------------------------------------------------

GROUPS = ("design", "job", "day", "month", "model")


def summary(by: str = "design", since: str = "", until: str = "",
            path: Optional[Path] = None) -> Dict:
    """Totals per group. Each row: key, calls, estimate, actual, cost
    (actual where known, else estimate), missing_actual, missing_estimate."""
    if by not in GROUPS:
        raise ValueError(f"costs: --by must be one of {', '.join(GROUPS)}")
    rows = read_ledger(path)
    calls = [r for r in rows if r.get("type") == "call"
             and (not since or r.get("time", "")[:10] >= since)
             and (not until or r.get("time", "")[:10] <= until)]
    designs = [r for r in rows if r.get("type") == "design"]

    def keys(c: Dict) -> List[str]:
        if by == "job":
            return [c.get("job") or "(no job)"]
        if by == "day":
            return [c.get("time", "")[:10]]
        if by == "month":
            return [c.get("time", "")[:7]]
        if by == "model":
            return [c.get("endpoint", "?")]
        names = [d["name"] for d in designs if d.get("job") and d["job"] == c.get("job")]
        return names or ["(not finished: " + (c.get("job") or "no job") + ")"]

    groups: Dict[str, Dict] = {}
    for c in calls:
        for k in keys(c):
            g = groups.setdefault(k, {"key": k, "calls": 0, "estimate": 0.0, "actual": 0.0,
                                      "cost": 0.0, "missing_actual": 0, "missing_estimate": 0})
            g["calls"] += 1
            est, act = c.get("estimate_usd"), c.get("actual_usd")
            if est is None:
                g["missing_estimate"] += 1
            else:
                g["estimate"] += est
            if act is None:
                g["missing_actual"] += 1
            else:
                g["actual"] += act
            g["cost"] += act if act is not None else (est or 0.0)
    total = {"calls": len(calls),
             "estimate": sum(c.get("estimate_usd") or 0 for c in calls),
             "actual": sum(c.get("actual_usd") or 0 for c in calls),
             "cost": sum(c["actual_usd"] if c.get("actual_usd") is not None
                         else (c.get("estimate_usd") or 0) for c in calls),
             "missing_actual": sum(1 for c in calls if c.get("actual_usd") is None),
             "missing_estimate": sum(1 for c in calls if c.get("estimate_usd") is None)}
    shared = sum(1 for d in designs if d.get("job")
                 and sum(1 for e in designs if e.get("job") == d["job"]) > 1)
    order = sorted(groups.values(), key=lambda g: g["key"])
    return {"by": by, "rows": order, "total": total, "shared_designs": shared}


def format_summary(s: Dict) -> List[str]:
    lines = [f"{s['by']:<34} {'calls':>5} {'estimate $':>11} {'actual $':>10} {'cost $':>9}"]
    for g in s["rows"]:
        act = f"{g['actual']:.4f}" if g["missing_actual"] < g["calls"] else "-"
        flag = f"  ({g['missing_actual']} not charged yet)" if g["missing_actual"] else ""
        lines.append(f"{g['key'][:34]:<34} {g['calls']:>5} {g['estimate']:>11.4f} {act:>10} "
                     f"{g['cost']:>9.4f}{flag}")
    t = s["total"]
    lines.append(f"{'TOTAL':<34} {t['calls']:>5} {t['estimate']:>11.4f} {t['actual']:>10.4f} "
                 f"{t['cost']:>9.4f}")
    lines.append("cost = real charge where known, else the estimate.")
    if t["missing_actual"]:
        lines.append(f"{t['missing_actual']} call(s) have no real charge yet: run `dtf.py costs sync`.")
    if t["missing_estimate"]:
        lines.append(f"{t['missing_estimate']} call(s) had no estimate.")
    if s["by"] == "design" and s["shared_designs"]:
        lines.append("Designs finished from the same request folder share (each shows) "
                     "that request's full cost.")
    return lines
