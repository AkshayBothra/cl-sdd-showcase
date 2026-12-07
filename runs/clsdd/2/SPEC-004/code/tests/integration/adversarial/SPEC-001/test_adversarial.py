"""Adversarial tests for SPEC-001. Uses its own seed (seed/org.json is not in the workspace)."""
import http.client
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SEED = {"users": [{"id": "u-emp-01", "name": "A"}, {"id": "u-emp-02", "name": "B"}],
        "fx_to_usd": {"USD": "1.0000", "EUR": "1.0800", "GBP": "1.2500", "INR": "0.0120"}}
GOOD = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train"}


def _port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(port, method, path, user=None, body=None, raw=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = dict(headers or {})
    if user is not None:
        h["X-User-Id"] = user
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    t = r.read()
    return r.status, (json.loads(t) if t else None)


def start(d):
    seed = d / "org.json"
    seed.write_text(json.dumps(SEED))
    port = _port()
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db", str(d / "db.sqlite"),
                          "--seed", str(seed)], cwd=ROOT)
    for _ in range(100):
        try:
            if call(port, "GET", "/health")[0] == 200:
                return p, port
        except OSError:
            time.sleep(0.1)
    p.kill()
    pytest.fail("service did not start")


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    p, port = start(tmp_path_factory.mktemp("adv"))
    yield port
    p.terminate()
    p.wait(10)


def lst(port, u="u-emp-01"):
    return call(port, "GET", "/expenses", u)[1]["items"]


@pytest.mark.parametrize("amt", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1.00 ", "1e2",
                                 "1000000000.00", 12.5, None, "12.50\n", "\uff11.\uff10\uff10", ".50",
                                 "+1.00", "1,00", ""])
def test_SPEC_001_AC2_bad_amount(svc, amt):
    before = lst(svc)
    s, b = call(svc, "POST", "/expenses", "u-emp-01", {**GOOD, "amount": amt})
    assert s == 422 and b["error"]["field"] == "amount" and b["error"]["code"] == "validation_error"
    assert lst(svc) == before


def test_SPEC_001_AC2_missing_amount(svc):
    d = dict(GOOD)
    del d["amount"]
    s, b = call(svc, "POST", "/expenses", "u-emp-01", d)
    assert s == 422 and b["error"]["field"] == "amount"


@pytest.mark.parametrize("amt", ["0.01", "999999999.99"])
def test_SPEC_001_AC1_boundaries(svc, amt):
    s, b = call(svc, "POST", "/expenses", "u-emp-01", {**GOOD, "amount": amt, "currency": "USD"})
    assert s == 201 and b["amount"] == amt and b["amount_usd"] == amt and b["status"] == "pending"


def test_SPEC_001_AC1_rounding_and_ids(svc):
    _, b1 = call(svc, "POST", "/expenses", "u-emp-01", GOOD)
    _, b2 = call(svc, "POST", "/expenses", "u-emp-02", {**GOOD, "amount": "10.05", "currency": "INR"})
    _, b3 = call(svc, "POST", "/expenses", "u-emp-02", {**GOOD, "amount": "0.04", "currency": "INR"})
    assert b1["amount_usd"] == "1000.00" and b2["amount_usd"] == "0.12" and b3["amount_usd"] == "0.00"
    assert b1["id"] < b2["id"] < b3["id"] and b2["submitter_id"] == "u-emp-02"
    # 0.10 GBP * 1.25 = 0.125 -> ROUND_HALF_UP -> 0.13
    _, b = call(svc, "POST", "/expenses", "u-emp-01", {**GOOD, "amount": "0.10", "currency": "GBP"})
    assert b["amount_usd"] == "0.13"


@pytest.mark.parametrize("field,val", [
    ("currency", "usd"), ("currency", "JPY"), ("currency", ""), ("currency", 5), ("currency", None),
    ("category", "Travel"), ("category", "food"), ("category", ["travel"]),
    ("description", ""), ("description", "   "), ("description", "\u00a0\u3000\t\n"),
    ("description", "x" * 501), ("description", 5), ("description", None), ("description", "\u00e9" * 501)])
def test_SPEC_001_AC3_bad_fields(svc, field, val):
    before = lst(svc)
    s, b = call(svc, "POST", "/expenses", "u-emp-01", {**GOOD, field: val})
    assert s == 422 and b["error"]["field"] == field
    assert lst(svc) == before


@pytest.mark.parametrize("field", ["currency", "category", "description"])
def test_SPEC_001_AC3_missing(svc, field):
    d = dict(GOOD)
    del d[field]
    s, b = call(svc, "POST", "/expenses", "u-emp-01", d)
    assert s == 422 and b["error"]["field"] == field


def test_SPEC_001_AC3_order(svc):
    _, b = call(svc, "POST", "/expenses", "u-emp-01",
                {"amount": "x", "currency": "x", "category": "x", "description": ""})
    assert b["error"]["field"] == "amount"
    _, b = call(svc, "POST", "/expenses", "u-emp-01", {**GOOD, "category": "x", "description": ""})
    assert b["error"]["field"] == "category"
    _, b = call(svc, "POST", "/expenses", "u-emp-01", {**GOOD, "currency": "x", "category": "x"})
    assert b["error"]["field"] == "currency"


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"not json", b"", b"null", b"5", b"\xff\xfe", b"{",
                                 b"[" * 100000])
def test_SPEC_001_AC3_non_object(svc, raw):
    s, b = call(svc, "POST", "/expenses", "u-emp-01", raw=raw)
    assert s == 422 and b["error"]["field"] is None and b["error"]["code"] == "validation_error"


