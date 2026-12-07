"""Shared helpers for the characterization suite. HTTP only; one service per test."""
import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")
EXPENSE_KEYS = {"id", "submitter_id", "amount", "currency", "amount_usd", "category",
                "description", "status", "created_at", "current_approver_id", "rejection_reason",
                "approvals_required", "approvals"}
EVENT_KEYS = {"seq", "event", "actor_id", "from_status", "to_status", "at", "assigned_to", "reason"}
GOOD = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train to Lyon"}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start(db, port):
    proc = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db", str(db),
                             "--seed", "seed/org.json"], cwd=ROOT)
    for _ in range(150):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/health" % port).read()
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

    def submit(self, user="u-emp-01", **over):
        body = dict(GOOD, **over)
        st, b = self.call("POST", "/expenses", user, body)
        assert st == 201, (st, b)
        return b

    def approve(self, eid, user):
        return self.call("POST", "/expenses/%s/approve" % eid, user)

    def reject(self, eid, user, reason="no"):
        return self.call("POST", "/expenses/%s/reject" % eid, user, {"reason": reason})

    def history(self, eid, user):
        st, b = self.call("GET", "/expenses/%s/audit" % eid, user)
        assert st == 200, (st, b)
        return b["items"]

    def snapshot(self, eid, user):
        """Expense and history as seen by `user` (who must be able to see it)."""
        st, e = self.call("GET", "/expenses/%s" % eid, user)
        assert st == 200
        return e, self.history(eid, user)


def assert_error(resp, status, code, field=None):
    st, b = resp
    assert st == status, resp
    assert set(b) == {"error"}
    assert set(b["error"]) == {"code", "message", "field"}
    assert b["error"]["code"] == code
    assert b["error"]["field"] == field
    assert isinstance(b["error"]["message"], str)


def assert_expense(e, **expect):
    """Exact shape check; id/created_at by format, the rest by `expect`."""
    assert set(e) == EXPENSE_KEYS
    assert isinstance(e["id"], int) and not isinstance(e["id"], bool) and e["id"] >= 1
    assert TS_RE.match(e["created_at"])
    for k, v in expect.items():
        assert e[k] == v, (k, e[k], v)


def assert_events(items, expected):
    """expected: list of (event, actor, from_status, to_status, assigned_to, reason)."""
    assert len(items) == len(expected)
    prev = None
    for i, (it, exp) in enumerate(zip(items, expected), 1):
        assert set(it) == EVENT_KEYS
        assert it["seq"] == i
        assert TS_RE.match(it["at"])
        assert (it["event"], it["actor_id"], it["from_status"], it["to_status"],
                it["assigned_to"], it["reason"]) == exp
        if prev is not None:
            assert it["at"] >= prev
        prev = it["at"]
