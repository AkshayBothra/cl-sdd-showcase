"""Adversarial black-box tests for SPEC-004.
Chain observed: u-emp-01 -> u-mgr-eng -> u-vp-ops -> (top, discovered at runtime)."""
import os
import json
import urllib.request
import urllib.error
import pytest

BASE = os.environ.get("CL_SDD_BASE_URL")
pytestmark = pytest.mark.skipif(not BASE, reason="CL_SDD_BASE_URL unset")
SUB, M1, M2 = "u-emp-01", "u-mgr-eng", "u-vp-ops"


def call(method, path, user, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"X-User-Id": user})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def submit(amount, cur="USD", user=SUB):
    s, j = call("POST", "/expenses", user,
                {"amount": amount, "currency": cur, "category": "travel", "description": "d"})
    assert s == 201, j
    return j


def events(e, user=SUB):
    return call("GET", "/expenses/%d/audit" % e["id"], user)[1]["items"]


def snap(e, user=SUB):
    return call("GET", "/expenses/%d" % e["id"], user)[1], events(e, user)


def act(e, action, user, body=None):
    return call("POST", "/expenses/%d/%s" % (e["id"], action), user, body)


@pytest.mark.parametrize("amt,cur,n", [("1000.00", "USD", 2), ("999.99", "USD", 1), ("925.93", "EUR", 2),
                                       ("925.92", "EUR", 1), ("1000.01", "USD", 2), ("0.01", "USD", 1)])
def test_SPEC_004_AC1_threshold(amt, cur, n):
    e = submit(amt, cur)
    assert e["approvals_required"] == n and e["approvals"] == []
    assert call("GET", "/expenses/%d" % e["id"], SUB)[1]["approvals_required"] == n
    assert call("GET", "/expenses/%d" % e["id"], M1)[1]["approvals_required"] == n


def test_SPEC_004_AC1_failed_request_records_nothing():
    e = submit("1000.00")
    before = snap(e)
    assert act(e, "reject", M1, {"reason": "   "})[0] == 422
    assert act(e, "approve", "u-nobody")[0] == 401
    assert snap(e) == before


def test_SPEC_004_AC2_AC3_full_flow():
    e = submit("1000.00")
    s, j = act(e, "approve", M1)
    assert s == 200 and j["status"] == "pending" and j["approvals"] == [M1] and j["current_approver_id"] == M2
    ev = events(e)[-1]
    assert ev["event"] == "first_approval" and ev["actor_id"] == M1 and ev["assigned_to"] == M2
    assert ev["from_status"] == ev["to_status"] == "pending"
    s, j = act(e, "approve", M2)
    assert s == 200 and j["status"] == "approved" and j["current_approver_id"] is None
    assert j["approvals"] == [M1, M2]
    ev = events(e)[-1]
    assert ev["event"] == "approved" and ev["actor_id"] == M2 and ev["assigned_to"] is None
    assert [x["seq"] for x in events(e)] == [1, 2, 3]
    assert act(e, "approve", M2)[0] == 409
    assert act(e, "reject", M2, {"reason": "r"})[0] == 409


def test_SPEC_004_AC4_escalation_not_approval():
    e = submit("6000.00")
    s, j = act(e, "approve", M1)
    assert s == 200 and j["status"] == "pending" and j["approvals"] == [] and j["current_approver_id"] == M2
    assert events(e)[-1]["event"] == "escalated"
    s, j = act(e, "approve", M2)
    assert s == 200 and j["approvals"] == [M2] and j["status"] == "pending"
    assert events(e)[-1]["event"] == "first_approval"
    before = snap(e)
    assert act(e, "approve", M1)[0] == 403
    assert snap(e) == before


def test_SPEC_004_AC5_first_approver_blocked_and_reject_keeps_approvals():
    e = submit("1500.00")
    act(e, "approve", M1)
    before = snap(e)
    for action, body in (("approve", None), ("reject", {"reason": "x"})):
        s, j = act(e, action, M1, body)
        assert s == 403 and j["error"]["code"] == "forbidden"
    assert snap(e) == before
    s, j = act(e, "reject", M2, {"reason": "no"})
    assert s == 200 and j["status"] == "rejected" and j["approvals"] == [M1] and j["rejection_reason"] == "no"
    assert act(e, "approve", M2)[0] == 409


def test_SPEC_004_AC5_higher_user_out_of_turn_403():
    e = submit("1500.00")
    before = snap(e)
    assert act(e, "approve", M2)[0] == 403
    assert snap(e) == before


def test_SPEC_004_AC6_no_manager_first_approver_403():
    # Expense submitted by M2: current approver is M2's manager (T). Discover whether T has a manager.
    e = submit("1500.00", user=M2)
    t = e["current_approver_id"]
    assert t
    before = snap(e, M2)
    s, j = act(e, "approve", t)
    if s == 200:
        pytest.skip("approver %s has a manager; AC6 cannot be reached from M2" % t)
    assert s == 403 and j["error"]["code"] == "forbidden"
    assert snap(e, M2) == before
    s, j = act(e, "reject", t, {"reason": "ok"})
    assert s == 200 and j["status"] == "rejected" and j["approvals"] == []


def test_SPEC_004_AC7_single_approval_expense():
    e = submit("999.99")
    assert e["approvals_required"] == 1
    s, j = act(e, "approve", M1)
    assert s == 200 and j["status"] == "approved" and j["approvals"] == [M1] and j["current_approver_id"] is None
    evs = events(e)
    assert evs[-1]["event"] == "approved" and len(evs) == 2


def test_SPEC_004_AC1_exact_amount_not_rounded_display():
    e = submit("925.93", "EUR")
    assert e["amount_usd"] == "1000.00" and e["approvals_required"] == 2
    e = submit("925.92", "EUR")
    assert e["amount_usd"] == "999.99" and e["approvals_required"] == 1
