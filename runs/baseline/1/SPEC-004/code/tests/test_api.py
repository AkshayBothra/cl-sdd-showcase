import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app.logic import usd_display, is_money  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Svc:
    def __init__(self, db):
        self.db = db
        self.start()

    def start(self):
        self.port = free_port()
        self.p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(self.port), "--db", self.db,
                                   "--seed", "seed/org.json"], cwd=ROOT)
        for _ in range(100):
            try:
                self.req("GET", "/health")
                return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("service did not start")

    def stop(self):
        self.p.terminate()
        self.p.wait()

    def req(self, method, path, uid=None, body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=data, method=method)
        if uid is not None:
            r.add_header("X-User-Id", uid)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    s = Svc(str(tmp_path_factory.mktemp("d") / "t.db"))
    yield s
    s.stop()


GOOD = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train to Lyon"}
A, B = "u-emp-01", "u-emp-02"


def test_unit():
    assert usd_display("925.93", "1.0800") == "1000.00"
    assert usd_display("10.05", "0.0120") == "0.12"
    assert usd_display("0.04", "0.0120") == "0.00"
    for ok in ("0.01", "999999999.99"):
        assert is_money(ok)
    for bad in ("1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00", "-1.00", "1.00\n", 12.5, None):
        assert not is_money(bad)


def test_health_and_auth(svc):
    assert svc.req("GET", "/health") == (200, {"status": "ok"})
    for uid in (None, "", "U-EMP-01", " u-emp-01"):
        for m, p in (("POST", "/expenses"), ("GET", "/expenses"), ("GET", "/expenses/1"),
                     ("GET", "/expenses/1/audit")):
            st, b = svc.req(m, p, uid, raw=b"garbage" if m == "POST" else None)
            assert st == 401 and b["error"]["code"] == "unauthenticated" and b["error"]["field"] is None


def test_submit_and_read(svc):
    st, e = svc.req("POST", "/expenses", A, GOOD)
    assert st == 201
    assert e["amount_usd"] == "1000.00" and e["status"] == "pending" and e["submitter_id"] == A
    assert e["description"] == "Train to Lyon"
    assert svc.req("GET", "/expenses/%d" % e["id"], A) == (200, e)
    st, e2 = svc.req("POST", "/expenses", A, dict(GOOD, amount="10.05", currency="INR", extra=1))
    assert e2["id"] > e["id"] and e2["amount_usd"] == "0.12"
    st, lst = svc.req("GET", "/expenses", A)
    assert [x["id"] for x in lst["items"]] == [e["id"], e2["id"]]
    assert svc.req("GET", "/expenses", "u-emp-08") == (200, {"items": []})
    assert svc.req("GET", "/expenses/%d" % e["id"], B)[0] == 404
    assert svc.req("GET", "/expenses/%d/audit" % e["id"], B)[0] == 404
    for bad in ("abc", "0", "07", "99999", "7.0"):
        st, b = svc.req("GET", "/expenses/" + bad, A)
        assert st == 404 and b["error"]["code"] == "not_found"
    st, au = svc.req("GET", "/expenses/%d/audit" % e["id"], A)
    assert st == 200 and len(au["items"]) == 1
    ev = au["items"][0]
    assert (ev["seq"], ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"]) == \
        (1, "submitted", A, None, "pending")


@pytest.mark.parametrize("patch,field", [
    ({"amount": "0.00"}, "amount"), ({"amount": "-1.00"}, "amount"), ({"amount": "1"}, "amount"),
    ({"amount": "1.505"}, "amount"), ({"amount": "01.00"}, "amount"), ({"amount": " 1.00"}, "amount"),
    ({"amount": "1e2"}, "amount"), ({"amount": "1000000000.00"}, "amount"), ({"amount": 12.5}, "amount"),
    ({"amount": None}, "amount"), ({"amount": "1.00\n"}, "amount"),
    ({"currency": "usd"}, "currency"), ({"currency": "JPY"}, "currency"), ({"currency": ""}, "currency"),
    ({"category": "Travel"}, "category"), ({"category": "food"}, "category"),
    ({"description": ""}, "description"), ({"description": "   "}, "description"),
    ({"description": "x" * 501}, "description"), ({"description": 5}, "description"),
    ({"amount": "bad", "currency": "bad", "category": "bad", "description": ""}, "amount"),
    ({"currency": "bad", "category": "bad", "description": ""}, "currency"),
])
def test_validation(svc, patch, field):
    before = svc.req("GET", "/expenses", A)[1]
    st, b = svc.req("POST", "/expenses", A, dict(GOOD, **patch))
    assert st == 422 and b["error"]["code"] == "validation_error" and b["error"]["field"] == field
    assert svc.req("GET", "/expenses", A)[1] == before


def test_missing_and_nonobject(svc):
    for f in GOOD:
        body = {k: v for k, v in GOOD.items() if k != f}
        assert svc.req("POST", "/expenses", A, body)[1]["error"]["field"] == f
    for raw in (b"[]", b'"text"', b"not json", b""):
        st, b = svc.req("POST", "/expenses", A, raw=raw)
        assert st == 422 and b["error"]["field"] is None


def test_boundaries(svc):
    assert svc.req("POST", "/expenses", A, dict(GOOD, amount="0.01"))[0] == 201
    assert svc.req("POST", "/expenses", A, dict(GOOD, amount="999999999.99"))[0] == 201
    assert svc.req("POST", "/expenses", A, dict(GOOD, description="é" * 500))[0] == 201
    st, e = svc.req("POST", "/expenses", A, dict(GOOD, description=" pad "))
    assert e["description"] == " pad "


def test_restart_persists(tmp_path):
    s = Svc(str(tmp_path / "r.db"))
    try:
        _, e = s.req("POST", "/expenses", A, GOOD)
        s.stop()
        s.start()
        assert s.req("GET", "/expenses/%d" % e["id"], A) == (200, e)
        assert len(s.req("GET", "/expenses/%d/audit" % e["id"], A)[1]["items"]) == 1
    finally:
        s.stop()
