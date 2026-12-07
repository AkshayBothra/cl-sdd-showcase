"""Adversarial tests for SPEC-001. Starts its own server with a temp seed."""
import json
import os
import re
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 4))
SEED = {"users": [{"id": "u-a", "name": "A"}, {"id": "u-b", "name": "B"}],
        "fx_to_usd": {"USD": "1.0000", "EUR": "1.0800", "GBP": "1.2700", "INR": "0.0120"}}
GOOD = {"amount": "10.00", "currency": "USD", "category": "travel", "description": "x"}
TS = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z"


def start(d):
    seed = d / "org.json"
    seed.write_text(json.dumps(SEED))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db",
                          str(d / "db.sqlite"), "--seed", str(seed)], cwd=ROOT,
                         env=dict(os.environ, PYTHONPATH=ROOT))
    url = "http://127.0.0.1:%d" % port
    for _ in range(100):
        try:
            if httpx.get(url + "/health").status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    return p, url, port


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    p, url, _ = start(tmp_path_factory.mktemp("adv"))
    yield url
    p.terminate()
    p.wait(10)


def post(url, raw, user="u-a", ct="application/json"):
    h = {"Content-Type": ct}
    if user is not None:
        h["X-User-Id"] = user
    return httpx.post(url + "/expenses", content=raw, headers=h)


def j(body):
    return json.dumps(body).encode()


def lst(url, u):
    return httpx.get(url + "/expenses", headers={"X-User-Id": u}).json()["items"]


@pytest.mark.parametrize("amt", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1.00 ",
                                 "1e2", "1000000000.00", "12.50\n", "\u0661.\u0660\u0660", "+1.00",
                                 ".50", "1,00", "", None, 12.5, 5, True, [], {}])
def test_SPEC_001_AC2_bad_amount(svc, amt):
    n = len(lst(svc, "u-a"))
    r = post(svc, j(dict(GOOD, amount=amt)))
    assert r.status_code == 422 and r.json()["error"]["field"] == "amount"
    assert r.json()["error"]["code"] == "validation_error"
    assert len(lst(svc, "u-a")) == n


def test_SPEC_001_AC2_missing_amount(svc):
    b = dict(GOOD)
    del b["amount"]
    assert post(svc, j(b)).json()["error"]["field"] == "amount"


def test_SPEC_001_AC1_boundaries_and_rounding(svc):
    cases = [("0.01", "USD", "0.01"), ("999999999.99", "USD", "999999999.99"),
             ("925.93", "EUR", "1000.00"), ("10.05", "INR", "0.12"), ("0.04", "INR", "0.00"),
             ("0.42", "INR", "0.01"), ("0.41", "INR", "0.00"), ("0.50", "INR", "0.01"),
             ("999999999.99", "GBP", "1269999999.99")]
    for amt, cur, usd in cases:
        r = post(svc, j(dict(GOOD, amount=amt, currency=cur)))
        assert r.status_code == 201, (amt, r.text)
        b = r.json()
        assert b["amount"] == amt and b["currency"] == cur and b["status"] == "pending"
        assert isinstance(b["id"], int)
        assert b["amount_usd"] == usd, (amt, cur, b["amount_usd"], usd)


def test_SPEC_001_AC1_ids_increase_and_extra_fields_ignored(svc):
    a = post(svc, j(dict(GOOD, extra=1, status="approved", id=99, submitter_id="u-b"))).json()
    b = post(svc, j(GOOD)).json()
    assert b["id"] > a["id"] and a["status"] == "pending"
    assert a["submitter_id"] == "u-a" and a["id"] != 99


def test_SPEC_001_AC1_no_content_type_needed(svc):
    assert post(svc, j(GOOD), ct="text/plain").status_code == 201


@pytest.mark.parametrize("field,val", [
    ("currency", "usd"), ("currency", "JPY"), ("currency", ""), ("currency", None),
    ("currency", 1), ("currency", "USD "), ("category", "Travel"), ("category", "food"),
    ("category", None), ("category", ["travel"]), ("description", ""), ("description", "   "),
    ("description", "a" * 501), ("description", 5), ("description", None),
    ("description", "\u00a0\u2003\n\t"), ("description", "\u3000"),
    ("description", "\U0001F600" * 501)])
def test_SPEC_001_AC3_bad_field(svc, field, val):
    r = post(svc, j(dict(GOOD, **{field: val})))
    assert r.status_code == 422 and r.json()["error"]["field"] == field


def test_SPEC_001_AC3_missing_fields(svc):
    for f in ("currency", "category", "description"):
        b = dict(GOOD)
        del b[f]
        assert post(svc, j(b)).json()["error"]["field"] == f


