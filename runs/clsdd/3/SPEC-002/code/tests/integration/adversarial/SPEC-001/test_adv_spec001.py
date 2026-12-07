"""Adversarial white-box tests for SPEC-001 (own seed file, real server process)."""
import json
import os
import re
import socket
import subprocess
import sys
import time
from decimal import Decimal, ROUND_HALF_UP

import httpx
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SEED = {"users": [{"id": "u-emp-01", "name": "A"}, {"id": "u-emp-02", "name": "B"},
                  {"id": "u-emp-03", "name": "C"}],
        "fx_to_usd": {"USD": "1.0000", "EUR": "1.0800", "GBP": "1.2700", "INR": "0.0120"}}
V = {"amount": "10.00", "currency": "USD", "category": "meals", "description": "x"}


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    d = tmp_path_factory.mktemp("adv")
    seed = d / "org.json"
    seed.write_text(json.dumps(SEED))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db",
                          str(d / "t.db"), "--seed", str(seed)], cwd=ROOT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(base + "/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        p.kill()
        pytest.skip("service did not start")
    yield base
    p.terminate()
    p.wait(10)


def call(base, method, path, user=None, raw=None, **kw):
    h = {"X-User-Id": user} if user is not None else {}
    if raw is not None:
        h["Content-Type"] = "application/json"
        kw["content"] = raw
    return httpx.request(method, base + path, headers=h, timeout=10, **kw)


def count(base, u):
    return len(call(base, "GET", "/expenses", u).json()["items"])


def test_SPEC_001_AC1_boundaries_and_rounding(srv):
    r = call(srv, "POST", "/expenses", "u-emp-01", json=dict(V, amount="999999999.99", currency="GBP"))
    exp = (Decimal("999999999.99") * Decimal("1.2700")).quantize(Decimal("0.01"), ROUND_HALF_UP)
    assert r.status_code == 201 and r.json()["amount_usd"] == format(exp, "f")
    r = call(srv, "POST", "/expenses", "u-emp-01", json=dict(V, amount="0.01", currency="INR"))
    assert r.status_code == 201 and r.json()["amount_usd"] == "0.00"
    r = call(srv, "POST", "/expenses", "u-emp-01", json=dict(V, amount="0.04", currency="INR"))
    assert r.json()["amount_usd"] == "0.00"
    ids = [e["id"] for e in call(srv, "GET", "/expenses", "u-emp-01").json()["items"]]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)


def test_SPEC_001_AC1_description_exact_roundtrip(srv):
    d = " \u00e9" * 250
    r = call(srv, "POST", "/expenses", "u-emp-01", json=dict(V, description=d))
    assert r.status_code == 201 and r.json()["description"] == d
    d2 = "\u3000a\u3000"
    r = call(srv, "POST", "/expenses", "u-emp-01", json=dict(V, description=d2))
    assert r.status_code == 201 and r.json()["description"] == d2
    r = call(srv, "POST", "/expenses", "u-emp-01", json=dict(V, description="\U0001F600" * 500))
    assert r.status_code == 201


BAD_AMOUNTS = ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1.00 ", "1e2",
               "1000000000.00", "12.50\n", "+1.00", "1,00", ".50", "1.", "\u0661.00",
               "1.0\u0660", "0x1.00", "NaN", "", "00.01", "1_0.00"]


@pytest.mark.parametrize("a", BAD_AMOUNTS)
def test_SPEC_001_AC2_bad_amount_string(srv, a):
    n = count(srv, "u-emp-02")
    r = call(srv, "POST", "/expenses", "u-emp-02", json=dict(V, amount=a))
    assert r.status_code == 422, a
    e = r.json()["error"]
    assert e["code"] == "validation_error" and e["field"] == "amount" and isinstance(e["message"], str)
    assert count(srv, "u-emp-02") == n


@pytest.mark.parametrize("a", [12.5, 12, 0, None, True, [], {}, ["1.00"]])
def test_SPEC_001_AC2_bad_amount_types(srv, a):
    r = call(srv, "POST", "/expenses", "u-emp-02", json=dict(V, amount=a))
    assert r.status_code == 422 and r.json()["error"]["field"] == "amount"


