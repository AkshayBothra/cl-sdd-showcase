import http.client, json, re, socket, subprocess, sys, time, pathlib
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SEED = {"users": [{"id": "u-a", "name": "A"}, {"id": "u-b", "name": "B"}, {"id": "u-c", "name": "C"}, {"id": "u-d", "name": "D"}],
        "fx_to_usd": {"USD": "1.0000", "EUR": "1.0800", "GBP": "1.2700", "INR": "0.0120"}}
GOOD = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train"}


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    d = tmp_path_factory.mktemp("v")
    (d / "seed.json").write_text(json.dumps(SEED))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db", str(d / "db"),
                          "--seed", str(d / "seed.json")], cwd=ROOT)
    for _ in range(100):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port)
            c.request("GET", "/health")
            if c.getresponse().status == 200:
                break
        except OSError:
            time.sleep(0.1)
    yield port
    p.terminate()
    p.wait(10)


def call(port, method, path, user=None, raw=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {}
    if user is not None:
        h["X-User-Id"] = user
    if body is not None:
        raw = json.dumps(body).encode()
    c.request(method, path, body=raw, headers=h)
    r = c.getresponse()
    t = r.read()
    return r.status, json.loads(t)


def mk(**over):
    b = dict(GOOD)
    b.update(over)
    return {k: v for k, v in b.items() if v is not ...}


def post(port, user, **over):
    return call(port, "POST", "/expenses", user, body=mk(**over))


def test_SPEC_001_AC1_rounding_inr_small(svc):
    s, r = post(svc, "u-a", amount="0.04", currency="INR")
    assert s == 201 and r["amount_usd"] == "0.00"


def test_SPEC_001_AC1_half_up_tie(svc):
    # 0.50 GBP * 1.2700 = 0.6350 -> 0.64 (half up)
    s, r = post(svc, "u-a", amount="0.50", currency="GBP")
    assert r["amount_usd"] == "0.64"


def test_SPEC_001_AC1_max_amount(svc):
    s, r = post(svc, "u-a", amount="999999999.99", currency="GBP")
    assert s == 201 and r["amount_usd"] == "1269999999.99"


def test_SPEC_001_AC1_spec_examples(svc):
    assert post(svc, "u-a")[1]["amount_usd"] == "1000.00"
    assert post(svc, "u-a", amount="10.05", currency="INR")[1]["amount_usd"] == "0.12"
    assert post(svc, "u-a", amount="0.01")[1]["status"] == "pending"


def test_SPEC_001_AC1_ids_increase_description_exact(svc):
    d = "  \u00e9 \u65e5\u672c \t x  "
    a = post(svc, "u-a", description=d)[1]
    b = post(svc, "u-b")[1]
    assert a["description"] == d and b["id"] > a["id"]
    assert post(svc, "u-a", description="\u00fc" * 500)[0] == 201
    assert post(svc, "u-a", description="\u00fc" * 501)[0] == 422


@pytest.mark.parametrize("amt", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2",
                                 "1000000000.00", 12.5, None, "12.50\n", "\uff11.\uff10\uff10",
                                 "1.00 ", True, [], "+1.00", ".50"])
def test_SPEC_001_AC2_bad_amounts(svc, amt):
    before = call(svc, "GET", "/expenses", "u-c")[1]
    s, r = post(svc, "u-c", amount=amt)
    assert s == 422 and r["error"]["code"] == "validation_error" and r["error"]["field"] == "amount"
    assert isinstance(r["error"]["message"], str)
    assert call(svc, "GET", "/expenses", "u-c")[1] == before


def test_SPEC_001_AC2_missing_amount(svc):
    assert post(svc, "u-c", amount=...)[1]["error"]["field"] == "amount"


@pytest.mark.parametrize("over,field", [
    ({"currency": "usd"}, "currency"), ({"currency": "JPY"}, "currency"), ({"currency": ""}, "currency"),
    ({"currency": ...}, "currency"), ({"currency": 1}, "currency"), ({"currency": ["USD"]}, "currency"),
    ({"category": "Travel"}, "category"), ({"category": "food"}, "category"), ({"category": ...}, "category"),
    ({"category": None}, "category"),
    ({"description": ""}, "description"), ({"description": "   "}, "description"),
    ({"description": "\u2003\n\t"}, "description"), ({"description": "a" * 501}, "description"),
    ({"description": 5}, "description"), ({"description": ...}, "description"),
    ({"description": "\ud800"}, "description"),
    ({"currency": "x", "category": "x", "description": ""}, "currency"),
    ({"category": "x", "description": ""}, "category"),
    ({"amount": "x", "currency": "x"}, "amount"),
])
def test_SPEC_001_AC3_field_validation(svc, over, field):
    before = call(svc, "GET", "/expenses", "u-c")[1]
    s, r = call(svc, "POST", "/expenses", "u-c", raw=json.dumps(mk(**over)).encode())
    assert s == 422 and r["error"]["field"] == field
    assert call(svc, "GET", "/expenses", "u-c")[1] == before


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"not json", b"", b"null", b"123", b"{", b"\xff\xfe",
                                 b"[" * 100000])
