"""Adversarial white-box tests for SPEC-001 (start the service as a subprocess)."""
import json, os, socket, subprocess, sys, time, http.client
import pytest, urllib.parse

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
SEED = {"users": [{"id": "u-emp-01", "name": "A"}, {"id": "u-emp-02", "name": "B"}, {"id": "u-emp-03", "name": "C"}],
        "fx_to_usd": {"USD": "1.0000", "EUR": "1.0800", "GBP": "1.2500", "INR": "0.0120"}}


def H(u="u-emp-01"):
    return {"X-User-Id": u}


def call(port, method, path, headers=None, body=None, raw=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    c.request(method, path, body=data, headers=headers or {})
    r = c.getresponse()
    t = r.read()
    c.close()
    try:
        j = json.loads(t)
    except Exception:
        j = None
    return r.status, j, r.getheader("Content-Type")


def start(d):
    seed = d / "org.json"
    seed.write_text(json.dumps(SEED))
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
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
    p, port = start(tmp_path_factory.mktemp("v"))
    yield port
    p.kill()


GOOD = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train"}


def post(port, body=None, user="u-emp-01", raw=None, **over):
    b = None if raw is not None else (dict(GOOD, **over) if body is None else body)
    return call(port, "POST", "/expenses", H(user), b, raw)


def count(port, u="u-emp-01"):
    return len(call(port, "GET", "/expenses", H(u))[1]["items"])


def test_SPEC_001_AC1_rounding_and_ids(svc):
    s, j, ct = post(svc)
    assert s == 201 and ct == "application/json" and j["amount_usd"] == "1000.00" and j["status"] == "pending"
    assert j["submitter_id"] == "u-emp-01"
    s, j2, _ = post(svc, amount="10.05", currency="INR")
    assert j2["amount_usd"] == "0.12" and j2["id"] > j["id"]
    assert post(svc, amount="0.04", currency="INR")[1]["amount_usd"] == "0.00"
    assert post(svc, amount="0.01", currency="EUR")[1]["amount_usd"] == "0.01"
    assert post(svc, amount="0.50", currency="INR")[1]["amount_usd"] == "0.01"
    assert post(svc, amount="999999999.99", currency="GBP")[1]["amount_usd"] == "1249999999.99"
    assert post(svc, amount="0.01", currency="USD")[0] == 201
    r = post(svc, description="é" * 500, extra=1)
    assert r[0] == 201 and r[1]["description"] == "é" * 500
    r = post(svc, description=" pad ")
    assert r[1]["description"] == " pad "


@pytest.mark.parametrize("amt", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00",
                                 "12.50\n", "1.00 ", "+1.00", "١.٠٠", ".50", "1,00", "", 12.5, 12,
                                 None, True, [], {}])
def test_SPEC_001_AC2_bad_amount(svc, amt):
    n = count(svc)
    s, j, _ = post(svc, amount=amt)
    assert s == 422 and j["error"]["code"] == "validation_error" and j["error"]["field"] == "amount"
    assert isinstance(j["error"]["message"], str)
    assert count(svc) == n


def test_SPEC_001_AC2_missing_amount(svc):
    b = dict(GOOD)
    del b["amount"]
    s, j, _ = post(svc, body=b)
    assert s == 422 and j["error"]["field"] == "amount"


@pytest.mark.parametrize("field,val,exp", [
    ("currency", "usd", "currency"), ("currency", "JPY", "currency"), ("currency", "", "currency"),
    ("currency", None, "currency"), ("currency", 1, "currency"), ("currency", "USD ", "currency"),
    ("category", "Travel", "category"), ("category", "food", "category"), ("category", None, "category"),
    ("category", ["travel"], "category"),
    ("description", "", "description"), ("description", "   ", "description"),
    ("description", "x" * 501, "description"), ("description", "é" * 501, "description"),
    ("description", 5, "description"), ("description", None, "description"),
    ("description", "  \n\t", "description"), ("description", "​", None)])
def test_SPEC_001_AC3_field_rules(svc, field, val, exp):
    n = count(svc)
    s, j, _ = post(svc, **{field: val})
    if exp is None:  # zero-width space is not str.isspace(): must be accepted
        assert s == 201
        return
    assert s == 422 and j["error"]["field"] == exp and count(svc) == n


def test_SPEC_001_AC3_missing_fields_and_order(svc):
    for f in ("currency", "category", "description"):
        b = dict(GOOD)
        del b[f]
        assert post(svc, body=b)[1]["error"]["field"] == f
    assert post(svc, currency="x", category="x", description="")[1]["error"]["field"] == "currency"
    assert post(svc, category="x", description="")[1]["error"]["field"] == "category"
    assert post(svc, amount="x", currency="x")[1]["error"]["field"] == "amount"


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"not json", b"", b"null", b"5", b"\xff\xfe", b"{",
                                 b"[" * 100000])
