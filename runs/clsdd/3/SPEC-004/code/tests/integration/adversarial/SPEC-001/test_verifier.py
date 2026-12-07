"""Verifier adversarial tests for SPEC-001 (white-box: spawns the real service with its own seed)."""
import http.client, json, os, socket, subprocess, sys, time, re
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 4))
SEED = {"users": [{"id": "u-a", "name": "A"}, {"id": "u-b", "name": "B"}, {"id": "u-c", "name": "C"}],
        "fx_to_usd": {"USD": "1.0000", "EUR": "1.0800", "GBP": "1.2700", "INR": "0.0120"}}
OK = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "x"}
TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")


def start(d, db):
    seed = d / "seed.json"
    seed.write_text(json.dumps(SEED))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db", str(db),
                          "--seed", str(seed)], cwd=ROOT)
    for _ in range(100):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=1); c.request("GET", "/health"); c.getresponse().read(); break
        except OSError:
            time.sleep(0.1)
    return p, port


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    d = tmp_path_factory.mktemp("v")
    p, port = start(d, d / "t.db")
    yield port
    p.terminate(); p.wait(10)


def call(port, method, path, user=None, body=None, raw=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = dict(headers or {})
    if user is not None:
        h["X-User-Id"] = user
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    c.request(method, path, body=data, headers=h)
    r = c.getresponse(); t = r.read()
    return r.status, json.loads(t), r


def w(**kw):
    d = dict(OK); d.update(kw); return d


def test_SPEC_001_AC1_examples_and_ids(srv):
    s, b, r = call(srv, "POST", "/expenses", "u-a", w())
    assert s == 201 and b["amount_usd"] == "1000.00" and b["status"] == "pending" and b["submitter_id"] == "u-a"
    assert r.getheader("Content-Type").startswith("application/json") and TS.match(b["created_at"])
    s2, b2, _ = call(srv, "POST", "/expenses", "u-b", w(amount="10.05", currency="INR"))
    assert b2["amount_usd"] == "0.12" and b2["id"] > b["id"]
    _, b3, _ = call(srv, "POST", "/expenses", "u-a", w(amount="0.04", currency="INR"))
    assert b3["amount_usd"] == "0.00"
    _, b4, _ = call(srv, "POST", "/expenses", "u-a", w(amount="999999999.99", currency="GBP"))
    assert b4["amount_usd"] == "1269999999.99"  # 999999999.99 * 1.27 = 1269999999.9873
    _, b5, _ = call(srv, "POST", "/expenses", "u-a", w(amount="0.01", currency="USD"))
    assert b5["amount_usd"] == "0.01"
    _, b6, _ = call(srv, "POST", "/expenses", "u-a", w(amount="0.04", currency="GBP"))
    assert b6["amount_usd"] == "0.05"  # 0.0508


def test_SPEC_001_AC1_description_exact_unicode_and_extra_fields(srv):
    desc = "  é" + "漢" * 497
    assert len(desc) == 500
    s, b, _ = call(srv, "POST", "/expenses", "u-a", w(description=desc, extra=1, id=99, status="approved"))
    assert s == 201 and b["description"] == desc and b["status"] == "pending" and b["id"] != 99
    _, g, _ = call(srv, "GET", "/expenses/%d" % b["id"], "u-a")
    assert g == b


def test_SPEC_001_AC1_non_json_content_type_and_ids_increase(srv):
    ids = []
    for _ in range(5):
        s, b, _ = call(srv, "POST", "/expenses", "u-c", raw=json.dumps(OK).encode(), headers={"Content-Type": "text/plain"})
        assert s == 201; ids.append(b["id"])
    assert ids == sorted(set(ids))


@pytest.mark.parametrize("amt", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00",
                                 "1.00\n", "1.00 ", 12.5, None, True, [], {}, "+1.00", ".50", "1,00", "０.01", "١.00", "0.001", "00.00", "NaN", "", "1.0"])
def test_SPEC_001_AC2_bad_amount(srv, amt):
    before = call(srv, "GET", "/expenses", "u-a")[1]
    s, b, _ = call(srv, "POST", "/expenses", "u-a", w(amount=amt))
    assert s == 422 and b["error"]["code"] == "validation_error" and b["error"]["field"] == "amount"
    assert isinstance(b["error"]["message"], str)
    assert call(srv, "GET", "/expenses", "u-a")[1] == before


