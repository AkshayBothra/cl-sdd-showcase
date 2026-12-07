"""Adversarial tests for SPEC-001. Spawns the real service with a self-made seed."""
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import time

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 4))
SEED = {"users": [{"id": "u-a", "name": "A"}, {"id": "u-b", "name": "B"}],
        "fx_to_usd": {"USD": "1.0000", "EUR": "1.0800", "GBP": "1.2700", "INR": "0.0120"}}
OK = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "x"}


def with_(**kw):
    d = dict(OK)
    d.update(kw)
    return d


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    d = tmp_path_factory.mktemp("adv")
    seed = d / "seed.json"
    seed.write_text(json.dumps(SEED))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db", str(d / "t.db"),
                          "--seed", str(seed)], cwd=ROOT)
    for _ in range(100):
        try:
            http.client.HTTPConnection("127.0.0.1", port, timeout=1).request("GET", "/health")
            break
        except OSError:
            time.sleep(0.1)
    yield port
    p.terminate()
    p.wait(10)


def call(port, method, path, user=None, body=None, raw=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"X-User-Id": user} if user is not None else {}
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    t = r.read()
    return r.status, json.loads(t)


@pytest.mark.parametrize("amt", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2",
                                 "1000000000.00", "1.00\n", "\u0661.00", "1.00 ", 12.5, None, True, [],
                                 "+1.00", ".50"])
def test_SPEC_001_AC2_bad_amount(srv, amt):
    before = call(srv, "GET", "/expenses", "u-a")[1]
    s, b = call(srv, "POST", "/expenses", "u-a", with_(amount=amt))
    assert s == 422 and b["error"]["field"] == "amount" and b["error"]["code"] == "validation_error"
    assert call(srv, "GET", "/expenses", "u-a")[1] == before


@pytest.mark.parametrize("amt", ["0.01", "999999999.99"])
def test_SPEC_001_AC1_boundary_amount(srv, amt):
    s, b = call(srv, "POST", "/expenses", "u-a", with_(amount=amt))
    assert s == 201 and b["amount"] == amt


def test_SPEC_001_AC1_rounding(srv):
    for amt, cur, exp in [("925.93", "EUR", "1000.00"), ("10.05", "INR", "0.12"),
                          ("0.04", "INR", "0.00"), ("0.50", "INR", "0.01"),
                          ("0.05", "INR", "0.00"), ("0.50", "EUR", "0.54"),
                          ("999999999.99", "GBP", "1269999999.99")]:
        s, b = call(srv, "POST", "/expenses", "u-a", with_(amount=amt, currency=cur))
        assert s == 201 and b["amount_usd"] == exp, (amt, cur, b)


def test_SPEC_001_AC1_ids_increase_and_exact_echo(srv):
    desc = " \u00e9\t\u00a0 "
    a = call(srv, "POST", "/expenses", "u-a", with_(description=desc))[1]
    b = call(srv, "POST", "/expenses", "u-b", OK)[1]
    assert b["id"] > a["id"] and a["description"] == desc and a["status"] == "pending"
    assert a["submitter_id"] == "u-a"


@pytest.mark.parametrize("patch,field", [
    ({"currency": "usd"}, "currency"), ({"currency": "JPY"}, "currency"), ({"currency": ""}, "currency"),
    ({"currency": 1}, "currency"), ({"category": "Travel"}, "category"), ({"category": "food"}, "category"),
    ({"category": None}, "category"), ({"description": ""}, "description"),
    ({"description": "   "}, "description"), ({"description": "\u2003\n"}, "description"),
    ({"description": "a" * 501}, "description"), ({"description": "\u00e9" * 501}, "description"),
    ({"description": 5}, "description"),
    ({"currency": "JPY", "category": "x", "description": ""}, "currency"),
    ({"category": "x", "description": ""}, "category")])
def test_SPEC_001_AC3_bad_fields(srv, patch, field):
    s, b = call(srv, "POST", "/expenses", "u-a", with_(**patch))
    assert s == 422 and b["error"]["field"] == field


@pytest.mark.parametrize("k", ["amount", "currency", "category", "description"])
def test_SPEC_001_AC3_missing(srv, k):
    body = {x: v for x, v in OK.items() if x != k}
    s, b = call(srv, "POST", "/expenses", "u-a", body)
    assert s == 422 and b["error"]["field"] == k


def test_SPEC_001_AC3_valid_500_and_extra(srv):
    s, b = call(srv, "POST", "/expenses", "u-a", with_(description="\u00e9" * 500, extra=1))
    assert s == 201 and len(b["description"]) == 500


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"nope", b"", b"null", b"\xff\xfe", b"12",
                                 b"\xef\xbb\xbf{}"])
