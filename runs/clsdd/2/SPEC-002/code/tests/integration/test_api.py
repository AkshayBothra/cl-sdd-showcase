import http.client
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z$")
GOOD = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train to Lyon"}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Svc:
    def __init__(self, db):
        self.db = db
        self.proc = None

    def start(self):
        self.port = free_port()
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "app", "--port", str(self.port), "--db", str(self.db),
             "--seed", "seed/org.json"],
            cwd=ROOT,
        )
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                if self.call("GET", "/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("service did not start")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(10)
            self.proc = None

    def call(self, method, path, user=None, body=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        if user is not None:
            headers["X-User-Id"] = user
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        c.request(method, path, body=data, headers=headers)
        r = c.getresponse()
        payload = json.loads(r.read())
        c.close()
        return r.status, payload


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    s = Svc(tmp_path_factory.mktemp("db") / "t.db")
    s.start()
    yield s
    s.stop()


A, B = "u-emp-01", "u-emp-02"


def assert_err(res, status, code, field):
    st, body = res
    assert st == status
    assert body["error"]["code"] == code
    assert body["error"]["field"] == field
    assert isinstance(body["error"]["message"], str)


def test_SPEC_001_AC1_submit_valid(svc):
    st, e = svc.call("POST", "/expenses", A, GOOD)
    assert st == 201
    assert e["amount"] == "925.93" and e["currency"] == "EUR" and e["amount_usd"] == "1000.00"
    assert e["category"] == "travel" and e["description"] == "Train to Lyon"
    assert e["submitter_id"] == A and e["status"] == "pending"
    assert isinstance(e["id"], int) and TS.match(e["created_at"])
    st2, e2 = svc.call("POST", "/expenses", A, {**GOOD, "amount": "10.05", "currency": "INR", "extra": 1})
    assert st2 == 201 and e2["id"] > e["id"] and e2["amount_usd"] == "0.12"
    desc = " é " + "é" * 496 + " "  # 500 code points, whitespace kept
    st3, e3 = svc.call("POST", "/expenses", A, {**GOOD, "description": desc})
    assert st3 == 201 and e3["description"] == desc


@pytest.mark.parametrize("amount", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2",
                                    "1000000000.00", 12.5, None, "missing"])
def test_SPEC_001_AC2_invalid_amount(svc, amount):
    before = svc.call("GET", "/expenses", A)[1]
    body = {k: v for k, v in GOOD.items() if k != "amount"} if amount == "missing" else {**GOOD, "amount": amount}
    assert_err(svc.call("POST", "/expenses", A, body), 422, "validation_error", "amount")
    assert svc.call("GET", "/expenses", A)[1] == before


def test_SPEC_001_AC2_boundary_amounts_valid(svc):
    for a in ("0.01", "999999999.99"):
        assert svc.call("POST", "/expenses", B, {**GOOD, "amount": a, "currency": "USD"})[0] == 201


def test_SPEC_001_AC3_other_fields_and_body(svc):
    before = svc.call("GET", "/expenses", A)[1]
    cases = [
        ({**GOOD, "currency": "usd"}, "currency"), ({**GOOD, "currency": "JPY"}, "currency"),
        ({**GOOD, "currency": ""}, "currency"),
        ({**GOOD, "category": "Travel"}, "category"), ({**GOOD, "category": "food"}, "category"),
        ({**GOOD, "description": ""}, "description"), ({**GOOD, "description": "   "}, "description"),
        ({**GOOD, "description": "a" * 501}, "description"), ({**GOOD, "description": 5}, "description"),
        ({"amount": "x", "currency": "JPY", "category": "no", "description": ""}, "amount"),
        ({**GOOD, "currency": "JPY", "category": "no", "description": ""}, "currency"),
        ({**GOOD, "category": "no", "description": ""}, "category"),
    ]
    for body, field in cases:
        assert_err(svc.call("POST", "/expenses", A, body), 422, "validation_error", field)
    missing = {k: v for k, v in GOOD.items() if k != "description"}
    assert_err(svc.call("POST", "/expenses", A, missing), 422, "validation_error", "description")
    for raw in (b"[]", b'"text"', b"not json", b""):
        assert_err(svc.call("POST", "/expenses", A, raw=raw), 422, "validation_error", None)
    assert svc.call("GET", "/expenses", A)[1] == before


def test_SPEC_001_AC4_identity(svc):
    for user in (None, "", "U-EMP-01", "u-emp-01 ", "nobody"):
        for method, path, body in (("POST", "/expenses", {"bad": 1}), ("GET", "/expenses", None),
                                   ("GET", "/expenses/1", None), ("GET", "/expenses/999", None),
                                   ("GET", "/expenses/1/audit", None)):
            assert_err(svc.call(method, path, user, body), 401, "unauthenticated", None)
    assert svc.call("GET", "/health") == (200, {"status": "ok"})
    assert svc.call("GET", "/health", "nobody") == (200, {"status": "ok"})


def test_SPEC_001_AC5_list_own_only(svc):
    ids = {A: [], B: []}
    for u in (A, B, A):
        ids[u].append(svc.call("POST", "/expenses", u, GOOD)[1]["id"])
    for u in (A, B):
        st, body = svc.call("GET", "/expenses", u)
        got = [i["id"] for i in body["items"]]
        assert st == 200 and got == sorted(got)
        assert all(i["submitter_id"] == u for i in body["items"])
        assert set(ids[u]) <= set(got)
    assert svc.call("GET", "/expenses", "u-emp-08") == (200, {"items": []})


def test_SPEC_001_AC6_read_one(svc):
    st, e = svc.call("POST", "/expenses", A, GOOD)
    assert svc.call("GET", f"/expenses/{e['id']}", A) == (200, e)
    assert_err(svc.call("GET", f"/expenses/{e['id']}", B), 404, "not_found", None)
    for bad in ("abc", "0", "07", "9999999", "1.0", "-1", f"{e['id']}x"):
        assert_err(svc.call("GET", f"/expenses/{bad}", A), 404, "not_found", None)


def test_SPEC_001_AC6_id_beyond_int64_is_404(svc):
    for bad in ("99999999999999999999", "9223372036854775808"):
        assert_err(svc.call("GET", f"/expenses/{bad}", A), 404, "not_found", None)
        assert_err(svc.call("GET", f"/expenses/{bad}/audit", A), 404, "not_found", None)


def test_SPEC_001_AC3_lone_surrogate_description_gets_response(svc):
    before = svc.call("GET", "/expenses", A)[1]
    raw = b'{"amount":"1.00","currency":"USD","category":"other","description":"a\\ud800"}'
    assert_err(svc.call("POST", "/expenses", A, raw=raw), 422, "validation_error", "description")
    assert svc.call("GET", "/expenses", A)[1] == before


def test_SPEC_001_AC7_audit(svc):
    st, e = svc.call("POST", "/expenses", A, GOOD)
    st, body = svc.call("GET", f"/expenses/{e['id']}/audit", A)
    assert st == 200 and len(body["items"]) == 1
    ev = body["items"][0]
    # assigned_to / reason were added by SPEC-002 (delta D7); the SPEC-001 fields are unchanged.
    assert {k: v for k, v in ev.items() if k not in ("at", "assigned_to", "reason")} == {
        "seq": 1, "event": "submitted", "actor_id": A, "from_status": None, "to_status": "pending"}
    assert TS.match(ev["at"])
    svc.call("POST", "/expenses", A, {**GOOD, "amount": "0"})  # failed submit records nothing
    assert svc.call("GET", f"/expenses/{e['id']}/audit", A)[1] == body
    assert_err(svc.call("GET", f"/expenses/{e['id']}/audit", B), 404, "not_found", None)
    assert_err(svc.call("GET", "/expenses/99999/audit", A), 404, "not_found", None)
    assert_err(svc.call("GET", "/expenses/07/audit", A), 404, "not_found", None)


def test_SPEC_001_AC1_persists_across_restart(tmp_path):
    s = Svc(tmp_path / "r.db")
    s.start()
    try:
        e = s.call("POST", "/expenses", A, GOOD)[1]
    finally:
        s.stop()
    s.start()
    try:
        assert s.call("GET", f"/expenses/{e['id']}", A) == (200, e)
        assert len(s.call("GET", f"/expenses/{e['id']}/audit", A)[1]["items"]) == 1
        assert s.call("POST", "/expenses", A, GOOD)[1]["id"] > e["id"]
    finally:
        s.stop()
