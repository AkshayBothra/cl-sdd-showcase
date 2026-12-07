"""Adversarial tests for SPEC-001 (white-box). Own seed is written to tmp."""
import http.client, json, os, socket, subprocess, sys, time
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 4))
SEED = {"users": [{"id": "u-emp-01", "name": "A"}, {"id": "u-emp-02", "name": "B"}],
        "fx_to_usd": {"USD": "1.0000", "EUR": "1.0800", "GBP": "1.2700", "INR": "0.0120"}}
OK = {"amount": "10.00", "currency": "USD", "category": "meals", "description": "x"}


def call(port, method, path, user=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {}
    if user is not None:
        h["X-User-Id"] = user
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(body).encode()
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    return r.status, (json.loads(data) if data else None)


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    d = tmp_path_factory.mktemp("adv")
    (d / "seed.json").write_text(json.dumps(SEED))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db",
                          str(d / "a.db"), "--seed", str(d / "seed.json")], cwd=ROOT,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            if call(port, "GET", "/health")[0] == 200:
                break
        except OSError:
            time.sleep(0.1)
    yield port
    p.terminate()
    p.wait(timeout=10)


@pytest.mark.parametrize("path", ["/expenses/99999999999999999999",
                                  "/expenses/9223372036854775808/audit",
                                  "/expenses/" + "9" * 5000])
def test_SPEC_001_AC6_huge_id_is_404(svc, path):
    """SPEC-001-AC6/AC7: an id that does not exist (huge) must be 404 not_found."""
    st, b = call(svc, "GET", path, "u-emp-01")
    assert st == 404 and b["error"]["code"] == "not_found"


@pytest.mark.parametrize("path", ["/expenses/1.0", "/expenses/-1", "/expenses/%31",
                                  "/expenses/%EF%BC%91", "/expenses/%201", "/expenses/abc/audit"])
def test_SPEC_001_AC6_malformed_ids(svc, path):
    """SPEC-001-AC6: malformed ids are 404."""
    call(svc, "POST", "/expenses", "u-emp-01", OK)
    assert call(svc, "GET", path, "u-emp-01")[0] == 404


@pytest.mark.parametrize("user", [None, "", "U-EMP-01", "nobody"])
@pytest.mark.parametrize("m,p", [("POST", "/expenses"), ("GET", "/expenses"),
                                 ("GET", "/expenses/1"), ("GET", "/expenses/1/audit"),
                                 ("GET", "/expenses/zzz")])
def test_SPEC_001_AC4_auth_first(svc, user, m, p):
    """SPEC-001-AC4: bad identity -> 401 even with invalid body / missing expense."""
    st, b = call(svc, m, p, user, {"amount": 5} if m == "POST" else None)
    assert st == 401 and b["error"]["code"] == "unauthenticated" and b["error"]["field"] is None


def test_SPEC_001_AC4_health_ignores_header(svc):
    """SPEC-001-AC4: health works with or without a bogus header."""
    assert call(svc, "GET", "/health") == (200, {"status": "ok"})
    assert call(svc, "GET", "/health", "bogus") == (200, {"status": "ok"})


def test_SPEC_001_AC4_whitespace_identity(svc):
    """SPEC-001-AC4: surrounding spaces in X-User-Id -> 401 (raw sockets)."""
    for val in ("u-emp-01 ", "  u-emp-01", "   u-emp-01 "):
        with socket.create_connection(("127.0.0.1", svc), timeout=5) as s:
            s.sendall(("GET /expenses HTTP/1.1\r\nHost: x\r\nX-User-Id:" + " " + val
                       + "\r\nConnection: close\r\n\r\n").encode())
            data = b""
            while True:
                c = s.recv(4096)
                if not c:
                    break
                data += c
        assert data.startswith(b"HTTP/1.1 401"), (val, data[:60])


@pytest.mark.parametrize("amt", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00",
                                 "1e2", "1000000000.00", 12.5, None, "12.50\n", ".50",
                                 "1.00 ", "+1.00", "0,01"])
def test_SPEC_001_AC2_bad_amounts(svc, amt):
    """SPEC-001-AC2: invalid amounts -> 422 field amount; list unchanged."""
    before = call(svc, "GET", "/expenses", "u-emp-01")[1]
    st, b = call(svc, "POST", "/expenses", "u-emp-01", {**OK, "amount": amt})
    assert st == 422 and b["error"]["field"] == "amount" and b["error"]["code"] == "validation_error"
    assert call(svc, "GET", "/expenses", "u-emp-01")[1] == before


def test_SPEC_001_AC2_missing_amount(svc):
    """SPEC-001-AC2: missing amount."""
    body = dict(OK)
    del body["amount"]
    assert call(svc, "POST", "/expenses", "u-emp-01", body)[1]["error"]["field"] == "amount"


@pytest.mark.parametrize("amt,usd", [("0.01", "0.01"), ("999999999.99", "999999999.99")])
def test_SPEC_001_AC1_boundaries(svc, amt, usd):
    """SPEC-001-AC1: boundary valid amounts."""
    st, b = call(svc, "POST", "/expenses", "u-emp-01", {**OK, "amount": amt})
    assert st == 201 and b["amount"] == amt and b["amount_usd"] == usd


@pytest.mark.parametrize("amt,cur,usd", [("925.93", "EUR", "1000.00"), ("10.05", "INR", "0.12"),
                                         ("0.04", "INR", "0.00"), ("0.50", "INR", "0.01"),
                                         ("999999999.99", "GBP", "1269999999.99")])
