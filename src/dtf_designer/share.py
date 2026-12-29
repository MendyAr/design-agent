"""Send a file from one computer to another over the internet, through the private
online storage (cloud.py).

    share send FILE ... [--note TEXT] [--quiet]   on the helper's side
    share receive                                 on the user's PC, by a Windows task
    share check | setup

The receiving PC looks once a minute (agent/receive-files.ps1), without Claude: it saves
new files in the finished-designs folder and deletes them online, so the storage stays
empty. When everything has landed it can start a scheduled task of the user's Claude
(SHARE_NOTIFY_URL, SHARE_NOTIFY_TOKEN in .env), once for the whole batch.
inbox/log.jsonl lists what arrived; inbox/status.txt says how the last look went.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import List
from urllib.parse import quote, unquote

from . import cloud, send, settings
from .fal_api import ENV_FILE, load_env

PREFIX = "files/"  # the only place this module lists or deletes
INBOX = settings.ROOT / "inbox"
RETRY_AFTER = 600  # seconds between tries when Claude could not be told
GIVE_UP_AFTER = 24 * 3600
# Pictures, print and cut files, documents. Never programs or scripts.
ALLOWED = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".svg", ".pdf", ".psd", ".ai",
           ".eps", ".zip", ".dxf", ".plt", ".rld", ".stl", ".3mf", ".txt", ".md", ".docx", ".xlsx", ".pptx",
           ".csv", ".mp4", ".mov"}
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.I)


def safe_name(name: str) -> str:
    """The plain file name, or ValueError: it becomes a real file on another PC."""
    name = unicodedata.normalize("NFC", name)
    if (not name.strip(" .") or name != name.strip() or len(name) > 180 or _RESERVED.match(name)
            or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name)):
        raise ValueError(f"share: this file name can't be used on Windows: {name!r}")
    if Path(name).suffix.lower() not in ALLOWED:
        raise ValueError(f"share: files of this kind are not sent: {name!r}")
    return name


def send_files(files: List[str], note: str = "", quiet: bool = False) -> List[str]:
    paths = [Path(f) for f in files]
    for p in paths:  # all or nothing: check every file before the first upload
        if not p.is_file():
            raise FileNotFoundError(f"share: file not found: {p}")
        safe_name(p.name)
    if len(quote(note)) > 1500:
        raise ValueError("share: the note is too long")
    out = []
    for p in paths:
        digest = hashlib.sha256()
        with open(p, "rb") as f:
            while chunk := f.read(1 << 20):
                digest.update(chunk)
        key = f"{PREFIX}{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}/{safe_name(p.name)}"
        cloud.put_file(key, p, {"sha256": digest.hexdigest(), "note": quote(note), "quiet": "1" if quiet else "0"})
        out.append(f"OK  share send  ->  {p.name}  ({p.stat().st_size / 1e6:.1f} MB)")
    return out


@contextmanager
def _only_one():
    """Yields False when another receive is still busy (a big file)."""
    INBOX.mkdir(parents=True, exist_ok=True)
    with open(INBOX / ".lock", "a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True  # closing the file (or a crash) frees the lock


def _landed() -> set:
    log = INBOX / "log.jsonl"
    if not log.is_file():
        return set()
    return {json.loads(ln)["key"] for ln in log.read_text(encoding="utf-8").splitlines() if ln.strip()}


def _pending() -> dict:
    p = INBOX / "to-tell.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {"files": []}


def _save_pending(d: dict) -> None:
    p = INBOX / "to-tell.json"
    if not d["files"]:
        p.unlink(missing_ok=True)
        return
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _receive_one(item: cloud.Item, folder: Path) -> str:
    name = safe_name(item.key.rsplit("/", 1)[-1])
    work = INBOX / "part"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    if shutil.disk_usage(folder).free < item.size * 2 + 500_000_000:
        raise OSError(f"not enough free space on this PC for {name}")
    meta = cloud.get_file(item.key, work / name)
    target = send._deliver(work / name, folder)  # never overwrites, never leaves half a file
    entry = {"when": f"{datetime.now():%Y-%m-%d %H:%M}", "file": target.name, "folder": str(folder),
             "note": unquote(meta.get("note", "")), "key": item.key}
    if meta.get("quiet") != "1":
        d = _pending()
        d["files"].append({"file": entry["file"], "note": entry["note"]})
        d.setdefault("since", time.time())
        _save_pending(d)
    with open(INBOX / "log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    cloud.delete(item.key)
    return target.name


def _tell() -> str:
    """Start the user's Claude task for everything that landed. "" = nothing to do now."""
    d = _pending()
    if not d["files"]:
        return ""
    url, token = (os.environ.get(n, "").strip() for n in ("SHARE_NOTIFY_URL", "SHARE_NOTIFY_TOKEN"))
    if not url or not token or time.time() - d.get("since", 0) > GIVE_UP_AFTER:
        _save_pending({"files": []})
        return ""
    if time.time() < d.get("next_try", 0):
        return ""
    if not url.startswith("https://api.anthropic.com/"):
        raise ValueError("SHARE_NOTIFY_URL must start with https://api.anthropic.com/")
    lines = [f"{len(d['files'])} new file(s) landed in the finished-designs folder:"]
    lines += [f"- {f['file']}" + (f"  (note: {f['note']})" if f["note"] else "") for f in d["files"][:60]]
    req = urllib.request.Request(url, data=json.dumps({"text": "\n".join(lines)}).encode(), method="POST", headers={
        "Authorization": f"Bearer {token}", "anthropic-version": "2023-06-01",
        "anthropic-beta": "experimental-cc-routine-2026-04-01", "Content-Type": "application/json"})
    # Noted before the call: a call whose answer is lost must not start Claude every minute.
    d["next_try"] = time.time() + RETRY_AFTER
    _save_pending(d)
    try:
        urllib.request.urlopen(req, timeout=60).close()
    except urllib.error.HTTPError as exc:
        return f"WARNING  share  ->  Claude was not told ({exc.code}); trying again later"
    except OSError as exc:
        return f"WARNING  share  ->  Claude was not told ({getattr(exc, 'reason', exc)}); trying again later"
    _save_pending({"files": []})
    return f"OK  share  ->  Claude was told about {len(d['files'])} file(s)"


