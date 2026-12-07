"""White-box adversarial tests for SPEC-001. Each test name carries its criterion id."""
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
SEED = {"users": [{"id": "u-emp-01", "name": "A"}, {"id": "u-emp-02", "name": "B"},
                  {"id": "u-empty", "name": "C"}],
        "fx_to_usd": {"USD": "1.0000", "EUR": "1.0800", "GBP": "1.2700", "INR": "0.0120"}}
OK = {"amount": "10.00", "currency": "USD", "category": "meals", "description": "x"}


def raw(port, method, path, headers=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    if isinstance(body, (dict, list)):
        body = json.dumps(body)
    if isinstance(body, str):
        body = body.encode("utf-8")
    c.putrequest(method, path, skip_accept_encoding=True)
    for k, v in (headers or {}).items():
        c.putheader(k, v)
    if body is not None:
        c.putheader("Content-Length", str(len(body)))
    c.endheaders(body)
    r = c.getresponse()
    d = r.read()
    return r.status, (json.loads(d) if d else None)


def call(port, method, path, user=None, body=None):
    return raw(port, method, path, {"X-User-Id": user} if user is not None else {}, body)


def _start(d, db):
    (d / "seed.json").write_text(json.dumps(SEED))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db", str(db),
                          "--seed", str(d / "seed.json")], cwd=ROOT,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            if call(port, "GET", "/health")[0] == 200:
                return p, port
        except OSError:
            time.sleep(0.1)
    p.kill()
    raise RuntimeError("service did not start")


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    d = tmp_path_factory.mktemp("adv")
    p, port = _start(d, d / "a.db")
    yield port
    p.terminate()
    p.wait(timeout=10)


def post(port, **over):
    b = {**OK, **over}
    b = {k: v for k, v in b.items() if v is not ...}
    return call(port, "POST", "/expenses", "u-emp-01", b)


def test_SPEC_001_AC1_rounding_examples(svc):
    s, b = post(svc, amount="925.93", currency="EUR")
    assert s == 201 and b["amount_usd"] == "1000.00" and b["status"] == "pending"
    assert b["submitter_id"] == "u-emp-01" and b["amount"] == "925.93" and b["currency"] == "EUR"
    assert post(svc, amount="10.05", currency="INR")[1]["amount_usd"] == "0.12"
    assert post(svc, amount="0.04", currency="INR")[1]["amount_usd"] == "0.00"
    assert post(svc, amount="0.50", currency="INR")[1]["amount_usd"] == "0.01"   # 0.006
    assert post(svc, amount="0.25", currency="GBP")[1]["amount_usd"] == "0.32"   # 0.3175
    assert post(svc, amount="0.05", currency="EUR")[1]["amount_usd"] == "0.05"   # 0.054


def test_SPEC_001_AC1_boundaries_and_ids_increase(svc):
    s1, b1 = post(svc, amount="0.01")
    s2, b2 = post(svc, amount="999999999.99", currency="GBP")
    assert s1 == s2 == 201 and b2["id"] > b1["id"] and isinstance(b1["id"], int)
    assert b2["amount"] == "999999999.99"
    assert b2["amount_usd"] == "1269999999.99"   # 999999999.99 * 1.27 = 1269999999.9873 (10 integer digits)


def test_SPEC_001_AC1_description_exact_and_unicode_500(svc):
    d = " \u00e9\t" + "\u00e9" * 497
    assert len(d) == 500
    s, b = post(svc, description=d)
    assert s == 201 and b["description"] == d
    assert post(svc, description="  padded  ")[1]["description"] == "  padded  "
    assert post(svc, description="\u20ac" * 501)[0] == 422


@pytest.mark.parametrize("amt", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2",
                                 "1000000000.00", 12.5, None, ..., "12.50\n", "1.00 ", "\u0663.\u0660\u0660",
                                 "1,00", "+1.00", "", True, ["1.00"], {"a": 1}])
def test_SPEC_001_AC2_bad_amounts(svc, amt):
    before = call(svc, "GET", "/expenses", "u-emp-01")[1]
    s, b = post(svc, amount=amt)
    assert s == 422 and b["error"]["code"] == "validation_error" and b["error"]["field"] == "amount"
    assert isinstance(b["error"]["message"], str)
    assert call(svc, "GET", "/expenses", "u-emp-01")[1] == before


