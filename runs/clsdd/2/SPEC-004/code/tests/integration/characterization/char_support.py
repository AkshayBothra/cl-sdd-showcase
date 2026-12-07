"""HTTP helpers for the SPEC-003 characterization suite (talks to the service only over HTTP)."""
import http.client
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
# seed/org.json: emp-01/02/03/08 -> mgr-eng(5000) -> vp-ops(20000) -> ceo(100000, no manager)
# emp-04/05 -> mgr-fin(2500) -> vp-ops; emp-06/07 -> mgr-zero(0) -> mgr-eng
EMP1, EMP2, EMP4, EMP5, EMP6 = "u-emp-01", "u-emp-02", "u-emp-04", "u-emp-05", "u-emp-06"
MGR_ENG, MGR_FIN, MGR_ZERO, VP, CEO = "u-mgr-eng", "u-mgr-fin", "u-mgr-zero", "u-vp-ops", "u-ceo"

TS_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z$")
EXPENSE_KEYS = {"id", "submitter_id", "amount", "currency", "amount_usd", "category", "description",
                "status", "created_at", "current_approver_id", "rejection_reason",
                "approvals_required", "approvals"}  # SPEC-004 E3
EVENT_KEYS = {"seq", "event", "actor_id", "from_status", "to_status", "at", "assigned_to", "reason"}


def body(amount="100.00", currency="USD", category="other", description="d"):
    return {"amount": amount, "currency": currency, "category": category, "description": description}


class Svc:
    def __init__(self, db):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "app", "--port", str(self.port), "--db", str(db),
             "--seed", "seed/org.json"], cwd=ROOT)
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                if self.call("GET", "/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.1)
        self.stop()
        raise RuntimeError("service did not start")

    def call(self, method, path, user=None, data=None, raw=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = dict(headers or {})
        if user is not None:
            h["X-User-Id"] = user
        payload = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
        c.request(method, path, body=payload, headers=h)
        r = c.getresponse()
        text = r.read()
        ctype = r.getheader("Content-Type")
        c.close()
        return r.status, json.loads(text), ctype

    def req(self, *a, **k):
        st, b, _ = self.call(*a, **k)
        return st, b

    def submit(self, user, **kw):
        st, e = self.req("POST", "/expenses", user, body(**kw))
        assert st == 201, (st, e)
        return e

    def act(self, eid, user, action, **kw):
        return self.req("POST", f"/expenses/{eid}/{action}", user, **kw)

    def reject(self, eid, user, reason="no"):
        return self.act(eid, user, "reject", data={"reason": reason})

    def audit(self, eid, user):
        st, b = self.req("GET", f"/expenses/{eid}/audit", user)
        assert st == 200, (st, b)
        return b["items"]

    def get(self, eid, user):
        st, b = self.req("GET", f"/expenses/{eid}", user)
        assert st == 200, (st, b)
        return b

    def snap(self, eid, user):
        return self.req("GET", f"/expenses/{eid}", user), self.req("GET", f"/expenses/{eid}/audit", user)

    def stop(self):
        self.proc.terminate()
        self.proc.wait(10)


@pytest.fixture
def svc(tmp_path):
    s = Svc(tmp_path / "c.db")
    yield s
    s.stop()


def assert_err(res, status, code, field=None):
    st, b = res
    assert st == status, (st, b)
    assert set(b) == {"error"} and set(b["error"]) == {"code", "message", "field"}, b
    assert b["error"]["code"] == code and b["error"]["field"] == field, b
    assert isinstance(b["error"]["message"], str)


def assert_expense(e, **expected):
    assert set(e) == EXPENSE_KEYS, set(e) ^ EXPENSE_KEYS
    assert TS_RE.match(e["created_at"])
    for k, v in expected.items():
        assert e[k] == v, (k, e[k], v)


def assert_events(events, expected):
    """expected: list of (event, actor, from, to, assigned_to, reason)."""
    assert [e["seq"] for e in events] == list(range(1, len(expected) + 1))
    prev = ""
    for ev, (name, actor, frm, to, asg, reason) in zip(events, expected):
        assert set(ev) == EVENT_KEYS
        assert (ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"],
                ev["assigned_to"], ev["reason"]) == (name, actor, frm, to, asg, reason)
        assert TS_RE.match(ev["at"]) and ev["at"] >= prev
        prev = ev["at"]
