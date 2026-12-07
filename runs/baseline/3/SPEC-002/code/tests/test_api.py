import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.core import amount_usd, is_money  # noqa: E402

FX = json.loads((ROOT / "seed/org.json").read_text())["fx_to_usd"]
GOOD = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train"}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start(db, port):
    proc = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db", str(db),
                             "--seed", "seed/org.json"], cwd=ROOT)
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/health" % port)
            return proc
        except Exception:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("service did not start")


class Client:
    def __init__(self, port):
        self.base = "http://127.0.0.1:%d" % port

    def call(self, method, path, user="u-emp-01", body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if user is not None:
            req.add_header("X-User-Id", user)
        try:
            r = urllib.request.urlopen(req)
        except urllib.error.HTTPError as e:
            r = e
        return r.status, json.loads(r.read())


@pytest.fixture(scope="module")
def c(tmp_path_factory):
    db = tmp_path_factory.mktemp("d") / "t.db"
    port = free_port()
    proc = start(db, port)
    yield Client(port)
    proc.kill()
    proc.wait()


def test_money_unit():
    for ok in ("0.01", "999999999.99", "0.00"):
        assert is_money(ok)
    for bad in ("-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00",
                "12.50\n", 12.5, None):
        assert not is_money(bad)
    assert amount_usd("925.93", "EUR", FX) == "1000.00"
    assert amount_usd("10.05", "INR", FX) == "0.12"
    assert amount_usd("0.04", "INR", FX) == "0.00"
    assert amount_usd("0.05", "INR", FX) == "0.00"
    assert amount_usd("0.50", "INR", FX) == "0.01"


def test_health_no_header(c):
    assert c.call("GET", "/health", user=None) == (200, {"status": "ok"})


def test_create_and_read(c):
    s, b = c.call("POST", "/expenses", body=GOOD)
    assert s == 201
    assert b["amount_usd"] == "1000.00" and b["status"] == "pending"
    assert b["submitter_id"] == "u-emp-01" and b["description"] == "Train"
    assert c.call("GET", "/expenses/%d" % b["id"]) == (200, b)
    extra = dict(GOOD, amount="10.05", currency="INR", unknown=1)
    s2, b2 = c.call("POST", "/expenses", body=extra)
    assert s2 == 201 and b2["id"] > b["id"] and b2["amount_usd"] == "0.12"
    s, a = c.call("GET", "/expenses/%d/audit" % b["id"])
    assert s == 200 and len(a["items"]) == 1
    e = a["items"][0]
    assert (e["seq"], e["event"], e["actor_id"], e["from_status"], e["to_status"]) == (
        1, "submitted", "u-emp-01", None, "pending")
    assert e["at"].endswith("Z")


@pytest.mark.parametrize("amt", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2",
                                 "1000000000.00", 12.5, None, "12.50\n"])
def test_bad_amount(c, amt):
    s, b = c.call("POST", "/expenses", body=dict(GOOD, amount=amt))
    assert s == 422 and b["error"]["code"] == "validation_error" and b["error"]["field"] == "amount"


def test_valid_edges(c):
    assert c.call("POST", "/expenses", user="u-emp-02", body=dict(GOOD, amount="0.01"))[0] == 201
    assert c.call("POST", "/expenses", user="u-emp-02", body=dict(GOOD, amount="999999999.99"))[0] == 201
    assert c.call("POST", "/expenses", user="u-emp-02", body=dict(GOOD, description="é" * 500))[0] == 201


@pytest.mark.parametrize("field,val", [("currency", "usd"), ("currency", "JPY"), ("currency", ""),
                                       ("category", "Travel"), ("category", "food"),
                                       ("description", ""), ("description", "   "),
                                       ("description", "a" * 501), ("description", 5)])
def test_bad_fields(c, field, val):
    s, b = c.call("POST", "/expenses", body=dict(GOOD, **{field: val}))
    assert s == 422 and b["error"]["field"] == field


def test_missing_fields_and_order(c):
    for f in ("amount", "currency", "category", "description"):
        body = dict(GOOD)
        del body[f]
        assert c.call("POST", "/expenses", body=body)[1]["error"]["field"] == f
    s, b = c.call("POST", "/expenses", body=dict(GOOD, category="x", description=""))
    assert b["error"]["field"] == "category"


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"not json"])
def test_non_object(c, raw):
    s, b = c.call("POST", "/expenses", raw=raw)
    assert s == 422 and b["error"]["field"] is None


def test_failed_stores_nothing(c):
    c.call("POST", "/expenses", user="u-emp-03", body=dict(GOOD, amount="0.00"))
    assert c.call("GET", "/expenses", user="u-emp-03")[1] == {"items": []}


@pytest.mark.parametrize("user", [None, "", "U-EMP-01", "nobody", "u-emp-01x"])
def test_unauth(c, user):
    for m, p, body in [("POST", "/expenses", {"amount": "bad"}), ("GET", "/expenses", None),
                       ("GET", "/expenses/1", None), ("GET", "/expenses/999/audit", None)]:
        s, b = c.call(m, p, user=user, body=body)
        assert s == 401 and b["error"]["code"] == "unauthenticated" and b["error"]["field"] is None


def test_isolation_and_ids(c):
    s, b = c.call("POST", "/expenses", user="u-emp-04", body=GOOD)
    i = b["id"]
    assert c.call("GET", "/expenses/%d" % i, user="u-emp-05")[0] == 404
    assert c.call("GET", "/expenses/%d/audit" % i, user="u-emp-05")[0] == 404
    items = c.call("GET", "/expenses", user="u-emp-04")[1]["items"]
    ids = [x["id"] for x in items]
    assert ids == sorted(ids) and i in ids
    assert all(x["submitter_id"] == "u-emp-04" for x in items)
    for bad in ("abc", "0", "0%d" % i, "%d.0" % i, "99999"):
        s, e = c.call("GET", "/expenses/" + bad, user="u-emp-04")
        assert s == 404 and e["error"]["code"] == "not_found"
        assert c.call("GET", "/expenses/%s/audit" % bad, user="u-emp-04")[0] == 404
    assert c.call("GET", "/expenses", user="u-mgr-fin")[1] == {"items": []}


def test_restart_persists(tmp_path):
    db, port = tmp_path / "r.db", free_port()
    p = start(db, port)
    try:
        _, b = Client(port).call("POST", "/expenses", body=GOOD)
    finally:
        p.kill()
        p.wait()
    p = start(db, port)
    try:
        c = Client(port)
        assert c.call("GET", "/expenses/%d" % b["id"]) == (200, b)
        assert len(c.call("GET", "/expenses/%d/audit" % b["id"])[1]["items"]) == 1
        assert c.call("POST", "/expenses", body=GOOD)[1]["id"] > b["id"]
    finally:
        p.kill()
        p.wait()