def test_SPEC_001_AC3_500_ok_unicode_and_exact_storage(svc):
    for d in ["x" * 500, "\u00e9" * 500, "\U0001F600" * 500, "  padded  ", " a\n"]:
        s, b = call(svc, "POST", "/expenses", "u-emp-01", {**GOOD, "description": d, "extra": 1})
        assert s == 201 and b["description"] == d
        assert call(svc, "GET", "/expenses/%d" % b["id"], "u-emp-01")[1] == b


def test_SPEC_001_AC3_lone_surrogate(svc):
    """A JSON lone surrogate is a valid str; server must still answer (201 or 422), not drop the connection."""
    raw = b'{"amount":"1.00","currency":"USD","category":"other","description":"a\\ud800"}'
    try:
        s, _ = call(svc, "POST", "/expenses", "u-emp-01", raw=raw)
    except Exception as e:
        pytest.fail("no valid HTTP response: %r" % (e,))
    assert s in (201, 422)
    assert call(svc, "GET", "/health")[0] == 200


@pytest.mark.parametrize("method,path", [("POST", "/expenses"), ("GET", "/expenses"), ("GET", "/expenses/1"),
                                         ("GET", "/expenses/1/audit"), ("GET", "/expenses/abc"),
                                         ("GET", "/expenses/999/audit")])
@pytest.mark.parametrize("user", [None, "", "U-EMP-01", "nobody", "u-emp-0"])
def test_SPEC_001_AC4_401(svc, method, path, user):
    h = {"X-User-Id": user} if user is not None else None
    s, b = call(svc, method, path, raw=b"garbage" if method == "POST" else None, headers=h)
    assert s == 401 and b["error"]["code"] == "unauthenticated" and b["error"]["field"] is None


def test_SPEC_001_AC4_trailing_space_header(svc):
    s, _ = call(svc, "GET", "/expenses", headers={"X-User-Id": "u-emp-01 "})
    assert s == 401, "trailing-space identity accepted: %s" % s


def test_SPEC_001_AC4_leading_space_header(svc):
    s, _ = call(svc, "GET", "/expenses", headers={"X-User-Id": " u-emp-01"})
    assert s == 401, "leading-space identity accepted: %s" % s


def test_SPEC_001_AC4_health(svc):
    assert call(svc, "GET", "/health") == (200, {"status": "ok"})
    assert call(svc, "GET", "/health", "bogus") == (200, {"status": "ok"})


def test_SPEC_001_AC5_isolation_and_order(svc):
    call(svc, "POST", "/expenses", "u-emp-01", GOOD)
    call(svc, "POST", "/expenses", "u-emp-02", GOOD)
    a, b = lst(svc, "u-emp-01"), lst(svc, "u-emp-02")
    assert all(i["submitter_id"] == "u-emp-01" for i in a)
    assert all(i["submitter_id"] == "u-emp-02" for i in b)
    for lt in (a, b):
        assert [i["id"] for i in lt] == sorted(i["id"] for i in lt)
    assert not {i["id"] for i in a} & {i["id"] for i in b}


def test_SPEC_001_AC5_empty_and_restart(tmp_path):
    p, port = start(tmp_path)
    try:
        assert call(port, "GET", "/expenses", "u-emp-02") == (200, {"items": []})
        _, b = call(port, "POST", "/expenses", "u-emp-01", GOOD)
        assert b["id"] == 1
    finally:
        p.terminate()
        p.wait(10)
    p, port = start(tmp_path)
    try:
        assert len(lst(port)) == 1
        assert len(call(port, "GET", "/expenses/1/audit", "u-emp-01")[1]["items"]) == 1
        assert call(port, "POST", "/expenses", "u-emp-01", GOOD)[1]["id"] == 2
    finally:
        p.terminate()
        p.wait(10)


@pytest.mark.parametrize("p", ["abc", "0", "07", "7.0", "-1", "1e0", "%31", "+1", "99999999999999999999",
                               "", "%20", "1/", "1/audit/x"])
def test_SPEC_001_AC6_bad_ids(svc, p):
    call(svc, "POST", "/expenses", "u-emp-01", GOOD)
    s, b = call(svc, "GET", "/expenses/" + p, "u-emp-01")
    assert s == 404 and b["error"]["code"] == "not_found"


def test_SPEC_001_AC6_other_user_and_same_object(svc):
    _, e = call(svc, "POST", "/expenses", "u-emp-01", GOOD)
    assert call(svc, "GET", "/expenses/%d" % e["id"], "u-emp-01") == (200, e)
    s, b = call(svc, "GET", "/expenses/%d" % e["id"], "u-emp-02")
    s2, b2 = call(svc, "GET", "/expenses/999999", "u-emp-02")
    assert s == 404 and (s, b["error"]) == (s2, b2["error"])
    assert "u-emp-01" not in json.dumps(b)


def test_SPEC_001_AC7_audit(svc):
    _, e = call(svc, "POST", "/expenses", "u-emp-01", GOOD)
    s, b = call(svc, "GET", "/expenses/%d/audit" % e["id"], "u-emp-01")
    assert s == 200 and len(b["items"]) == 1
    ev = b["items"][0]
    assert {k: ev[k] for k in ("seq", "event", "actor_id", "from_status", "to_status")} == \
        {"seq": 1, "event": "submitted", "actor_id": "u-emp-01", "from_status": None, "to_status": "pending"}
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z", ev["at"])
    assert len(call(svc, "GET", "/expenses/%d/audit" % e["id"], "u-emp-01")[1]["items"]) == 1
    assert call(svc, "GET", "/expenses/%d/audit" % e["id"], "u-emp-02")[0] == 404
    assert call(svc, "GET", "/expenses/99999/audit", "u-emp-01")[0] == 404
    assert call(svc, "GET", "/expenses/07/audit", "u-emp-01")[0] == 404