def test_SPEC_001_AC2_missing_amount_and_boundaries(srv):
    body = w(); del body["amount"]
    assert call(srv, "POST", "/expenses", "u-a", body)[0] == 422
    for a in ("0.01", "999999999.99", "0.10"):
        assert call(srv, "POST", "/expenses", "u-a", w(amount=a))[0] == 201


@pytest.mark.parametrize("kw,field", [
    ({"currency": "usd"}, "currency"), ({"currency": "JPY"}, "currency"), ({"currency": ""}, "currency"),
    ({"currency": None}, "currency"), ({"currency": 1}, "currency"), ({"currency": ["USD"]}, "currency"), ({"currency": "USD "}, "currency"),
    ({"category": "Travel"}, "category"), ({"category": "food"}, "category"), ({"category": None}, "category"), ({"category": ["travel"]}, "category"), ({"category": "travel "}, "category"),
    ({"description": ""}, "description"), ({"description": "   "}, "description"), ({"description": "\t\n"}, "description"),
    ({"description": "  "}, "description"), ({"description": "a" * 501}, "description"), ({"description": "漢" * 501}, "description"),
    ({"description": 5}, "description"), ({"description": None}, "description"), ({"description": ["a"]}, "description"),
    ({"currency": "JPY", "category": "x", "description": ""}, "currency"),
    ({"category": "x", "description": ""}, "category"),
    ({"amount": "0.00", "currency": "JPY"}, "amount"),
])
def test_SPEC_001_AC3_field_errors(srv, kw, field):
    before = call(srv, "GET", "/expenses", "u-a")[1]
    raw = json.dumps(w(**kw)).encode()
    s, b, _ = call(srv, "POST", "/expenses", "u-a", raw=raw)
    assert s == 422 and b["error"]["code"] == "validation_error" and b["error"]["field"] == field
    assert call(srv, "GET", "/expenses", "u-a")[1] == before


def test_SPEC_001_AC3_lone_surrogate_description(srv):
    # JSON escape of a lone surrogate; contract only bars empty/whitespace/length, so 201 or 422 both defensible; must not 500
    raw = b'{"amount":"1.00","currency":"USD","category":"other","description":"\\ud800"}'
    s, b, _ = call(srv, "POST", "/expenses", "u-a", raw=raw)
    assert s in (201, 422), s


@pytest.mark.parametrize("field", ["currency", "category", "description"])
def test_SPEC_001_AC3_missing_field(srv, field):
    body = w(); del body[field]
    s, b, _ = call(srv, "POST", "/expenses", "u-a", body)
    assert s == 422 and b["error"]["field"] == field


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"not json", b"", b"null", b"5", b"true", b"{", b"\xff\xfe",
                                 b"[" * 100000, b'{"amount":"1.00"} trailing'])
def test_SPEC_001_AC3_non_object_body(srv, raw):
    s, b, _ = call(srv, "POST", "/expenses", "u-a", raw=raw)
    assert s == 422 and b["error"]["code"] == "validation_error" and b["error"]["field"] is None


def test_SPEC_001_AC3_exactly_500_ok(srv):
    assert call(srv, "POST", "/expenses", "u-a", w(description="a" * 500))[0] == 201
    assert call(srv, "POST", "/expenses", "u-a", w(description=" " * 499 + "a"))[0] == 201


@pytest.mark.parametrize("method,path", [("POST", "/expenses"), ("GET", "/expenses"), ("GET", "/expenses/1"),
                                         ("GET", "/expenses/1/audit"), ("GET", "/expenses/999999/audit"), ("GET", "/expenses/abc")])
@pytest.mark.parametrize("uid", [None, "", "U-A", "u-a ", "u-x", "U-a"])
def test_SPEC_001_AC4_unauthenticated(srv, method, path, uid):
    body = b"garbage" if method == "POST" else None
    s, b, _ = call(srv, method, path, uid, raw=body)
    assert s == 401 and b["error"]["code"] == "unauthenticated" and b["error"]["field"] is None


def test_SPEC_001_AC4_health(srv):
    s, b, r = call(srv, "GET", "/health")
    assert s == 200 and b == {"status": "ok"} and r.getheader("Content-Type").startswith("application/json")
    assert call(srv, "GET", "/health", "bogus")[:2] == (200, {"status": "ok"})


def test_SPEC_001_AC4_query_string(srv):
    assert call(srv, "GET", "/expenses?x=1", "u-a")[0] == 200
    assert call(srv, "GET", "/expenses?x=1")[0] == 401