def test_SPEC_001_AC3_description_boundaries_exact(svc):
    for d in ["a" * 500, "\u00e9" * 500, "\U0001F600" * 500, "  padded  ", " a",
              "\u00e9\u0301" * 250, "line\nbreak", "\ud800"]:
        r = post(svc, j(dict(GOOD, description=d)))
        assert r.status_code == 201, (d[:10], r.text)
        assert r.json()["description"] == d
        g = httpx.get(svc + "/expenses/%d" % r.json()["id"], headers={"X-User-Id": "u-a"}).json()
        assert g["description"] == d


def test_SPEC_001_AC3_order(svc):
    bad = {"amount": "x", "currency": "x", "category": "x", "description": ""}
    for first, rest in [("amount", []), ("currency", ["amount"]),
                        ("category", ["amount", "currency"]),
                        ("description", ["amount", "currency", "category"])]:
        b = dict(bad)
        for k in rest:
            b[k] = GOOD[k]
        assert post(svc, j(b)).json()["error"]["field"] == first


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"null", b"5", b"true", b"", b"{", b"not json",
                                 b"\xff\xfe", b"NaN", b"[" * 100000, b"\xef\xbb\xbf{}"])
def test_SPEC_001_AC3_non_object(svc, raw):
    r = post(svc, raw)
    assert r.status_code == 422, r.text
    e = r.json()["error"]
    assert e["code"] == "validation_error" and e["field"] is None and isinstance(e["message"], str)


def test_SPEC_001_AC3_nothing_stored(svc):
    before = len(lst(svc, "u-b"))
    post(svc, b"[]", "u-b")
    post(svc, j(dict(GOOD, currency="x")), "u-b")
    assert len(lst(svc, "u-b")) == before


@pytest.mark.parametrize("uid", [None, "", "U-A", " u-a", "u-a ", "u-a\t", "nobody", "u-"])
def test_SPEC_001_AC4_unauth(svc, uid):
    h = {} if uid is None else {"X-User-Id": uid}
    for m, p, kw in [("POST", "/expenses", {"content": b"garbage"}), ("GET", "/expenses", {}),
                     ("GET", "/expenses/1", {}), ("GET", "/expenses/999999", {}),
                     ("GET", "/expenses/abc", {}), ("GET", "/expenses/1/audit", {}),
                     ("GET", "/expenses/0/audit", {})]:
        try:
            r = httpx.request(m, svc + p, headers=h, **kw)
        except httpx.LocalProtocolError:
            pytest.skip("client refuses to send this header")
        assert r.status_code == 401, (m, p, uid, r.status_code)
        e = r.json()["error"]
        assert e["code"] == "unauthenticated" and e["field"] is None and "message" in e


def test_SPEC_001_AC4_raw_header_whitespace(svc):
    host, port = svc.split("//")[1].split(":")
    for v, want in [("u-a", 200), (" u-a", 401), ("u-a ", 401), ("\tu-a", 401), ("", 401)]:
        s = socket.create_connection((host, int(port)))
        s.sendall(("GET /expenses HTTP/1.1\r\nHost: x\r\nX-User-Id: %s\r\nConnection: close\r\n\r\n"
                   % v).encode())
        data = b""
        while True:
            c = s.recv(4096)
            if not c:
                break
            data += c
        assert (" %d " % want).encode() in data.split(b"\r\n")[0], (repr(v), data[:60])


def test_SPEC_001_AC4_health(svc):
    for h in ({}, {"X-User-Id": "nobody"}, {"X-User-Id": "u-a"}):
        r = httpx.get(svc + "/health", headers=h)
        assert r.status_code == 200 and r.json() == {"status": "ok"}
        assert r.headers["content-type"].startswith("application/json")


def test_SPEC_001_AC5_isolation_and_order(svc):
    ids = {"u-a": [], "u-b": []}
    for i in range(6):
        u = "u-a" if i % 2 else "u-b"
        ids[u].append(post(svc, j(dict(GOOD, description="d%d" % i)), u).json()["id"])
    for u in ids:
        items = lst(svc, u)
        got = [x["id"] for x in items]
        assert got == sorted(got) and set(ids[u]) <= set(got)
        assert all(x["submitter_id"] == u for x in items)
    assert not set(x["id"] for x in lst(svc, "u-a")) & set(x["id"] for x in lst(svc, "u-b"))