@pytest.mark.parametrize("over,field", [
    ({"currency": "usd"}, "currency"), ({"currency": "JPY"}, "currency"), ({"currency": ""}, "currency"),
    ({"currency": ...}, "currency"), ({"currency": None}, "currency"), ({"currency": ["USD"]}, "currency"),
    ({"currency": "USD "}, "currency"),
    ({"category": "Travel"}, "category"), ({"category": "food"}, "category"), ({"category": ...}, "category"),
    ({"category": ["travel"]}, "category"), ({"category": "travel\n"}, "category"),
    ({"description": ""}, "description"), ({"description": "   "}, "description"),
    ({"description": "x" * 501}, "description"), ({"description": 5}, "description"),
    ({"description": ...}, "description"), ({"description": None}, "description"),
    ({"description": "\u00a0\u2003\n\t"}, "description"),
    ({"amount": "bad", "currency": "x", "category": "x", "description": ""}, "amount"),
    ({"currency": "x", "category": "x", "description": ""}, "currency"),
    ({"category": "x", "description": ""}, "category"),
])
def test_SPEC_001_AC3_field_rules(svc, over, field):
    before = call(svc, "GET", "/expenses", "u-emp-01")[1]
    s, b = post(svc, **over)
    assert s == 422 and b["error"]["field"] == field and b["error"]["code"] == "validation_error"
    assert call(svc, "GET", "/expenses", "u-emp-01")[1] == before


def test_SPEC_001_AC3_zero_width_space_not_whitespace(svc):
    assert post(svc, description="\u200b")[0] == 201   # str.isspace() is False for U+200B


@pytest.mark.parametrize("body", ["[]", '"text"', "not json", "", "null", "123", "true", "{",
                                  b"\xff\xfe", "[" * 100000])
def test_SPEC_001_AC3_non_object_body(svc, body):
    s, b = call(svc, "POST", "/expenses", "u-emp-01", body)
    assert s == 422 and b["error"]["field"] is None and "field" in b["error"]


def test_SPEC_001_AC3_extra_fields_ignored(svc):
    s, b = post(svc, extra=1, id=999, status="approved", submitter_id="u-emp-02")
    assert s == 201 and b["status"] == "pending" and b["submitter_id"] == "u-emp-01" and b["id"] != 999


def test_SPEC_001_AC3_nan_amount(svc):
    s, b = call(svc, "POST", "/expenses", "u-emp-01",
                '{"amount": NaN, "currency":"USD","category":"meals","description":"x"}')
    assert s == 422 and b["error"]["field"] == "amount"


@pytest.mark.parametrize("hdr", [None, "", " ", "U-EMP-01", " u-emp-01", "u-emp-01 ", "nobody",
                                 "u-emp-01\t", "u-emp-0", "u-emp-011"])
@pytest.mark.parametrize("m,path,body", [("POST", "/expenses", "garbage"), ("GET", "/expenses", None),
                                          ("GET", "/expenses/1", None), ("GET", "/expenses/1/audit", None),
                                          ("GET", "/expenses/abc", None), ("GET", "/expenses/0", None)])
def test_SPEC_001_AC4_401_first(svc, hdr, m, path, body):
    post(svc)
    h = {} if hdr is None else {"X-User-Id": hdr}
    s, b = raw(svc, m, path, h, body)
    assert s == 401 and b["error"]["code"] == "unauthenticated" and b["error"]["field"] is None


def test_SPEC_001_AC4_health(svc):
    assert raw(svc, "GET", "/health") == (200, {"status": "ok"})
    assert raw(svc, "GET", "/health", {"X-User-Id": "bogus"}) == (200, {"status": "ok"})


def test_SPEC_001_AC4_lowercase_header_name_accepted(svc):
    assert raw(svc, "GET", "/expenses", {"x-user-id": "u-emp-01"})[0] == 200


def test_SPEC_001_AC5_isolation_and_order(svc):
    ids1 = [post(svc)[1]["id"] for _ in range(3)]
    other = call(svc, "POST", "/expenses", "u-emp-02", OK)[1]["id"]
    l1 = call(svc, "GET", "/expenses", "u-emp-01")[1]["items"]
    l2 = call(svc, "GET", "/expenses", "u-emp-02")[1]["items"]
    assert [e["id"] for e in l1] == sorted(e["id"] for e in l1)
    assert set(ids1) <= {e["id"] for e in l1} and other not in {e["id"] for e in l1}
    assert all(e["submitter_id"] == "u-emp-01" for e in l1)
    assert all(e["submitter_id"] == "u-emp-02" for e in l2) and other in {e["id"] for e in l2}
    assert call(svc, "GET", "/expenses", "u-empty") == (200, {"items": []})


