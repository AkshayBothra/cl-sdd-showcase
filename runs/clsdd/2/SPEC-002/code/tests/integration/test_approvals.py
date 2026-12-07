import http.client
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# seed/org.json: emp-01 -> mgr-eng(5000) -> vp-ops(20000) -> ceo(100000); mgr-zero(0) -> mgr-eng
EMP, EMP2, MGR, VP, CEO, ZERO = "u-emp-01", "u-emp-02", "u-mgr-eng", "u-vp-ops", "u-ceo", "u-mgr-zero"
OTHER_MGR, EMP6 = "u-mgr-fin", "u-emp-06"


def body(amount="100.00", currency="USD"):
    return {"amount": amount, "currency": currency, "category": "other", "description": "d"}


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

    def call(self, method, path, user=None, data=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"X-User-Id": user} if user is not None else {}
        payload = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
        c.request(method, path, body=payload, headers=headers)
        r = c.getresponse()
        out = json.loads(r.read())
        c.close()
        return r.status, out

    def submit(self, user, **kw):
        st, e = self.call("POST", "/expenses", user, body(**kw))
        assert st == 201
        return e

    def snap(self, eid, user):
        return (self.call("GET", f"/expenses/{eid}", user), self.call("GET", f"/expenses/{eid}/audit", user))


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    s = Svc(tmp_path_factory.mktemp("db") / "a.db")
    yield s
    s.proc.terminate()
    s.proc.wait(10)


def err(res, status, code, field=None):
    st, b = res
    assert st == status and b["error"]["code"] == code and b["error"]["field"] == field


def test_SPEC_002_AC1_routing_and_approvals_list(svc):
    e = svc.submit(EMP)
    assert e["current_approver_id"] == MGR and e["rejection_reason"] is None and e["status"] == "pending"
    ev = svc.call("GET", f"/expenses/{e['id']}/audit", EMP)[1]["items"][0]
    assert ev["assigned_to"] == MGR and ev["reason"] is None
    e2 = svc.submit(EMP2)
    st, lst = svc.call("GET", "/approvals", MGR)
    ids = [i["id"] for i in lst["items"]]
    assert st == 200 and ids == sorted(ids) and {e["id"], e2["id"]} <= set(ids)
    assert all(i["status"] == "pending" and i["current_approver_id"] == MGR for i in lst["items"])
    assert svc.call("GET", "/approvals", EMP)[1]["items"] == [] or all(
        i["current_approver_id"] == EMP for i in svc.call("GET", "/approvals", EMP)[1]["items"])
    top = svc.submit(CEO)
    assert top["current_approver_id"] is None
    assert svc.call("GET", f"/expenses/{top['id']}/audit", CEO)[1]["items"][0]["assigned_to"] is None
    assert top["id"] not in [i["id"] for i in svc.call("GET", "/approvals", MGR)[1]["items"]]
    err(svc.call("GET", "/approvals", None), 401, "unauthenticated")


def test_SPEC_002_AC2_approve_within_limit_including_equal(svc):
    for amt in ("5000.00", "10.00"):
        e = svc.submit(EMP, amount=amt)
        st, r = svc.call("POST", f"/expenses/{e['id']}/approve", MGR)
        assert st == 200 and r["status"] == "approved" and r["current_approver_id"] is None
        ev = svc.call("GET", f"/expenses/{e['id']}/audit", EMP)[1]["items"][-1]
        assert (ev["seq"], ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"],
                ev["assigned_to"], ev["reason"]) == (2, "approved", MGR, "pending", "approved", None, None)
        assert e["id"] not in [i["id"] for i in svc.call("GET", "/approvals", MGR)[1]["items"]]


def test_SPEC_002_AC3_escalation_chain_and_limits(svc):
    e = svc.submit(EMP, amount="6000.00")
    st, r = svc.call("POST", f"/expenses/{e['id']}/approve", MGR, raw=b"")
    assert st == 200 and r["status"] == "pending" and r["current_approver_id"] == VP
    assert svc.call("POST", f"/expenses/{e['id']}/approve", VP)[1]["status"] == "approved"
    evs = svc.call("GET", f"/expenses/{e['id']}/audit", EMP)[1]["items"]
    assert [(x["seq"], x["event"], x["actor_id"], x["assigned_to"]) for x in evs] == [
        (1, "submitted", EMP, MGR), (2, "escalated", MGR, VP), (3, "approved", VP, None)]
    assert evs[1]["from_status"] == evs[1]["to_status"] == "pending"
    # rounding trap: amount_usd displays 5000.00 but exact is 5000.0004
    e = svc.submit(EMP, amount="4629.63", currency="EUR")
    assert e["amount_usd"] == "5000.00"
    assert svc.call("POST", f"/expenses/{e['id']}/approve", MGR)[1]["current_approver_id"] == VP
    e = svc.submit(EMP, amount="4629.62", currency="EUR")
    assert svc.call("POST", f"/expenses/{e['id']}/approve", MGR)[1]["status"] == "approved"
    e = svc.submit(EMP, amount="5000.01")
    assert svc.call("POST", f"/expenses/{e['id']}/approve", MGR)[1]["status"] == "pending"
    # limit "0" always escalates (emp-06 -> mgr-zero -> mgr-eng)
    e = svc.submit(EMP6, amount="0.01")
    r = svc.call("POST", f"/expenses/{e['id']}/approve", ZERO)[1]
    assert r["status"] == "pending" and r["current_approver_id"] == MGR
    # top of chain, not within limit, no manager -> 403 and nothing changes
    e = svc.submit(EMP, amount="200000.00")
    for u in (MGR, VP):
        assert svc.call("POST", f"/expenses/{e['id']}/approve", u)[0] == 200
    before = svc.snap(e["id"], EMP)
    err(svc.call("POST", f"/expenses/{e['id']}/approve", CEO), 403, "forbidden")
    assert svc.snap(e["id"], EMP) == before
    assert svc.call("POST", f"/expenses/{e['id']}/reject", CEO, {"reason": "too big"})[1]["status"] == "rejected"


