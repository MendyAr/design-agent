"""Sending files through the online storage (cloud.py, share.py). Run: python -m pytest -q"""
import hashlib
import json
import os
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit
from xml.sax.saxutils import escape

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dtf_designer import cli, cloud, settings, share  # noqa: E402


class Store(BaseHTTPRequestHandler):
    """Just enough of S3: put (with conditions), get, delete, list two at a time."""

    def log_message(self, *a):
        pass

    def _key(self):
        return unquote(urlsplit(self.path).path).removeprefix("/box/")

    def _out(self, code, body=b"", **headers):
        self.send_response(code)
        for k, v in {**headers, "Content-Length": str(len(body))}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        old = self.server.objects.get(self._key())
        if (self.headers["If-None-Match"] and old) or (
                self.headers["If-Match"] and (not old or old[1] != self.headers["If-Match"])):
            return self._out(412, b"<Error><Code>PreconditionFailed</Code></Error>")
        meta = {k: v for k, v in self.headers.items() if k.lower().startswith("x-amz-meta-")}
        etag = f'"{hashlib.md5(data).hexdigest()}"'
        self.server.objects[self._key()] = (data, etag, meta)
        self._out(200, ETag=etag)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.query:
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            keys = sorted(k for k in self.server.objects if k.startswith(q["prefix"]))
            at = int(q.get("continuation-token", 0))
            more = f"<NextContinuationToken>{at + 2}</NextContinuationToken>" if len(keys) > at + 2 else ""
            rows = "".join(f"<Contents><Key>{escape(k)}</Key><Size>{len(self.server.objects[k][0])}</Size></Contents>"
                           for k in keys[at:at + 2])
            return self._out(200, f'<R xmlns="http://s3.amazonaws.com/doc/2006-03-01/">{rows}{more}</R>'.encode())
        o = self.server.objects.get(self._key())
        if not o:
            return self._out(404, b"<Error><Code>NoSuchKey</Code></Error>")
        self._out(200, o[0], ETag=o[1], **o[2])

    def do_DELETE(self):
        self.server.objects.pop(self._key(), None)
        self._out(204)