def test_SPEC_001_AC5_query_string_ignored(svc):
    assert call(svc, "GET", "/expenses?x=1", "u-empty") == (200, {"items": []})


def test_SPEC_001_AC6_roundtrip_and_isolation(svc):
    s, b = post(svc)
    assert call(svc, "GET", "/expenses/%d" % b["id"], "u-emp-01") == (200, b)
    s, e = call(svc, "GET", "/expenses/%d" % b["id"], "u-emp-02")
    assert s == 404 and e["error"]["code"] == "not_found" and e["error"]["field"] is None
    s2, e2 = call(svc, "GET", "/expenses/999999", "u-emp-02")
    assert (s2, e2["error"]["code"], e2["error"]["field"]) == (404, "not_found", None)
    assert e["error"]["message"] == e2["error"]["message"]


@pytest.mark.parametrize("p", ["abc", "0", "07", "1.0", "-1", "%31x", "%EF%BC%91", "%201", "1%20", "+1",
                               "1e0", "0x1", "99999999999999999999", "9223372036854775808",
                               "9" * 5000, "%D9%A3", "%00"])
def test_SPEC_001_AC6_bad_ids(svc, p):
    post(svc)
    for suffix in ("", "/audit"):
        s, b = call(svc, "GET", "/expenses/" + p + suffix, "u-emp-01")
        assert s == 404 and b["error"]["code"] == "not_found", (p, suffix, s, b)


def test_SPEC_001_AC6_percent_encoded_real_id_is_not_exact_form(svc):
    # contract 6.4: only the exact decimal form matches. "%31" decodes to "1"; behaviour either
    # way is arguable, so only check that a leading-zero form of a real id is 404.
    b = post(svc)[1]
    assert call(svc, "GET", "/expenses/0%d" % b["id"], "u-emp-01")[0] == 404


def test_SPEC_001_AC7_audit(svc):
    s, b = post(svc)
    s, a = call(svc, "GET", "/expenses/%d/audit" % b["id"], "u-emp-01")
    assert s == 200 and len(a["items"]) == 1
    ev = a["items"][0]
    assert {k: ev[k] for k in ev if k != "at"} == {"seq": 1, "event": "submitted", "actor_id": "u-emp-01",
                                                   "from_status": None, "to_status": "pending",
                                                   "assigned_to": None, "reason": None}  # SPEC-002 D-events
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z", ev["at"])
    assert call(svc, "GET", "/expenses/%d/audit" % b["id"], "u-emp-02")[0] == 404
    assert call(svc, "GET", "/expenses/888888/audit", "u-emp-01")[0] == 404
    assert len(call(svc, "GET", "/expenses/%d/audit" % b["id"], "u-emp-01")[1]["items"]) == 1


def test_SPEC_001_AC7_failed_post_no_event(svc):
    b = post(svc)[1]
    post(svc, amount="bad")
    b2 = post(svc)[1]
    assert b2["id"] > b["id"]
    assert len(call(svc, "GET", "/expenses/%d/audit" % b2["id"], "u-emp-01")[1]["items"]) == 1


def test_SPEC_001_AC1_AC7_persistence_across_restart(tmp_path):
    p, port = _start(tmp_path, tmp_path / "p.db")
    try:
        b = post(port)[1]
    finally:
        p.terminate()
        p.wait(timeout=10)
    p, port = _start(tmp_path, tmp_path / "p.db")
    try:
        assert call(port, "GET", "/expenses/%d" % b["id"], "u-emp-01") == (200, b)
        assert len(call(port, "GET", "/expenses/%d/audit" % b["id"], "u-emp-01")[1]["items"]) == 1
        assert post(port)[1]["id"] > b["id"]
    finally:
        p.terminate()
        p.wait(timeout=10)


def test_SPEC_001_AC1_timestamp_format(svc):
    b = post(svc)[1]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z", b["created_at"])