def test_SPEC_001_AC2_amount_missing_and_json_number_raw(srv):
    b = dict(V)
    del b["amount"]
    assert call(srv, "POST", "/expenses", "u-emp-02", json=b).json()["error"]["field"] == "amount"
    r = call(srv, "POST", "/expenses", "u-emp-02",
             raw='{"amount": 12.50, "currency":"USD","category":"meals","description":"x"}')
    assert r.status_code == 422 and r.json()["error"]["field"] == "amount"


@pytest.mark.parametrize("field,val", [
    ("currency", "usd"), ("currency", "JPY"), ("currency", ""), ("currency", None), ("currency", 1),
    ("currency", "USD "), ("currency", ["USD"]),
    ("category", "Travel"), ("category", "food"), ("category", ""), ("category", None),
    ("category", "meals "),
    ("description", ""), ("description", "   "), ("description", "\t\n"), ("description", "\u3000"),
    ("description", "\u00a0"), ("description", "a" * 501), ("description", "\u00e9" * 501),
    ("description", 5), ("description", None), ("description", ["a"])])
def test_SPEC_001_AC3_field_rules(srv, field, val):
    n = count(srv, "u-emp-02")
    r = call(srv, "POST", "/expenses", "u-emp-02", json=dict(V, **{field: val}))
    assert r.status_code == 422 and r.json()["error"]["field"] == field
    assert r.json()["error"]["code"] == "validation_error"
    assert count(srv, "u-emp-02") == n


@pytest.mark.parametrize("field", ["currency", "category", "description"])
def test_SPEC_001_AC3_missing_field(srv, field):
    b = dict(V)
    del b[field]
    assert call(srv, "POST", "/expenses", "u-emp-02", json=b).json()["error"]["field"] == field


def test_SPEC_001_AC3_order_of_fields(srv):
    allbad = {"amount": "0", "currency": "x", "category": "x", "description": ""}
    seq = ["amount", "currency", "category", "description"]
    for i in range(4):
        b = dict(V)
        for f in seq[i:]:
            b[f] = allbad[f]
        assert call(srv, "POST", "/expenses", "u-emp-02", json=b).json()["error"]["field"] == seq[i]


@pytest.mark.parametrize("raw", ["[]", '"text"', "not json", "", "null", "123", "true", "{", "[{}]",
                                 b"\xff\xfe", b"\xff{}", "[" * 100000])
def test_SPEC_001_AC3_non_object_body(srv, raw):
    n = count(srv, "u-emp-02")
    r = call(srv, "POST", "/expenses", "u-emp-02", raw=raw)
    assert r.status_code == 422, raw
    e = r.json()["error"]
    assert e["code"] == "validation_error" and e["field"] is None
    assert count(srv, "u-emp-02") == n


def test_SPEC_001_AC3_no_body_and_content_type_ignored(srv):
    r = call(srv, "POST", "/expenses", "u-emp-02")
    assert r.status_code == 422 and r.json()["error"]["field"] is None
    r = httpx.post(srv + "/expenses", headers={"X-User-Id": "u-emp-02", "Content-Type": "text/plain"},
                   content=json.dumps(V))
    assert r.status_code == 201


def test_SPEC_001_AC3_lone_surrogate_description(srv):
    # A JSON-valid string; contract: any 1..500 non-whitespace string is valid. Must not 500.
    r = call(srv, "POST", "/expenses", "u-emp-02",
             raw='{"amount":"1.00","currency":"USD","category":"meals","description":"a\\ud800b"}')
    assert r.status_code in (201, 422)


@pytest.mark.parametrize("hdr", [None, "", "U-EMP-01", "nobody",
                                 "u-emp-01,u-emp-02", "u-emp-0"])
def test_SPEC_001_AC4_bad_identity_all_endpoints(srv, hdr):
    call(srv, "POST", "/expenses", "u-emp-01", json=V)
    h = {"X-User-Id": hdr} if hdr is not None else {}
    cases = [("POST", "/expenses", b"garbage"), ("POST", "/expenses", b"{}"),
             ("GET", "/expenses", None), ("GET", "/expenses/1", None),
             ("GET", "/expenses/999999", None), ("GET", "/expenses/abc", None),
             ("GET", "/expenses/1/audit", None), ("GET", "/expenses/zz/audit", None)]
    for m, p, body in cases:
        r = httpx.request(m, srv + p, headers=h, timeout=5, content=body)
        assert r.status_code == 401, (m, p, hdr, r.text)
        e = r.json()["error"]
        assert e["code"] == "unauthenticated" and e["field"] is None


