"""Characterization harness: every test starts the real service over HTTP on a fresh database."""
import http.client
import json
import os
import socket
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TS_RE = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$"


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Svc:
    def __init__(self, db):
        self.db = str(db)
        self.start()

    def start(self):
        self.port = _free_port()
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "app", "--port", str(self.port), "--db", self.db,
             "--seed", "seed/org.json"],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(150):
            try:
                if self.req("GET", "/health")[0] == 200:
                    return
            except Exception:
                time.sleep(0.1)
        self.stop()
        raise RuntimeError("service did not start")

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

    def req(self, method, path, uid=None, body=None, raw=None, headers=None):
        """Return (status, parsed JSON body). `raw` bytes override `body`."""
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        h = dict(headers or {})
        if uid is not None:
            h["X-User-Id"] = uid
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request(method, path, body=data, headers=h)
            r = c.getresponse()
            payload = r.read()
            assert r.getheader("Content-Type", "").startswith("application/json")
            return r.status, json.loads(payload)
        finally:
            c.close()

    def submit(self, uid="u-emp-01", **over):
        body = {"amount": "10.00", "currency": "USD", "category": "travel", "description": "Trip"}
        body.update(over)
        return self.req("POST", "/expenses", uid, body)

    def new(self, uid="u-emp-01", **over):
        st, b = self.submit(uid, **over)
        assert st == 201, b
        return b

    def get(self, uid, eid):
        return self.req("GET", "/expenses/%s" % eid, uid)

    def audit(self, uid, eid):
        return self.req("GET", "/expenses/%s/audit" % eid, uid)

    def approve(self, uid, eid):
        return self.req("POST", "/expenses/%s/approve" % eid, uid)

    def reject(self, uid, eid, reason="no"):
        return self.req("POST", "/expenses/%s/reject" % eid, uid, {"reason": reason})

    def snapshot(self, eid):
        """Expense and history as seen by the top of the chain (unchanged-after checks)."""
        return self.get("u-ceo", eid), self.audit("u-ceo", eid)


@pytest.fixture
def svc(tmp_path):
    s = Svc(tmp_path / "t.db")
    yield s
    s.stop()