def test_SPEC_002_AC4_reject_and_reason_validation(svc):
    e = svc.submit(EMP)
    reason = "  too much é "
    st, r = svc.call("POST", f"/expenses/{e['id']}/reject", MGR, {"reason": reason, "x": 1})
    assert st == 200 and r["status"] == "rejected" and r["current_approver_id"] is None
    assert r["rejection_reason"] == reason
    ev = svc.call("GET", f"/expenses/{e['id']}/audit", MGR)[1]["items"][-1]
    assert (ev["event"], ev["actor_id"], ev["to_status"], ev["assigned_to"], ev["reason"]) == (
        "rejected", MGR, "rejected", None, reason)
    e = svc.submit(EMP)
    before = svc.snap(e["id"], EMP)
    for bad in ({}, {"reason": ""}, {"reason": "   "}, {"reason": None}, {"reason": "a" * 501},
                {"reason": 5}):
        err(svc.call("POST", f"/expenses/{e['id']}/reject", MGR, bad), 422, "validation_error", "reason")
    for raw in (b"", b"not json", b"[]", b'"s"'):
        err(svc.call("POST", f"/expenses/{e['id']}/reject", MGR, raw=raw), 422, "validation_error", None)
    assert svc.snap(e["id"], EMP) == before
    assert svc.call("POST", f"/expenses/{e['id']}/reject", MGR, {"reason": "a" * 500})[0] == 200


def test_SPEC_002_AC5_forbidden_cases(svc):
    e = svc.submit(EMP, amount="6000.00")
    eid = e["id"]
    before = svc.snap(eid, EMP)
    for act in ("approve", "reject"):  # submitter, and a higher manager the expense has not reached
        for u in (EMP, VP, CEO):
            err(svc.call("POST", f"/expenses/{eid}/{act}", u, {"reason": "r"}), 403, "forbidden")
    assert svc.snap(eid, EMP) == before
    svc.call("POST", f"/expenses/{eid}/approve", MGR)  # escalates to VP
    before = svc.snap(eid, EMP)
    for act in ("approve", "reject"):  # the manager who already escalated
        err(svc.call("POST", f"/expenses/{eid}/{act}", MGR, {"reason": "r"}), 403, "forbidden")
    assert svc.snap(eid, EMP) == before
    # submitter with no manager: nobody is current approver
    top = svc.submit(CEO)
    for act in ("approve", "reject"):
        err(svc.call("POST", f"/expenses/{top['id']}/{act}", CEO, {"reason": "r"}), 403, "forbidden")
    # submitter acting on their own expense in a final status is still 403 (not 409)
    done = svc.submit(EMP)
    svc.call("POST", f"/expenses/{done['id']}/approve", MGR)
    err(svc.call("POST", f"/expenses/{done['id']}/approve", EMP), 403, "forbidden")
    # 403 for non-approver beats 422 for a bad reason
    err(svc.call("POST", f"/expenses/{eid}/reject", MGR, {}), 403, "forbidden")


def test_SPEC_002_AC6_visibility(svc):
    e = svc.submit(EMP)
    eid = e["id"]
    for u in (EMP, MGR, VP, CEO):
        assert svc.call("GET", f"/expenses/{eid}", u)[0] == 200
        assert svc.call("GET", f"/expenses/{eid}/audit", u)[0] == 200
    before = svc.snap(eid, EMP)
    for u in (EMP2, ZERO, OTHER_MGR, EMP6):  # peer, subordinate-of-chain, other branch
        err(svc.call("GET", f"/expenses/{eid}", u), 404, "not_found")
        err(svc.call("GET", f"/expenses/{eid}/audit", u), 404, "not_found")
        err(svc.call("POST", f"/expenses/{eid}/approve", u), 404, "not_found")
        err(svc.call("POST", f"/expenses/{eid}/reject", u, {"reason": "r"}), 404, "not_found")
    err(svc.call("POST", "/expenses/99999/approve", MGR), 404, "not_found")
    err(svc.call("POST", "/expenses/07/approve", MGR), 404, "not_found")
    assert svc.snap(eid, EMP) == before
    assert eid not in [i["id"] for i in svc.call("GET", "/expenses", MGR)[1]["items"]]
    for u in (None, "nobody"):
        err(svc.call("POST", f"/expenses/{eid}/approve", u), 401, "unauthenticated")


def test_SPEC_002_AC7_final_expenses_conflict(svc):
    for act in ("approve", "reject"):
        e = svc.submit(EMP)
        svc.call("POST", f"/expenses/{e['id']}/{act}", MGR, {"reason": "r"})
        before = svc.snap(e["id"], EMP)
        for a2 in ("approve", "reject"):
            for u in (MGR, VP, CEO):  # including the user who finalised it
                err(svc.call("POST", f"/expenses/{e['id']}/{a2}", u, {"reason": "r"}), 409, "invalid_state")
            err(svc.call("POST", f"/expenses/{e['id']}/{a2}", EMP, {"reason": "r"}), 403, "forbidden")
        assert svc.snap(e["id"], EMP) == before
