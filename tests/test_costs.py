"""Cost ledger tests: no network, nothing billed (fal APIs are faked)."""
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import pytest  # noqa: E402

from dtf_designer import costs, fal_api  # noqa: E402


class _Resp:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    p = tmp_path / "costs.jsonl"
    monkeypatch.setattr(costs, "LEDGER", p)
    monkeypatch.setenv("FAL_KEY", "test-key")
    monkeypatch.delenv("FAL_BILLING_KEY", raising=False)
    return p


def test_job_of(monkeypatch, tmp_path):
    from dtf_designer import settings
    monkeypatch.setattr(settings, "TEMP_DIR", tmp_path / "temp")
    assert costs.job_of(tmp_path / "temp" / "heart" / "a.png") == "heart"
    assert costs.job_of(tmp_path / "temp" / "heart" / "web" / "a.png") == "heart"
    assert costs.job_of(tmp_path / "temp" / "a.png") == ""
    assert costs.job_of(tmp_path / "temp" / "received" / "a.png") == ""
    assert costs.job_of(tmp_path / "Downloads" / "a.png") == ""


def test_estimate_reads_account_price(ledger, monkeypatch):
    import httpx
    seen = {}

    def post(url, params=None, headers=None, json=None, timeout=None):
        seen.update(url=url, params=params, auth=headers["Authorization"], body=json)
        return _Resp({"items": [{"cost_total": "0.040000000", "cost_subtotal": "0.05",
                                 "per_request": {"confidence": "exact"}, "error": None}]})

    monkeypatch.setattr(httpx, "post", post)
    est = costs.estimate("fal-ai/x", {"prompt": "heart"})
    assert est == {"estimate_usd": 0.04, "estimate_confidence": "exact"}
    assert seen["url"].endswith("/v1/models/pricing/estimate")
    assert seen["params"] == {"expand": "account_pricing"}
    assert seen["auth"] == "Key test-key"
    assert seen["body"] == {"items": [{"endpoint_id": "fal-ai/x", "input": {"prompt": "heart"}}]}


def test_estimate_tolerates_null_fields(ledger, monkeypatch):
    """fal may send per_request: null (seen with flux-pro/kontext) or a plain-text error."""
    import httpx

    def post(*a, **k):
        return _Resp({"items": [{"cost_total": None, "cost_subtotal": "0.04",
                                 "per_request": None, "error": "no price for this input"}]})

    monkeypatch.setattr(httpx, "post", post)
    est = costs.estimate("fal-ai/flux-pro/kontext", {"prompt": "x"})
    assert est["estimate_usd"] == 0.04
    assert est["estimate_confidence"] == "unknown"
    assert est["estimate_error"] == "no price for this input"


def test_estimate_failure_never_raises(ledger, monkeypatch):
    import httpx

    def post(*a, **k):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(httpx, "post", post)
    est = costs.estimate("fal-ai/x", {})
    assert est["estimate_usd"] is None and est["estimate_confidence"] == "unavailable"


def _fake_billing(monkeypatch, charges, status=200, seen=None):
    import httpx

    def get(url, params=None, headers=None, timeout=None):
        if seen is not None:
            seen.update(url=url, params=dict(params), auth=headers["Authorization"])
        ids = params["request_id"].split(",")
        evs = [{"request_id": r, "cost_total": charges[r]} for r in ids if r in charges]
        return _Resp({"billing_events": evs, "has_more": False, "next_cursor": None}, status)

    monkeypatch.setattr(httpx, "get", get)


def test_sync_fills_real_charges(ledger, monkeypatch):
    monkeypatch.setenv("FAL_BILLING_KEY", "billing-key")
    costs.record_call("fal-ai/a", "heart", "r1", {"estimate_usd": 0.04, "estimate_confidence": "exact"})
    costs.record_call("fal-ai/b", "heart", "r2", {"estimate_usd": 0.01, "estimate_confidence": "exact"})
    seen = {}
    _fake_billing(monkeypatch, {"r1": 0.045}, seen=seen)
    r = costs.sync(min_age_s=0)
    assert r == {"filled": 1, "pending": 1, "error": ""}
    assert seen["url"].endswith("/v1/models/billing-events")
    assert seen["auth"] == "Key billing-key"
    assert set(seen["params"]["request_id"].split(",")) == {"r1", "r2"}
    rows = costs.read_ledger()
    assert rows[0]["actual_usd"] == 0.045 and rows[1]["actual_usd"] is None


