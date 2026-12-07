import http.client
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EMP, MGR, VP, CEO = "u-emp-01", "u-mgr-eng", "u-vp-ops", "u-ceo"


class Svc:
    def __init__(self, db):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "app", "--port", str(self.port), "--db", str(db),
             "--seed", "seed/org.json"], cwd=ROOT)
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                if self.call("GET", "/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("service did not start")

    def call(self, method, path, user=None, data=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"X-User-Id": user} if user is not None else {}
        c.request(method, path, body=json.dumps(data).encode() if data is not None else None, headers=headers)
        r = c.getresponse()
        out = json.loads(r.read())
        c.close()
        return r.status, out

    def submit(self, user, amount, currency="USD"):
        st, e = self.call("POST", "/expenses", user,
                          dict(amount=amount, currency=currency, category="other", description="d"))
        assert st == 201
        return e

    def act(self, eid, user, action):
        return self.call("POST", f"/expenses/{eid}/{action}", user, dict(reason="no") if action == "reject" else None)

    def snap(self, eid, user):
        return self.call("GET", f"/expenses/{eid}", user), self.call("GET", f"/expenses/{eid}/audit", user)


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    s = Svc(tmp_path_factory.mktemp("db") / "t.db")
    yield s
    s.proc.terminate()
    s.proc.wait(10)


@pytest.mark.parametrize("amount,cur,req", [("1000.00", "USD", 2), ("925.93", "EUR", 2),
                                            ("999.99", "USD", 1), ("925.92", "EUR", 1)])
def test_SPEC_004_AC1_approvals_required(svc, amount, cur, req):
    e = svc.submit(EMP, amount, cur)
    assert e["approvals_required"] == req and e["approvals"] == []
    assert svc.call("GET", f"/expenses/{e['id']}", EMP)[1]["approvals_required"] == req
    listed = [x for x in svc.call("GET", "/expenses", EMP)[1]["items"] if x["id"] == e["id"]]
    assert listed[0]["approvals_required"] == req


def test_SPEC_004_AC2_AC3_two_approvals_history(svc):
    e = svc.submit(EMP, "1500.00")
    st, out = svc.act(e["id"], MGR, "approve")
    assert st == 200 and out["status"] == "pending" and out["approvals"] == [MGR]
    assert out["current_approver_id"] == VP
    assert e["id"] in [x["id"] for x in svc.call("GET", "/approvals", VP)[1]["items"]]
    st, out = svc.act(e["id"], VP, "approve")
    assert st == 200 and out["status"] == "approved" and out["current_approver_id"] is None
    assert out["approvals"] == [MGR, VP]
    ev = svc.call("GET", f"/expenses/{e['id']}/audit", EMP)[1]["items"]
    assert [(x["event"], x["actor_id"], x["assigned_to"]) for x in ev] == [
        ("submitted", EMP, MGR), ("first_approval", MGR, VP), ("approved", VP, None)]
    assert svc.act(e["id"], VP, "approve")[0] == 409
    assert svc.act(e["id"], VP, "reject")[0] == 409


def test_SPEC_004_AC4_escalation_not_an_approval(svc):
    e = svc.submit(EMP, "6000.00")
    st, out = svc.act(e["id"], MGR, "approve")
    assert st == 200 and out["status"] == "pending" and out["approvals"] == []
    assert out["current_approver_id"] == VP
    assert svc.call("GET", f"/expenses/{e['id']}/audit", EMP)[1]["items"][-1]["event"] == "escalated"
    assert svc.act(e["id"], VP, "approve")[1]["approvals"] == [VP]
    st, out = svc.act(e["id"], CEO, "approve")
    assert out["status"] == "approved" and out["approvals"] == [VP, CEO]


def test_SPEC_004_AC5_first_approver_refused_then_reject(svc):
    e = svc.submit(EMP, "1500.00")
    svc.act(e["id"], MGR, "approve")
    before = svc.snap(e["id"], EMP)
    for action in ("approve", "reject"):
        st, out = svc.act(e["id"], MGR, action)
        assert st == 403 and out["error"]["code"] == "forbidden"
    assert svc.act(e["id"], CEO, "approve")[0] == 403
    assert svc.snap(e["id"], EMP) == before
    st, out = svc.act(e["id"], VP, "reject")
    assert st == 200 and out["status"] == "rejected" and out["approvals"] == [MGR]


def test_SPEC_004_AC6_no_manager_refused(svc):
    e = svc.submit(VP, "1500.00")  # current approver: CEO, who has no manager
    before = svc.snap(e["id"], VP)
    st, out = svc.act(e["id"], CEO, "approve")
    assert st == 403 and out["error"]["code"] == "forbidden"
    assert svc.snap(e["id"], VP) == before
    assert before[0][1]["status"] == "pending" and before[0][1]["approvals"] == []


def test_SPEC_004_AC7_single_approval(svc):
    e = svc.submit(EMP, "999.99")
    st, out = svc.act(e["id"], MGR, "approve")
    assert st == 200 and out["status"] == "approved" and out["approvals"] == [MGR]
    assert svc.call("GET", f"/expenses/{e['id']}/audit", EMP)[1]["items"][-1]["event"] == "approved"