def receive() -> List[str]:
    with _only_one() as mine:
        if not mine:
            return ["OK  share receive  ->  another receive is still working"]
        load_env()
        lines, folder, new = [], settings.ready_dir(), 0
        try:
            landed = _landed()
            for item in cloud.list_items(PREFIX):
                try:
                    if item.key in landed:  # saved before, but the online copy was not deleted
                        cloud.delete(item.key)
                        continue
                    lines.append(f"OK  share receive  ->  {_receive_one(item, folder)}")
                    new += 1
                except (OSError, ValueError, cloud.CloudError) as exc:
                    lines.append(f"WARNING  share receive  ->  {exc}")
            # Told on the first look that finds nothing new, so 50 files make one message.
            if not new and (told := _tell()):
                lines.append(told)
        except (OSError, ValueError, cloud.CloudError) as exc:
            lines.append(f"WARNING  share receive  ->  {exc}")
        (INBOX / "status.txt").write_text(
            "\n".join([f"Last look: {datetime.now():%Y-%m-%d %H:%M}", *lines]) + "\n", encoding="utf-8")
        return lines or ["OK  share receive  ->  nothing new"]


def check() -> List[str]:
    """Write, read and delete a tiny object, so a wrong key shows at once."""
    key = f"check/{uuid.uuid4().hex}.txt"
    cloud.put_bytes(key, b"test", None)
    try:
        got = cloud.get_bytes(key)
        if not got or got[0] != b"test":
            raise cloud.CloudError("the test file came back different")
    finally:
        cloud.delete(key)
    out = [f"OK  share check  ->  the storage works; {len(cloud.list_items(PREFIX))} file(s) waiting there"]
    told = all(os.environ.get(n, "").strip() for n in ("SHARE_NOTIFY_URL", "SHARE_NOTIFY_TOKEN"))
    out.append(f"NOTE  share check  ->  telling Claude about new files is {'set up' if told else 'not set up'}")
    status = INBOX / "status.txt"
    if status.is_file():
        out.append("NOTE  share check  ->  " + status.read_text(encoding="utf-8").strip().replace("\n", " | "))
    return out


