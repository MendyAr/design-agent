"""A small private online storage (Cloudflare R2, or any S3-compatible bucket).

Settings, in .env next to dtf.py or as environment variables (never printed):

    CLOUD_ENDPOINT=https://<account id>.r2.cloudflarestorage.com
    CLOUD_BUCKET=<bucket name>
    CLOUD_KEY_ID=...
    CLOUD_KEY_SECRET=...

Used by share.py (files/) and by the learning sync (learning/). Standard library only.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple
from urllib.parse import quote, urlsplit

from .fal_api import load_env

NAMES = ("CLOUD_ENDPOINT", "CLOUD_BUCKET", "CLOUD_KEY_ID", "CLOUD_KEY_SECRET")
TIMEOUT = 120  # seconds without any data, not for the whole file


class CloudError(RuntimeError):
    pass


class Changed(CloudError):
    """Someone else wrote the object since it was read."""


class Item(NamedTuple):
    key: str
    size: int


def configured() -> bool:
    load_env()
    return all(os.environ.get(n, "").strip() for n in NAMES)


def _settings() -> Tuple[str, str, str, str]:
    if not configured():
        raise CloudError("the online storage is not set up here (run: dtf.py share setup)")
    endpoint, bucket, kid, secret = (os.environ[n].strip() for n in NAMES)
    parts = urlsplit(endpoint)
    # Plain http only for a test server on this computer.
    if not parts.netloc or not (parts.scheme == "https" or parts.hostname in ("127.0.0.1", "localhost")):
        raise CloudError("CLOUD_ENDPOINT must be an https:// address")
    return f"{parts.scheme}://{parts.netloc}", bucket, kid, secret


def _sign(method: str, host: str, path: str, query: str, headers: Dict[str, str],
          kid: str, secret: str, now: datetime) -> Dict[str, str]:
    """AWS Signature Version 4, region "auto" (what R2 uses)."""
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    h = {k.lower(): v for k, v in headers.items()}
    h.update({"host": host, "x-amz-date": stamp, "x-amz-content-sha256": "UNSIGNED-PAYLOAD"})
    names = sorted(h)
    request = "\n".join([method, path, query, *[f"{n}:{h[n].strip()}" for n in names], "",
                         ";".join(names), "UNSIGNED-PAYLOAD"])
    scope = f"{day}/auto/s3/aws4_request"
    text = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(request.encode()).hexdigest()])
    key = ("AWS4" + secret).encode()
    for part in (day, "auto", "s3", "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    sig = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
    h["authorization"] = (f"AWS4-HMAC-SHA256 Credential={kid}/{scope}, "
                          f"SignedHeaders={';'.join(names)}, Signature={sig}")
    return h


def _open(method: str, key: str = "", query: Optional[Dict[str, str]] = None,
          headers: Optional[Dict[str, str]] = None, body=None):
    base, bucket, kid, secret = _settings()
    path = "/" + quote(bucket, safe="-_.~") + ("/" + quote(key, safe="/-_.~") if key else "")
    q = "&".join(f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted((query or {}).items()))
    signed = _sign(method, urlsplit(base).netloc, path, q, headers or {}, kid, secret,
                   datetime.now(timezone.utc))
    req = urllib.request.Request(base + path + ("?" + q if q else ""), data=body, headers=signed, method=method)
    try:
        return urllib.request.urlopen(req, timeout=TIMEOUT)
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 412, 409):
            raise
        try:
            code = ET.fromstring(exc.read()).findtext("Code") or ""
        except ET.ParseError:
            code = ""
        raise CloudError(f"the online storage refused ({exc.code} {code})".replace(" )", ")")) from None
    except OSError as exc:  # no internet, timeout
        raise CloudError(f"the online storage can't be reached: {getattr(exc, 'reason', exc)}") from None


def get_bytes(key: str) -> Optional[Tuple[bytes, str]]:
    """(data, etag), or None when there is no such object."""
    try:
        with _open("GET", key) as r:
            return r.read(), r.headers.get("ETag", "")
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and _missing(exc):
            return None
        raise CloudError(f"the online storage refused ({exc.code})") from None


def _missing(exc: urllib.error.HTTPError) -> bool:
    """A missing object, not a missing bucket (a wrong name must not look like "no file yet")."""
    return b"NoSuchBucket" not in exc.read()


def put_bytes(key: str, data: bytes, etag: Optional[str]) -> str:
    """Write only if the object still has this etag (None = only if it doesn't exist).
    Returns the new etag; raises Changed when somebody else wrote it meanwhile."""
    cond = {"If-Match": etag} if etag is not None else {"If-None-Match": "*"}
    try:
        with _open("PUT", key, headers={**cond, "Content-Type": "application/octet-stream"}, body=data) as r:
            return r.headers.get("ETag", "")
    except urllib.error.HTTPError as exc:
        if exc.code in (409, 412) or (exc.code == 404 and etag is not None and _missing(exc)):
            raise Changed(f"{key} was changed by somebody else") from None
        raise CloudError(f"the online storage refused ({exc.code})") from None


def put_file(key: str, file: Path, meta: Dict[str, str]) -> None:
    """Upload a file as it is read from disk (up to 5 GB). `meta` values must be ASCII."""
    size = Path(file).stat().st_size
    headers = {f"x-amz-meta-{k}": v for k, v in meta.items()}
    headers.update({"Content-Length": str(size), "Content-Type": "application/octet-stream"})
    try:
        with open(file, "rb") as f, _open("PUT", key, headers=headers, body=f):
            pass
    except urllib.error.HTTPError as exc:
        raise CloudError(f"the online storage refused ({exc.code})") from None


def get_file(key: str, out: Path) -> Dict[str, str]:
    """Download to `out`; returns the meta values. A cut-off download raises."""
    try:
        with _open("GET", key) as r, open(out, "wb") as f:
            digest, size = hashlib.sha256(), 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                digest.update(chunk)
                size += len(chunk)
            meta = {k.lower()[11:]: v for k, v in r.headers.items() if k.lower().startswith("x-amz-meta-")}
            want = r.headers.get("Content-Length")
    except urllib.error.HTTPError as exc:
        raise CloudError(f"the online storage refused ({exc.code})") from None
    except OSError as exc:
        raise CloudError(f"the download stopped: {exc}") from None
    if (want and int(want) != size) or meta.get("sha256", digest.hexdigest()) != digest.hexdigest():
        raise CloudError("the download is not complete")
    return meta


def list_items(prefix: str) -> List[Item]:
    out, token = [], ""
    while True:
        q = {"list-type": "2", "prefix": prefix, **({"continuation-token": token} if token else {})}
        try:
            with _open("GET", query=q) as r:
                root = ET.fromstring(r.read())
        except urllib.error.HTTPError as exc:
            raise CloudError(f"the online storage refused ({exc.code}); is the bucket name right?") from None
        ns = root.tag[:root.tag.find("}") + 1] if root.tag.startswith("{") else ""
        out += [Item(c.findtext(f"{ns}Key") or "", int(c.findtext(f"{ns}Size") or 0))
                for c in root.iter(f"{ns}Contents")]
        token = root.findtext(f"{ns}NextContinuationToken") or ""
        if not token:
            return out


def delete(key: str) -> None:
    try:
        _open("DELETE", key).close()
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise CloudError(f"the online storage refused ({exc.code})") from None