def test_SPEC_001_AC3_non_object(svc, raw):
    s, r = call(svc, "POST", "/expenses", "u-c", raw=raw)
    assert s == 422 and r["error"]["field"] is None and r["error"]["code"] == "validation_error"


def test_SPEC_001_AC3_extra_fields_ignored(svc):
    assert post(svc, "u-c", foo=1, id=99, status="approved")[1]["status"] == "pending"


@pytest.mark.parametrize("hdr", [None, "", "U-A", "u-a ", " u-a", "u-x", "u-a,u-b", "u-a\t"])
def test_SPEC_001_AC4_identity(svc, hdr):
    for m, p in [("POST", "/expenses"), ("GET", "/expenses"), ("GET", "/expenses/1"),
                 ("GET", "/expenses/1/audit"), ("GET", "/expenses/999999"), ("GET", "/expenses/abc/audit")]:
        try:
            s, r = call(svc, m, p, hdr, raw=b"garbage" if m == "POST" else None)
        except ValueError:
            pytest.skip("client refuses header value")
        assert s == 401 and r["error"]["code"] == "unauthenticated" and r["error"]["field"] is None, (m, p, hdr)


def test_SPEC_001_AC4_raw_space_header(svc):
    for v in (b" u-a ", b"u-a "):
        s = socket.create_connection(("127.0.0.1", svc))
        s.sendall(b"GET /expenses HTTP/1.1\r\nHost: x\r\nX-User-Id:  " + v + b"\r\nConnection: close\r\n\r\n")
        data = b""
        while True:
            x = s.recv(4096)
            if not x:
                break
            data += x
        assert data.split(b" ")[1] == b"401", data


def test_SPEC_001_AC4_health(svc):
    assert call(svc, "GET", "/health") == (200, {"status": "ok"})
    assert call(svc, "GET", "/health", "garbage") == (200, {"status": "ok"})


def test_SPEC_001_AC5_list_isolation_and_order(svc):
    ids = [post(svc, "u-b", description="d%d" % i)[1]["id"] for i in range(3)]
    post(svc, "u-a")
    items = call(svc, "GET", "/expenses", "u-b")[1]["items"]
    assert all(i["submitter_id"] == "u-b" for i in items)
    got = [i["id"] for i in items]
    assert got == sorted(got) and set(ids) <= set(got)


def test_SPEC_001_AC5_empty(svc):
    s, r = call(svc, "GET", "/expenses", "u-d")
    assert s == 200 and r == {"items": []}


def test_SPEC_001_AC6_get(svc):
    e = post(svc, "u-a")[1]
    assert call(svc, "GET", "/expenses/%d" % e["id"], "u-a") == (200, e)
    for u in ("u-b", "u-c"):
        s, r = call(svc, "GET", "/expenses/%d" % e["id"], u)
        assert s == 404 and r["error"]["code"] == "not_found"
    i = e["id"]
    for p in ("abc", "0", "07", "0%d" % i, "%d.0" % i, "-1", "99999999999999999999999", "%31",
              "", "%d/" % i, "+1", "1%20"):
        s, r = call(svc, "GET", "/expenses/" + p, "u-a")
        assert s == 404 and r["error"]["code"] == "not_found", p


def test_SPEC_001_AC7_audit(svc):
    e = post(svc, "u-a")[1]
    s, r = call(svc, "GET", "/expenses/%d/audit" % e["id"], "u-a")
    assert s == 200 and len(r["items"]) == 1
    ev = r["items"][0]
    assert {k: ev[k] for k in ev if k != "at"} == {"seq": 1, "event": "submitted", "actor_id": "u-a",
                                                  "from_status": None, "to_status": "pending"}
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z", ev["at"])
    assert call(svc, "GET", "/expenses/%d/audit" % e["id"], "u-a")[1] == r
    assert call(svc, "GET", "/expenses/%d/audit" % e["id"], "u-b")[0] == 404
    assert call(svc, "GET", "/expenses/999999/audit", "u-a")[0] == 404


def test_SPEC_001_AC7_failed_submission_no_event(svc):
    n = len(call(svc, "GET", "/expenses", "u-c")[1]["items"])
    post(svc, "u-c", amount="0.00")
    assert len(call(svc, "GET", "/expenses", "u-c")[1]["items"]) == n