def test_SPEC_001_AC5_empty_and_restart(tmp_path):
    p, url, port = start(tmp_path)
    try:
        r = httpx.get(url + "/expenses", headers={"X-User-Id": "u-b"})
        assert r.status_code == 200 and r.json() == {"items": []}
        e = httpx.post(url + "/expenses", json=GOOD, headers={"X-User-Id": "u-a"}).json()
        p.terminate()
        p.wait(10)
        p, url, _ = start(tmp_path)
        g = httpx.get(url + "/expenses/%d" % e["id"], headers={"X-User-Id": "u-a"})
        assert g.json() == e
        n = post(url, j(GOOD)).json()
        assert n["id"] > e["id"]
        a = httpx.get(url + "/expenses/%d/audit" % e["id"], headers={"X-User-Id": "u-a"})
        assert len(a.json()["items"]) == 1
    finally:
        p.terminate()
        p.wait(10)


@pytest.mark.parametrize("sid", ["abc", "0", "07", "7.0", "-1", "+1", "1e0", "%20" "1", "1%20",
                                 "%31", "99999999999999999999999", "9223372036854775808",
                                 "0x1", "1%00", "00", "1_0"])
def test_SPEC_001_AC6_bad_ids(svc, sid):
    post(svc, j(GOOD))
    for suffix in ("", "/audit"):
        r = httpx.get(svc + "/expenses/" + sid + suffix, headers={"X-User-Id": "u-a"})
        assert r.status_code == 404, (sid, suffix, r.status_code)
        assert r.json()["error"]["code"] == "not_found" and r.json()["error"]["field"] is None


def test_SPEC_001_AC6_get_same_and_cross_user(svc):
    c = post(svc, j(dict(GOOD, description="priv"))).json()
    assert httpx.get(svc + "/expenses/%d" % c["id"], headers={"X-User-Id": "u-a"}).json() == c
    missing = httpx.get(svc + "/expenses/999999", headers={"X-User-Id": "u-b"}).json()
    for p in ("/expenses/%d" % c["id"], "/expenses/%d/audit" % c["id"]):
        r = httpx.get(svc + p, headers={"X-User-Id": "u-b"})
        assert r.status_code == 404 and "priv" not in r.text
        assert r.json()["error"]["code"] == "not_found"
        assert r.json() == httpx.get(svc + "/expenses/999999", headers={"X-User-Id": "u-b"}).json()
    assert missing["error"]["field"] is None


def test_SPEC_001_AC6_query_string(svc):
    c = post(svc, j(GOOD)).json()
    r = httpx.get(svc + "/expenses/%d?x=1" % c["id"], headers={"X-User-Id": "u-a"})
    assert r.status_code == 200


def test_SPEC_001_AC7_audit(svc):
    c = post(svc, j(GOOD)).json()
    post(svc, b"[]")
    post(svc, j(dict(GOOD, amount="0.00")))
    ev = httpx.get(svc + "/expenses/%d/audit" % c["id"], headers={"X-User-Id": "u-a"}).json()
    assert list(ev) == ["items"] and len(ev["items"]) == 1
    e = ev["items"][0]
    assert {k: e[k] for k in e if k != "at"} == {
        "seq": 1, "event": "submitted", "actor_id": "u-a", "from_status": None,
        "to_status": "pending", "assigned_to": None, "reason": None}
    assert re.fullmatch(TS, e["at"]) and re.fullmatch(TS, c["created_at"])
    httpx.get(svc + "/expenses/%d" % c["id"], headers={"X-User-Id": "u-a"})
    again = httpx.get(svc + "/expenses/%d/audit" % c["id"], headers={"X-User-Id": "u-a"})
    assert len(again.json()["items"]) == 1


def test_SPEC_001_AC7_failed_submission_no_event_for_next_id(svc):
    a = post(svc, j(GOOD)).json()
    post(svc, b"{}")
    b = post(svc, j(GOOD)).json()
    for x in (a, b):
        r = httpx.get(svc + "/expenses/%d/audit" % x["id"], headers={"X-User-Id": "u-a"})
        assert [e["seq"] for e in r.json()["items"]] == [1]


def test_SPEC_001_AC7_concurrent_submissions(svc):
    with ThreadPoolExecutor(16) as ex:
        rs = list(ex.map(lambda i: post(svc, j(GOOD)), range(40)))
    ids = [r.json()["id"] for r in rs]
    assert all(r.status_code == 201 for r in rs) and len(set(ids)) == 40
    for i in ids[:5]:
        r = httpx.get(svc + "/expenses/%d/audit" % i, headers={"X-User-Id": "u-a"})
        assert len(r.json()["items"]) == 1