def test_SPEC_001_AC3_non_object(srv, raw):
    s, b = call(srv, "POST", "/expenses", "u-a", raw=raw)
    assert s == 422 and b["error"]["field"] is None


def test_SPEC_001_AC3_lone_surrogate_description(srv):
    """Lone surrogate escape is valid JSON; service must still answer."""
    raw = b'{"amount":"1.00","currency":"USD","category":"other","description":"\\ud800"}'
    try:
        s, b = call(srv, "POST", "/expenses", "u-a", raw=raw)
    except Exception as e:
        pytest.fail("no valid response: %r" % (e,))
    assert s in (201, 422)


def test_SPEC_001_AC3_deep_nesting(srv):
    raw = b"[" * 100000
    try:
        s, b = call(srv, "POST", "/expenses", "u-a", raw=raw)
    except Exception as e:
        pytest.fail("no valid response: %r" % (e,))
    assert s == 422 and b["error"]["field"] is None


@pytest.mark.parametrize("uid", [None, "", "U-A", "u-a ", "u-c"])
@pytest.mark.parametrize("m,p", [("POST", "/expenses"), ("GET", "/expenses"), ("GET", "/expenses/1"),
                                 ("GET", "/expenses/1/audit"), ("GET", "/expenses/abc"),
                                 ("GET", "/expenses/999/audit")])
def test_SPEC_001_AC4_unauth(srv, uid, m, p):
    s, b = call(srv, m, p, uid, raw=b"garbage" if m == "POST" else None)
    assert s == 401 and b["error"]["code"] == "unauthenticated" and b["error"]["field"] is None


def test_SPEC_001_AC4_health(srv):
    assert call(srv, "GET", "/health") == (200, {"status": "ok"})
    assert call(srv, "GET", "/health", "bogus") == (200, {"status": "ok"})


def test_SPEC_001_AC5_isolation_and_order(srv):
    call(srv, "POST", "/expenses", "u-b", OK)
    call(srv, "POST", "/expenses", "u-a", OK)
    for u in ("u-a", "u-b"):
        items = call(srv, "GET", "/expenses", u)[1]["items"]
        assert items and all(i["submitter_id"] == u for i in items)
        assert [i["id"] for i in items] == sorted(i["id"] for i in items)


def test_SPEC_001_AC6_not_found_variants(srv):
    e = call(srv, "POST", "/expenses", "u-a", OK)[1]
    assert call(srv, "GET", "/expenses/%d" % e["id"], "u-a")[1] == e
    for p in ["/expenses/%d" % e["id"], "/expenses/%d/audit" % e["id"]]:
        s, b = call(srv, "GET", p, "u-b")
        assert s == 404 and b["error"]["code"] == "not_found"
    for i in ["abc", "0", "07", "0%d" % e["id"], "%d.0" % e["id"], "-1", "+1",
              "99999999999999999999999", "%D9%A3", "1%20", ""]:
        for suffix in ("", "/audit"):
            s, b = call(srv, "GET", "/expenses/%s%s" % (i, suffix), "u-a")
            assert s == 404 and b["error"]["code"] == "not_found" and b["error"]["field"] is None, (i, s)


def test_SPEC_001_AC7_audit(srv):
    e = call(srv, "POST", "/expenses", "u-a", OK)[1]
    s, b = call(srv, "GET", "/expenses/%d/audit" % e["id"], "u-a")
    assert s == 200 and len(b["items"]) == 1
    ev = b["items"][0]
    assert {k: ev[k] for k in ev if k != "at"} == {"seq": 1, "event": "submitted", "actor_id": "u-a",
                                                    "from_status": None, "to_status": "pending",
                                                    "assigned_to": None, "reason": None}  # SPEC-002 D7 fields
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z", ev["at"])


def test_SPEC_001_AC7_failed_submit_records_nothing(srv):
    a = call(srv, "POST", "/expenses", "u-a", OK)[1]
    n = len(call(srv, "GET", "/expenses", "u-a")[1]["items"])
    call(srv, "POST", "/expenses", "u-a", with_(amount="0.00"))
    assert len(call(srv, "GET", "/expenses", "u-a")[1]["items"]) == n
    b = call(srv, "POST", "/expenses", "u-a", OK)[1]
    assert b["id"] > a["id"]
    assert call(srv, "GET", "/expenses/%d/audit" % b["id"], "u-a")[1]["items"][0]["seq"] == 1