def test_SPEC_001_AC3_non_object(svc, raw):
    n = count(svc)
    s, j, _ = post(svc, raw=raw)
    assert s == 422 and j["error"]["field"] is None and j["error"]["code"] == "validation_error"
    assert count(svc) == n


def test_SPEC_001_AC3_lone_surrogate_description(svc):
    n = count(svc)
    s, j, _ = post(svc, raw=b'{"amount":"1.00","currency":"USD","category":"other","description":"\\ud800"}')
    assert s in (201, 422)
    assert count(svc) == n + (1 if s == 201 else 0)


@pytest.mark.parametrize("h", [None, "", "U-EMP-01", " u-emp-01", "u-emp-01 ", "nobody"])
def test_SPEC_001_AC4_auth(svc, h):
    hd = {} if h is None else {"X-User-Id": h}
    n = count(svc)
    for m, p, b in [("POST", "/expenses", {}), ("GET", "/expenses", None), ("GET", "/expenses/1", None),
                    ("GET", "/expenses/99999", None), ("GET", "/expenses/abc/audit", None),
                    ("GET", "/expenses/1/audit", None)]:
        s, j, _ = call(svc, m, p, hd, b)
        assert s == 401 and j["error"]["code"] == "unauthenticated" and j["error"]["field"] is None, (m, p)
    s, j, _ = call(svc, "POST", "/expenses", hd, raw=b"garbage")
    assert s == 401
    assert count(svc) == n
    assert call(svc, "GET", "/health", hd)[:2] == (200, {"status": "ok"})
    assert call(svc, "GET", "/health")[:2] == (200, {"status": "ok"})


def test_SPEC_001_AC5_isolation_and_order(svc):
    a = [post(svc, user="u-emp-02", description=f"d{i}")[1]["id"] for i in range(3)]
    post(svc, user="u-emp-01")
    items = call(svc, "GET", "/expenses", H("u-emp-02"))[1]["items"]
    assert [i["id"] for i in items] == a == sorted(a)
    assert all(i["submitter_id"] == "u-emp-02" for i in items)
    assert call(svc, "GET", "/expenses", H("u-emp-03"))[:2] == (200, {"items": []})


@pytest.mark.parametrize("sid", ["abc", "0", "07", "7.0", "-1", "99999999999999999999", "9223372036854775808",
                                 "+1", "٣", "0x1", "1e0"])
def test_SPEC_001_AC6_bad_ids(svc, sid):
    post(svc)
    for suffix in ("", "/audit"):
        s, j, _ = call(svc, "GET", "/expenses/" + urllib.parse.quote(sid) + suffix, H())
        assert s == 404 and j["error"]["code"] == "not_found" and j["error"]["field"] is None


def test_SPEC_001_AC6_visibility(svc):
    e = post(svc, user="u-emp-01")[1]
    assert call(svc, "GET", f"/expenses/{e['id']}", H("u-emp-01"))[1] == e
    s, j, _ = call(svc, "GET", f"/expenses/{e['id']}", H("u-emp-02"))
    s2, j2, _ = call(svc, "GET", "/expenses/987654", H("u-emp-02"))
    assert s == s2 == 404 and j == j2


def test_SPEC_001_AC7_audit(svc):
    e = post(svc)[1]
    s, j, _ = call(svc, "GET", f"/expenses/{e['id']}/audit", H())
    assert s == 200 and len(j["items"]) == 1
    ev = j["items"][0]
    assert {k: ev[k] for k in ev if k != "at"} == {"seq": 1, "event": "submitted", "actor_id": "u-emp-01",
                                                   "from_status": None, "to_status": "pending"}
    assert ev["at"].endswith("Z") and ev["at"][:19].count(":") == 2
    call(svc, "GET", f"/expenses/{e['id']}/audit", H())
    assert len(call(svc, "GET", f"/expenses/{e['id']}/audit", H())[1]["items"]) == 1
    assert call(svc, "GET", f"/expenses/{e['id']}/audit", H("u-emp-02"))[0] == 404
    post(svc, amount="bad")
    e2 = post(svc)[1]
    assert len(call(svc, "GET", f"/expenses/{e2['id']}/audit", H())[1]["items"]) == 1


def test_SPEC_001_AC1_persistence_across_restart(tmp_path):
    p, port = start(tmp_path)
    e = post(port)[1]
    p.kill()
    p.wait()
    p2, port2 = start(tmp_path)
    try:
        assert call(port2, "GET", f"/expenses/{e['id']}", H())[1] == e
        assert len(call(port2, "GET", f"/expenses/{e['id']}/audit", H())[1]["items"]) == 1
        assert post(port2)[1]["id"] > e["id"]
    finally:
        p2.kill()
