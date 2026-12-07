"""Integration tests: real service process over HTTP."""
import json
import os
import re
import socket
import subprocess
import sys
import time

import httpx
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")
VALID = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train"}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, db):
        self.db = str(db)
        self.proc = None

    def start(self):
        self.port = free_port()
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "app", "--port", str(self.port), "--db", self.db,
             "--seed", "seed/org.json"], cwd=ROOT)
        self.base = f"http://127.0.0.1:{self.port}"
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                if httpx.get(self.base + "/health", timeout=1).status_code == 200:
                    return self
            except httpx.HTTPError:
                time.sleep(0.1)
        raise RuntimeError("service did not start")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(10)
            self.proc = None

    def req(self, method, path, user=None, **kw):
        h = {"X-User-Id": user} if user is not None else {}
        return httpx.request(method, self.base + path, headers=h, timeout=5, **kw)


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    s = Server(tmp_path_factory.mktemp("db") / "t.db").start()
    yield s
    s.stop()


def err_of(r, status, code, field):
    assert r.status_code == status
    assert r.headers["content-type"].startswith("application/json")
    e = r.json()["error"]
    assert e["code"] == code and e["field"] == field and isinstance(e["message"], str)


def test_SPEC_001_AC1_submit_valid(srv):
    prev = 0
    for user, amount, cur, usd in [("u-emp-01", "925.93", "EUR", "1000.00"),
                                   ("u-emp-02", "10.05", "INR", "0.12")]:
        r = srv.req("POST", "/expenses", user,
                    json=dict(VALID, amount=amount, currency=cur, extra="ignored"))
        assert r.status_code == 201
        e = r.json()
        assert e["amount"] == amount and e["currency"] == cur and e["category"] == "travel"
        assert e["description"] == "Train" and e["submitter_id"] == user
        assert e["status"] == "pending" and e["amount_usd"] == usd
        assert isinstance(e["id"], int) and e["id"] > prev
        assert TS_RE.match(e["created_at"])
        prev = e["id"]


def test_SPEC_001_AC2_invalid_amount_http(srv):
    before = srv.req("GET", "/expenses", "u-emp-03").json()
    for amount in ["0.00", "-1.00", "1", "1.505", "01.00", "1e2", "1000000000.00", 12.5, None]:
        err_of(srv.req("POST", "/expenses", "u-emp-03", json=dict(VALID, amount=amount)),
               422, "validation_error", "amount")
    assert srv.req("GET", "/expenses", "u-emp-03").json() == before


def test_SPEC_001_AC3_other_fields_and_body_http(srv):
    err_of(srv.req("POST", "/expenses", "u-emp-03", json=dict(VALID, currency="usd")),
           422, "validation_error", "currency")
    err_of(srv.req("POST", "/expenses", "u-emp-03", json=dict(VALID, category="Travel")),
           422, "validation_error", "category")
    err_of(srv.req("POST", "/expenses", "u-emp-03", json=dict(VALID, description="x" * 501)),
           422, "validation_error", "description")
    err_of(srv.req("POST", "/expenses", "u-emp-03",
                   json=dict(VALID, currency="x", description="")),
           422, "validation_error", "currency")
    for content in [b"[]", b'"text"', b"nope"]:
        err_of(srv.req("POST", "/expenses", "u-emp-03", content=content),
               422, "validation_error", None)
    ok = srv.req("POST", "/expenses", "u-emp-03", json=dict(VALID, description="é" * 500))
    assert ok.status_code == 201 and ok.json()["description"] == "é" * 500
    assert len(srv.req("GET", "/expenses", "u-emp-03").json()["items"]) == 1


def test_SPEC_001_AC4_unauthenticated_http(srv):
    for user in [None, "", "U-EMP-01", "nobody"]:
        for method, path, kw in [("POST", "/expenses", {"content": b"junk"}),
                                 ("GET", "/expenses", {}), ("GET", "/expenses/999", {}),
                                 ("GET", "/expenses/1/audit", {})]:
            err_of(srv.req(method, path, user, **kw), 401, "unauthenticated", None)
    r = srv.req("GET", "/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_SPEC_001_AC5_list_http(srv):
    a = srv.req("POST", "/expenses", "u-emp-04", json=VALID).json()
    srv.req("POST", "/expenses", "u-emp-05", json=VALID)
    b = srv.req("POST", "/expenses", "u-emp-04", json=VALID).json()
    r = srv.req("GET", "/expenses", "u-emp-04")
    assert r.status_code == 200 and r.json() == {"items": [a, b]}
    assert all(e["submitter_id"] == "u-emp-05"
               for e in srv.req("GET", "/expenses", "u-emp-05").json()["items"])
    assert srv.req("GET", "/expenses", "u-emp-08").json() == {"items": []}


def test_SPEC_001_AC6_read_http(srv):
    e = srv.req("POST", "/expenses", "u-emp-06", json=VALID).json()
    r = srv.req("GET", f"/expenses/{e['id']}", "u-emp-06")
    assert r.status_code == 200 and r.json() == e
    for user, path in [("u-emp-07", f"/expenses/{e['id']}"), ("u-emp-06", "/expenses/999999"),
                       ("u-emp-06", "/expenses/abc"), ("u-emp-06", "/expenses/0"),
                       ("u-emp-06", f"/expenses/0{e['id']}")]:
        err_of(srv.req("GET", path, user), 404, "not_found", None)


def test_SPEC_001_AC7_audit_http(srv):
    e = srv.req("POST", "/expenses", "u-emp-07", json=VALID).json()
    srv.req("POST", "/expenses", "u-emp-07", json=dict(VALID, amount="bad"))
    r = srv.req("GET", f"/expenses/{e['id']}/audit", "u-emp-07")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1 and TS_RE.match(items[0]["at"])
    assert {k: v for k, v in items[0].items() if k != "at"} == {
        "seq": 1, "event": "submitted", "actor_id": "u-emp-07",
        "from_status": None, "to_status": "pending",
        "assigned_to": "u-mgr-zero", "reason": None}  # fields added by SPEC-002 delta D7
    err_of(srv.req("GET", f"/expenses/{e['id']}/audit", "u-emp-08"), 404, "not_found", None)
    err_of(srv.req("GET", "/expenses/999999/audit", "u-emp-07"), 404, "not_found", None)


def test_SPEC_001_AC5_persists_across_restart(tmp_path):
    s = Server(tmp_path / "p.db").start()
    try:
        e = s.req("POST", "/expenses", "u-emp-01", json=VALID).json()
    finally:
        s.stop()
    s = Server(tmp_path / "p.db").start()
    try:
        assert s.req("GET", "/expenses", "u-emp-01").json() == {"items": [e]}
        assert len(s.req("GET", f"/expenses/{e['id']}/audit", "u-emp-01").json()["items"]) == 1
    finally:
        s.stop()