def save_env(values: dict) -> None:
    """Set these lines in .env and keep every other line."""
    old = ENV_FILE.read_text(encoding="utf-8-sig").splitlines() if ENV_FILE.is_file() else []
    keep = [ln for ln in old if ln.split("=", 1)[0].strip() not in values]
    tmp = ENV_FILE.with_name(".env.tmp")
    tmp.write_text("\n".join(keep + [f"{k}={v}" for k, v in values.items()]) + "\n", encoding="utf-8")
    tmp.replace(ENV_FILE)


def setup() -> List[str]:
    """Asks for the keys on this PC (for the helper). Enter keeps what is already there."""
    load_env()

    def ask(name: str, text: str, secret: bool = False) -> str:
        have = os.environ.get(name, "").strip()
        v = (getpass.getpass if secret else input)(f"{text}{' [Enter = keep]' if have else ''}: ").strip()
        return v or have

    values = {"CLOUD_ENDPOINT": ask("CLOUD_ENDPOINT", "S3 API address (https://....r2.cloudflarestorage.com)"),
              "CLOUD_BUCKET": ask("CLOUD_BUCKET", "Bucket name"),
              "CLOUD_KEY_ID": ask("CLOUD_KEY_ID", "Access Key ID"),
              "CLOUD_KEY_SECRET": ask("CLOUD_KEY_SECRET", "Secret Access Key (not shown while pasting)", True)}
    here = input("Save files that are sent on THIS computer? y = the user's PC, n = the helper's [n]: ")
    receiver = here.strip().lower().startswith("y")
    if receiver:
        values["SHARE_NOTIFY_URL"] = ask("SHARE_NOTIFY_URL", "Claude task Fire URL (Enter = skip)")
        if values["SHARE_NOTIFY_URL"]:
            values["SHARE_NOTIFY_TOKEN"] = ask("SHARE_NOTIFY_TOKEN", "Claude task token (not shown)", True)
    values = {k: v for k, v in values.items() if v}
    os.environ.update(values)
    out = check()  # raises before anything is saved
    save_env(values)
    if receiver and os.name == "nt":
        script = settings.ROOT / "agent" / "receive-files.ps1"
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)])
        if r.returncode:
            raise RuntimeError("the keys are saved, but the Windows task was not made (see above)")
    return out + ["OK  share setup  ->  saved in .env"]


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dtf.py share", description="Send files to the user's PC over the internet.")
    sub = p.add_subparsers(dest="what", required=True)
    s = sub.add_parser("send", help="upload files; the user's PC saves them within a minute or two")
    s.add_argument("files", nargs="+")
    s.add_argument("--note", default="", help="a few words for the user's Claude")
    s.add_argument("--quiet", action="store_true", help="don't tell the user's Claude")
    sub.add_parser("receive", help="save what is waiting (a Windows task runs this every minute)")
    sub.add_parser("check", help="test the storage and show how the last look went")
    sub.add_parser("setup", help="ask for the keys on this computer")
    return p


def main(argv: List[str]) -> int:
    a = parser().parse_args(argv)
    lines = (send_files(a.files, a.note, a.quiet) if a.what == "send" else
             {"receive": receive, "check": check, "setup": setup}[a.what]())
    print("\n".join(lines))
    return 0