@pytest.fixture
def box(tmp_path, monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Store)
    srv.objects = {}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ready = tmp_path / "ready"
    ready.mkdir()
    conf = tmp_path / "settings.json"
    conf.write_text(json.dumps({"ready_dir": str(ready)}), encoding="utf-8")
    monkeypatch.setattr(settings, "SETTINGS_FILE", conf)
    monkeypatch.setattr(share, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(share, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(share, "load_env", lambda: None)
    monkeypatch.setattr(cloud, "load_env", lambda: None)
    for n, v in zip(cloud.NAMES, (f"http://127.0.0.1:{srv.server_port}", "box", "id", "secret")):
        monkeypatch.setenv(n, v)
    for n in ("SHARE_NOTIFY_URL", "SHARE_NOTIFY_TOKEN"):
        monkeypatch.delenv(n, raising=False)
    yield srv.objects, ready, tmp_path
    srv.shutdown()


@pytest.fixture
def calls(monkeypatch):
    """Claude's side: every notice that was sent."""
    got, real = [], share.urllib.request.urlopen

    def fake(req, *a, **k):
        if "api.anthropic.com" not in req.full_url:
            return real(req, *a, **k)
        got.append(json.loads(req.data)["text"])
        if len(got) in fake.fail:
            raise OSError("no internet")
        return open(os.devnull, "rb")
    fake.fail = set()
    monkeypatch.setattr(share.urllib.request, "urlopen", fake)
    monkeypatch.setenv("SHARE_NOTIFY_URL", "https://api.anthropic.com/v1/x/fire")
    monkeypatch.setenv("SHARE_NOTIFY_TOKEN", "t")
    return got, fake


def make(folder, name, data=b"picture"):
    p = folder / name
    p.write_bytes(data)
    return str(p)


def test_signature_matches_botocore():
    # Expected value made once with botocore's S3SigV4Auth for the same request.
    h = cloud._sign("GET", "acc.r2.cloudflarestorage.com", "/box/files/%D7%90%20b.png", "",
                    {}, "AKID", "SECRET", datetime(2026, 12, 30, 1, 2, 3, tzinfo=timezone.utc))
    assert h["authorization"].endswith("Signature=c695b179c16c588ef579ae7672ba9c5bcd3b012a3510c16fbd3198a2f394e1d2")


def test_file_arrives_whole_and_the_storage_is_emptied(box):
    objects, ready, tmp = box
    data = os.urandom(3_000_000)
    assert cli.main(["share", "send", make(tmp, "לב אדום & 5.png", data), "--note", "לחולצה"]) == 0
    assert len(objects) == 1
    assert cli.main(["share", "receive"]) == 0
    assert (ready / "לב אדום & 5.png").read_bytes() == data
    assert objects == {}
    log = json.loads((tmp / "inbox" / "log.jsonl").read_text(encoding="utf-8"))
    assert log["note"] == "לחולצה"
    assert [p.name for p in ready.iterdir()] == ["לב אדום & 5.png"]  # no leftovers


def test_never_overwrites_and_reads_every_page(box):
    objects, ready, tmp = box
    make(ready, "a.png", b"mine")
    share.send_files([make(tmp, "a.png", b"new")] + [make(tmp, f"{i}.png") for i in range(4)])
    share.receive()
    assert (ready / "a.png").read_bytes() == b"mine"
    assert (ready / "a_2.png").read_bytes() == b"new"
    assert len(list(ready.iterdir())) == 6


def test_damaged_download_is_not_saved(box):
    objects, ready, tmp = box
    share.send_files([make(tmp, "a.png")])
    k, (data, etag, meta) = next(iter(objects.items()))
    objects[k] = (b"damaged", etag, meta)
    assert "not complete" in share.receive()[0]
    assert not list(ready.iterdir()) and k in objects


def test_programs_and_bad_names_are_refused_on_both_sides(box):
    objects, ready, tmp = box
    with pytest.raises(ValueError):
        share.send_files([make(tmp, "ok.png"), make(tmp, "x.exe")])
    assert objects == {}
    for name in ("x.bat", "..", "a\\b.png", "con.png", "x.png "):
        objects[f"files/1/{name}"] = (b"x", "e", {})
    share.receive()
    assert not list(ready.iterdir())


def test_other_prefixes_are_left_alone(box):
    objects, ready, tmp = box
    objects["learning/all.zip"] = (b"x", "e", {})
    share.receive()
    share.check()
    assert list(objects) == ["learning/all.zip"]


def test_saved_but_not_deleted_online_is_not_saved_twice(box, monkeypatch):
    objects, ready, tmp = box
    share.send_files([make(tmp, "a.png")])
    real = cloud.delete
    monkeypatch.setattr(cloud, "delete", lambda k: (_ for _ in ()).throw(cloud.CloudError("off")))
    share.receive()
    monkeypatch.setattr(cloud, "delete", real)
    share.receive()
    assert len(list(ready.iterdir())) == 1 and objects == {}


def test_claude_is_told_once_after_the_whole_batch(box, calls):
    objects, ready, tmp = box
    got, _ = calls
    share.send_files([make(tmp, "a.png"), make(tmp, "b.png")], note="for the shirt")
    share.receive()
    assert got == []
    share.receive(), share.receive()
    assert len(got) == 1 and "a.png" in got[0] and "b.png  (note: for the shirt)" in got[0]


def test_quiet_and_failed_notice(box, calls, monkeypatch):
    objects, ready, tmp = box
    got, fake = calls
    share.send_files([make(tmp, "q.png")], quiet=True)
    share.receive(), share.receive()
    assert got == []
    fake.fail = {1}
    share.send_files([make(tmp, "a.png")])
    share.receive(), share.receive(), share.receive()
    assert len(got) == 1  # not again at once
    now = share.time.time()
    monkeypatch.setattr(share.time, "time", lambda: now + share.RETRY_AFTER + 1)
    share.receive(), share.receive()
    assert len(got) == 2


def test_conditional_put(box):
    assert cloud.get_bytes("learning/x") is None
    e1 = cloud.put_bytes("learning/x", b"1", None)
    with pytest.raises(cloud.Changed):
        cloud.put_bytes("learning/x", b"2", None)
    e2 = cloud.put_bytes("learning/x", b"2", e1)
    with pytest.raises(cloud.Changed):
        cloud.put_bytes("learning/x", b"3", e1)
    assert cloud.get_bytes("learning/x") == (b"2", e2)


def test_setup_keeps_other_keys_and_saves_only_what_works(box, monkeypatch):
    objects, ready, tmp = box
    (tmp / ".env").write_text("FAL_KEY=keep\nCLOUD_BUCKET=old\n", encoding="utf-8")
    monkeypatch.setattr("builtins.input", lambda *_: "")
    monkeypatch.setattr(share.getpass, "getpass", lambda *_: "")
    share.setup()
    env = (tmp / ".env").read_text(encoding="utf-8")
    assert "FAL_KEY=keep" in env and "CLOUD_BUCKET=box" in env and "old" not in env
    monkeypatch.setenv("CLOUD_ENDPOINT", "http://127.0.0.1:9")
    before = env
    with pytest.raises(cloud.CloudError):
        share.setup()
    assert (tmp / ".env").read_text(encoding="utf-8") == before