def test_SPEC_001_AC5_isolation_and_order(srv):
    ids = {"u-a": [], "u-b": []}
    for i in range(6):
        u = "u-a" if i % 2 else "u-b"
        ids[u].append(call(srv, "POST", "/expenses", u, w(description="d%d" % i))[1]["id"])
    for u in ids:
        items = call(srv, "GET", "/expenses", u)[1]["items"]
        got = [e["id"] for e in items]
        assert got == sorted(got) and all(e["submitter_id"] == u for e in items)
        assert set(ids[u]) <= set(got)
    assert not (set(e["id"] for e in call(srv, "GET", "/expenses", "u-a")[1]["items"]) &
                set(e["id"] for e in call(srv, "GET", "/expenses", "u-b")[1]["items"]))


def test_SPEC_001_AC5_empty_list(tmp_path):
    p, port = start(tmp_path, tmp_path / "e.db")
    try:
        s, b, _ = call(port, "GET", "/expenses", "u-c")
        assert s == 200 and b == {"items": []}
    finally:
        p.terminate(); p.wait(10)


@pytest.mark.parametrize("bad", ["abc", "0", "07", "1.0", "-1", "+1", "1e0", "", "%31", "99999999999999999999999",
                                 "9223372036854775808", "9223372036854775807", "1/", "%D9%A3", "%201"])
def test_SPEC_001_AC6_bad_ids(srv, bad):
    s, b, _ = call(srv, "GET", "/expenses/" + bad, "u-a")
    assert s == 404 and b["error"]["code"] == "not_found" and b["error"]["field"] is None


def test_SPEC_001_AC6_visibility(srv):
    _, e, _ = call(srv, "POST", "/expenses", "u-a", w())
    i = e["id"]
    assert call(srv, "GET", "/expenses/%d" % i, "u-a")[:2] == (200, e)
    s, b, _ = call(srv, "GET", "/expenses/%d" % i, "u-b")
    s2, b2, _ = call(srv, "GET", "/expenses/9999999", "u-b")
    assert s == 404 and b["error"]["code"] == "not_found"
    assert (s, b["error"]["code"], b["error"]["field"]) == (s2, b2["error"]["code"], b2["error"]["field"])


def test_SPEC_001_AC7_audit(srv):
    _, e, _ = call(srv, "POST", "/expenses", "u-a", w())
    s, b, _ = call(srv, "GET", "/expenses/%d/audit" % e["id"], "u-a")
    assert s == 200 and len(b["items"]) == 1
    ev = b["items"][0]
    assert {k: ev[k] for k in ev if k != "at"} == {"seq": 1, "event": "submitted", "actor_id": "u-a", "from_status": None, "to_status": "pending", "assigned_to": None, "reason": None}  # SPEC-002 D7 fields
    assert set(ev) == {"seq", "event", "actor_id", "from_status", "to_status", "at", "assigned_to", "reason"} and TS.match(ev["at"])
    call(srv, "GET", "/expenses/%d" % e["id"], "u-a")
    assert call(srv, "GET", "/expenses/%d/audit" % e["id"], "u-a")[1] == b
    assert call(srv, "GET", "/expenses/%d/audit" % e["id"], "u-b")[0] == 404
    assert call(srv, "GET", "/expenses/9999999/audit", "u-a")[0] == 404
    assert call(srv, "GET", "/expenses/07/audit", "u-a")[0] == 404


def test_SPEC_001_AC7_failed_submission_no_event(srv):
    _, e, _ = call(srv, "POST", "/expenses", "u-a", w())
    call(srv, "POST", "/expenses", "u-a", w(amount="0.00"))
    _, e2, _ = call(srv, "POST", "/expenses", "u-a", w())
    assert e2["id"] > e["id"]
    assert len(call(srv, "GET", "/expenses/%d/audit" % e2["id"], "u-a")[1]["items"]) == 1


def test_SPEC_001_AC1_persistence_across_restart(tmp_path):
    p, port = start(tmp_path, tmp_path / "p.db")
    try:
        _, e, _ = call(port, "POST", "/expenses", "u-a", w())
    finally:
        p.terminate(); p.wait(10)
    p, port = start(tmp_path, tmp_path / "p.db")
    try:
        assert call(port, "GET", "/expenses/%d" % e["id"], "u-a")[1] == e
        assert len(call(port, "GET", "/expenses/%d/audit" % e["id"], "u-a")[1]["items"]) == 1
        _, e2, _ = call(port, "POST", "/expenses", "u-a", w())
        assert e2["id"] > e["id"]
    finally:
        p.terminate(); p.wait(10)