def test_SPEC_001_AC1_conversion(svc, amt, cur, usd):
    """SPEC-001-AC1: ROUND_HALF_UP conversion (0.50 INR = 0.006 -> 0.01)."""
    st, b = call(svc, "POST", "/expenses", "u-emp-01", {**OK, "amount": amt, "currency": cur})
    assert st == 201 and b["amount_usd"] == usd


def test_SPEC_001_AC1_ids_increase_and_exact_fields(svc):
    """SPEC-001-AC1: ids strictly increase; text stored exactly."""
    d = "  é  中\n\"q\" \U0001F600 "
    a = call(svc, "POST", "/expenses", "u-emp-01", {**OK, "description": d, "extra": 1})[1]
    b = call(svc, "POST", "/expenses", "u-emp-02", OK)[1]
    assert a["description"] == d and a["status"] == "pending" and a["submitter_id"] == "u-emp-01"
    assert b["id"] > a["id"] and b["submitter_id"] == "u-emp-02"
    assert call(svc, "GET", f"/expenses/{a['id']}", "u-emp-01")[1] == a


@pytest.mark.parametrize("field,val", [("currency", "usd"), ("currency", "JPY"), ("currency", ""),
                                       ("currency", None), ("currency", 5), ("category", "Travel"),
                                       ("category", "food"), ("category", ["travel"]),
                                       ("description", ""), ("description", "   "),
                                       ("description", "  \n"), ("description", "a" * 501),
                                       ("description", "é" * 501), ("description", 5),
                                       ("description", None)])
def test_SPEC_001_AC3_bad_fields(svc, field, val):
    """SPEC-001-AC3: each bad field is named."""
    st, b = call(svc, "POST", "/expenses", "u-emp-01", {**OK, field: val})
    assert st == 422 and b["error"]["field"] == field


@pytest.mark.parametrize("d", ["a" * 500, "é" * 500, "\U0001F600" * 500])
def test_SPEC_001_AC3_500_valid(svc, d):
    """SPEC-001-AC3: exactly 500 code points valid."""
    assert call(svc, "POST", "/expenses", "u-emp-01", {**OK, "description": d})[0] == 201


def test_SPEC_001_AC3_order(svc):
    """SPEC-001-AC3: first invalid field in order."""
    bad = {"amount": "x", "currency": "x", "category": "x", "description": ""}
    assert call(svc, "POST", "/expenses", "u-emp-01", bad)[1]["error"]["field"] == "amount"
    bad["amount"] = "1.00"
    assert call(svc, "POST", "/expenses", "u-emp-01", bad)[1]["error"]["field"] == "currency"
    bad["currency"] = "USD"
    assert call(svc, "POST", "/expenses", "u-emp-01", bad)[1]["error"]["field"] == "category"
    bad["category"] = "meals"
    assert call(svc, "POST", "/expenses", "u-emp-01", bad)[1]["error"]["field"] == "description"


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"not json", b"", b"null", b"5", b"\xff\xfe",
                                 b"[" * 100000])
def test_SPEC_001_AC3_non_object(svc, raw):
    """SPEC-001-AC3: non-object/non-JSON body -> 422 field null."""
    st, b = call(svc, "POST", "/expenses", "u-emp-01", raw)
    assert st == 422 and b["error"]["field"] is None


def test_SPEC_001_AC3_nothing_stored(svc):
    """SPEC-001-AC3: failed post stores nothing."""
    n = len(call(svc, "GET", "/expenses", "u-emp-02")[1]["items"])
    call(svc, "POST", "/expenses", "u-emp-02", {**OK, "category": "x"})
    assert len(call(svc, "GET", "/expenses", "u-emp-02")[1]["items"]) == n


def test_SPEC_001_AC5_isolation_and_order(svc):
    """SPEC-001-AC5: only own, ascending."""
    for u in ("u-emp-01", "u-emp-02", "u-emp-01"):
        call(svc, "POST", "/expenses", u, OK)
    for u in ("u-emp-01", "u-emp-02"):
        items = call(svc, "GET", "/expenses", u)[1]["items"]
        ids = [i["id"] for i in items]
        assert ids == sorted(ids) and {i["submitter_id"] for i in items} == {u}


def test_SPEC_001_AC6_cross_user_404_identical(svc):
    """SPEC-001-AC6/AC7: other user's expense is indistinguishable from missing."""
    e = call(svc, "POST", "/expenses", "u-emp-01", OK)[1]
    for suffix in ("", "/audit"):
        other = call(svc, "GET", f"/expenses/{e['id']}{suffix}", "u-emp-02")
        missing = call(svc, "GET", f"/expenses/{e['id'] + 100000}{suffix}", "u-emp-02")
        assert other[0] == 404 and other[1]["error"]["code"] == "not_found"
        assert other[1]["error"]["message"] == missing[1]["error"]["message"]


def test_SPEC_001_AC7_audit_shape(svc):
    """SPEC-001-AC7: exactly one submitted event; failed post adds none."""
    e = call(svc, "POST", "/expenses", "u-emp-01", OK)[1]
    call(svc, "POST", "/expenses", "u-emp-01", {})
    st, b = call(svc, "GET", f"/expenses/{e['id']}/audit", "u-emp-01")
    assert st == 200 and len(b["items"]) == 1
    ev = b["items"][0]
    assert {k: ev[k] for k in ("seq", "event", "actor_id", "from_status", "to_status")} == {
        "seq": 1, "event": "submitted", "actor_id": "u-emp-01", "from_status": None,
        "to_status": "pending"}
    assert ev["at"].endswith("Z")
    call(svc, "GET", f"/expenses/{e['id']}", "u-emp-01")
    assert len(call(svc, "GET", f"/expenses/{e['id']}/audit", "u-emp-01")[1]["items"]) == 1
