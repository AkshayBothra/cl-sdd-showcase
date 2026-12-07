import pytest

from test_api import svc, body, post, get  # noqa: F401
from test_approvals import act, new, err, events, approver_ids, E1, E7, MGR, VP, CEO, FIN, ZERO  # noqa: F401

E5 = "u-emp-05"


def show(svc, eid, user=E1):
    return get(svc, f"/expenses/{eid}", user).json()


@pytest.mark.parametrize("amount,cur,req", [
    ("1000.00", "USD", 2), ("999.99", "USD", 1),
    ("925.93", "EUR", 2), ("925.92", "EUR", 1)])
def test_ac1_required(svc, amount, cur, req):
    e = new(svc, amount=amount, currency=cur)
    assert e["approvals_required"] == req and e["approvals"] == []
    assert show(svc, e["id"])["approvals_required"] == req
    assert get(svc, "/expenses", E1).json()["items"][-1]["approvals_required"] == req


def test_ac2_ac3_two_approvals(svc):
    e = new(svc, amount="1500.00")
    r = act(svc, MGR, e["id"], "approve")
    j = r.json()
    assert r.status_code == 200 and j["status"] == "pending"
    assert j["approvals"] == [MGR] and j["current_approver_id"] == VP
    assert e["id"] in approver_ids(svc, VP) and e["id"] not in approver_ids(svc, MGR)
    j = act(svc, VP, e["id"], "approve").json()
    assert j["status"] == "approved" and j["current_approver_id"] is None
    assert j["approvals"] == [MGR, VP] and j["approvals_required"] == 2
    evs = events(svc, e["id"])
    assert [(x["event"], x["actor_id"], x["from_status"], x["to_status"], x["assigned_to"]) for x in evs] == [
        ("submitted", E1, None, "pending", MGR),
        ("first_approval", MGR, "pending", "pending", VP),
        ("approved", VP, "pending", "approved", None)]
    err(act(svc, VP, e["id"], "approve"), 409, "invalid_state")
    err(act(svc, VP, e["id"], "reject", {"reason": "x"}), 409, "invalid_state")


def test_ac4_escalation_before_first_approval(svc):
    e = new(svc, E5, amount="3000.00")  # FIN limit 2500
    j = act(svc, FIN, e["id"], "approve").json()
    assert j["status"] == "pending" and j["current_approver_id"] == VP and j["approvals"] == []
    assert [x["event"] for x in events(svc, e["id"], E5)] == ["submitted", "escalated"]
    j = act(svc, VP, e["id"], "approve").json()
    assert j["status"] == "pending" and j["approvals"] == [VP] and j["current_approver_id"] == CEO
    assert events(svc, e["id"], E5)[-1]["event"] == "first_approval"
    j = act(svc, CEO, e["id"], "approve").json()
    assert j["status"] == "approved" and j["approvals"] == [VP, CEO]


def test_ac5_first_approver_forbidden_and_reject(svc):
    e = new(svc, amount="1000.00")
    act(svc, MGR, e["id"], "approve")
    before = show(svc, e["id"])
    n = len(events(svc, e["id"]))
    err(act(svc, MGR, e["id"], "approve"), 403, "forbidden")
    err(act(svc, MGR, e["id"], "reject", {"reason": "x"}), 403, "forbidden")
    err(act(svc, CEO, e["id"], "approve"), 403, "forbidden")  # higher, out of turn
    assert show(svc, e["id"]) == before
    assert len(events(svc, e["id"])) == n
    r = act(svc, VP, e["id"], "reject", {"reason": "no"})
    j = r.json()
    assert r.status_code == 200 and j["status"] == "rejected" and j["approvals"] == [MGR]
    assert j["rejection_reason"] == "no"


def test_ac6_no_manager_first_approval(svc):
    e = new(svc, "u-vp-ops", amount="50000.00")  # only CEO is within limit; CEO has no manager
    assert e["current_approver_id"] == CEO
    err(act(svc, CEO, e["id"], "approve"), 403, "forbidden")
    j = show(svc, e["id"], "u-vp-ops")
    assert j["status"] == "pending" and j["approvals"] == []
    assert len(events(svc, e["id"], "u-vp-ops")) == 1
    assert act(svc, CEO, e["id"], "reject", {"reason": "r"}).json()["status"] == "rejected"


def test_ac7_single_approval(svc):
    e = new(svc, amount="999.99")
    assert e["approvals_required"] == 1 and e["approvals"] == []
    j = act(svc, MGR, e["id"], "approve").json()
    assert j["status"] == "approved" and j["approvals"] == [MGR]
    assert [x["event"] for x in events(svc, e["id"])] == ["submitted", "approved"]


def test_escalation_chain_then_two_approvals(svc):
    e = new(svc, E7, amount="6000.00")  # ZERO -> MGR -> VP
    assert act(svc, ZERO, e["id"], "approve").json()["approvals"] == []
    assert act(svc, MGR, e["id"], "approve").json()["approvals"] == []
    j = act(svc, VP, e["id"], "approve").json()
    assert j["approvals"] == [VP] and j["current_approver_id"] == CEO
    assert act(svc, CEO, e["id"], "approve").json()["approvals"] == [VP, CEO]