@pytest.mark.parametrize("val", ["u-emp-01 ", "u-emp-01\t", "u-emp-01  "])  # leading space is HTTP OWS, stripped on the wire
def test_SPEC_001_AC4_padded_identity_raw_socket(srv, val):
    """SPEC-001-AC4: surrounding whitespace in X-User-Id -> 401 (raw socket; httpx refuses)."""
    port = int(srv.rsplit(":", 1)[1])
    with socket.create_connection(("127.0.0.1", port), timeout=5) as c:
        c.sendall(("GET /expenses HTTP/1.1\r\nHost: x\r\nX-User-Id:" + val
                   + "\r\nConnection: close\r\n\r\n").encode())
        data = b""
        while chunk := c.recv(4096):
            data += chunk
    assert data.split(b" ", 2)[1] == b"401", data


def test_SPEC_001_AC4_health(srv):
    assert call(srv, "GET", "/health").json() == {"status": "ok"}
    assert call(srv, "GET", "/health", "bogus").json() == {"status": "ok"}


def test_SPEC_001_AC5_isolation_and_order(srv):
    a = [call(srv, "POST", "/expenses", "u-emp-01", json=V).json()["id"] for _ in range(3)]
    b = [call(srv, "POST", "/expenses", "u-emp-02", json=V).json()["id"] for _ in range(2)]
    la = [e["id"] for e in call(srv, "GET", "/expenses", "u-emp-01").json()["items"]]
    lb = [e["id"] for e in call(srv, "GET", "/expenses", "u-emp-02").json()["items"]]
    assert set(a) <= set(la) and not set(b) & set(la) and set(b) <= set(lb) and not set(a) & set(lb)
    assert la == sorted(la) and lb == sorted(lb)
    assert call(srv, "GET", "/expenses", "u-emp-03").json() == {"items": []}


def test_SPEC_001_AC6_read_and_404s(srv):
    e = call(srv, "POST", "/expenses", "u-emp-01", json=V).json()
    r = call(srv, "GET", f"/expenses/{e['id']}", "u-emp-01")
    assert r.status_code == 200 and r.json() == e
    other = call(srv, "GET", f"/expenses/{e['id']}", "u-emp-02")
    missing = call(srv, "GET", "/expenses/99999", "u-emp-02")
    assert other.status_code == 404 and other.json() == missing.json()
    for p in ["abc", "0", f"0{e['id']}", f"{e['id']}.0", "+1", "-1", "1%20", "1e0",
              "99999999999999999999999999", "9223372036854775808", "1/x"]:
        r = call(srv, "GET", f"/expenses/{p}", "u-emp-01")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", p
    assert call(srv, "GET", f"/expenses/{e['id']}?x=1", "u-emp-01").status_code == 200


def test_SPEC_001_AC7_audit(srv):
    e = call(srv, "POST", "/expenses", "u-emp-01", json=V).json()
    r = call(srv, "GET", f"/expenses/{e['id']}/audit", "u-emp-01")
    items = r.json()["items"]
    assert r.status_code == 200 and len(items) == 1
    ev = items[0]
    assert {k: ev[k] for k in ("seq", "event", "actor_id", "from_status", "to_status")} == \
        {"seq": 1, "event": "submitted", "actor_id": "u-emp-01", "from_status": None,
         "to_status": "pending"}
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z", ev["at"])
    assert call(srv, "GET", f"/expenses/{e['id']}/audit", "u-emp-02").status_code == 404
    assert call(srv, "GET", "/expenses/9999999/audit", "u-emp-01").status_code == 404
    assert call(srv, "GET", f"/expenses/0{e['id']}/audit", "u-emp-01").status_code == 404
    assert len(call(srv, "GET", f"/expenses/{e['id']}/audit", "u-emp-01").json()["items"]) == 1


def test_SPEC_001_AC7_failed_submission_no_event_and_ids_increase(srv):
    e1 = call(srv, "POST", "/expenses", "u-emp-01", json=V).json()
    call(srv, "POST", "/expenses", "u-emp-01", json=dict(V, amount="bad"))
    e2 = call(srv, "POST", "/expenses", "u-emp-01", json=V).json()
    assert e2["id"] > e1["id"]
    assert len(call(srv, "GET", f"/expenses/{e2['id']}/audit", "u-emp-01").json()["items"]) == 1