def test_sync_without_billing_permission_explains(ledger, monkeypatch):
    costs.record_call("fal-ai/a", "", "r1", {"estimate_usd": 0.04})
    _fake_billing(monkeypatch, {}, status=403)
    r = costs.sync(min_age_s=0)
    assert r["filled"] == 0 and r["pending"] == 1 and "FAL_BILLING_KEY" in r["error"]


def test_summary_per_design_and_month(ledger, monkeypatch, tmp_path):
    from dtf_designer import settings
    monkeypatch.setattr(settings, "TEMP_DIR", tmp_path / "temp")
    costs.record_call("fal-ai/gen", "heart", "r1", {"estimate_usd": 0.04})
    costs.record_call("fal-ai/up", "heart", "r2", {"estimate_usd": 0.02})
    costs.record_call("fal-ai/gen", "star", "r3", {"estimate_usd": None})
    rows = costs.read_ledger()
    rows[0]["actual_usd"] = 0.05
    costs._write_all(rows)
    costs.record_design("לב אדום", "Downloads/לב אדום.png", str(tmp_path / "temp" / "heart" / "up.png"))

    s = costs.summary("design")
    by = {g["key"]: g for g in s["rows"]}
    heart = by["לב אדום"]
    assert heart["calls"] == 2 and heart["actual"] == 0.05
    assert heart["cost"] == pytest.approx(0.07)  # real 0.05 + estimate 0.02
    assert heart["missing_actual"] == 1
    assert "(not finished: star)" in by and by["(not finished: star)"]["missing_estimate"] == 1
    assert s["total"]["calls"] == 3 and s["total"]["cost"] == pytest.approx(0.07)

    month = costs.summary("month")["rows"]
    assert len(month) == 1 and month[0]["calls"] == 3
    with pytest.raises(ValueError):
        costs.summary("week")


def test_run_model_records_call_with_request_id(ledger, monkeypatch):
    fake = types.SimpleNamespace(FalClientError=type("FalClientError", (Exception,), {}))

    def subscribe(endpoint, arguments, client_timeout, tags, on_enqueue):
        assert tags == {"app": "design-agent"}
        on_enqueue("req-123")
        return {"images": [{"url": "https://fal.media/a.png"}]}

    fake.subscribe = subscribe
    fake.upload_file = lambda p: "https://fal.media/up.png"
    monkeypatch.setattr(fal_api, "_require_client", lambda: fake)
    monkeypatch.setattr(costs, "estimate",
                        lambda e, a: {"estimate_usd": 0.03, "estimate_confidence": "exact"})
    track = {}
    fal_api.run_model("fal-ai/x", {"prompt": "p"}, job="heart", track=track)
    rows = costs.read_ledger()
    assert len(rows) == 1
    assert rows[0]["request_id"] == "req-123" and rows[0]["job"] == "heart"
    assert rows[0]["estimate_usd"] == 0.03 and rows[0]["status"] == "ok"
    assert track["request_id"] == "req-123"
    costs.add_files("req-123", ["temp/heart/x_1.png"])
    assert costs.read_ledger()[0]["files"] == ["temp/heart/x_1.png"]


def test_failed_call_after_submit_is_kept(ledger, monkeypatch):
    err = type("FalClientError", (Exception,), {})
    fake = types.SimpleNamespace(FalClientError=err)

    def subscribe(endpoint, arguments, client_timeout, tags, on_enqueue):
        on_enqueue("req-9")
        raise err("model error")

    fake.subscribe = subscribe
    monkeypatch.setattr(fal_api, "_require_client", lambda: fake)
    monkeypatch.setattr(costs, "estimate", lambda e, a: {"estimate_usd": 0.03})
    with pytest.raises(RuntimeError):
        fal_api.run_model("fal-ai/x", {})
    row = costs.read_ledger()[0]
    assert row["status"] == "failed" and row["request_id"] == "req-9"


def test_bad_ledger_line_is_skipped(ledger):
    ledger.write_text('{"type": "call", "estimate_usd": 0.1}\nnot json\n', encoding="utf-8")
    assert len(costs.read_ledger()) == 1


def test_cli_costs_summary(ledger, capsys):
    from dtf_designer.cli import main
    costs.record_call("fal-ai/x", "heart", None, {"estimate_usd": 0.02})
    assert main(["costs", "--by", "job"]) == 0
    out = capsys.readouterr().out
    assert "heart" in out and "0.0200" in out and "TOTAL" in out
