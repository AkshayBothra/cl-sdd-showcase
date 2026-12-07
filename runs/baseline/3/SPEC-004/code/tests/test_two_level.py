"""SPEC-004 acceptance tests (AC1-AC7)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_approvals import act, assert_err, c, submit  # noqa: E402,F401


def hist(c, user, i):
    return c.call("GET", "/expenses/%d/audit" % i, user=user)[1]["items"]


def snap(c, user, i):
    return c.call("GET", "/expenses/%d" % i, user=user)[1], hist(c, user, i)


@pytest.mark.parametrize("amount,cur,need", [
    ("1000.00", "USD", 2), ("999.99", "USD", 1), ("925.93", "EUR", 2), ("925.92", "EUR", 1)])
def test_ac1_required_fixed_at_submission(c, amount, cur, need):
    i, b = submit(c, amount=amount, currency=cur)
    assert b["approvals_required"] == need and b["approvals"] == []
    assert c.call("GET", "/expenses/%d" % i)[1]["approvals_required"] == need


def test_ac2_ac3_flow(c):
    i, _ = submit(c, amount="1500.00")
    s, b = act(c, "u-mgr-eng", i, "approve")
    assert s == 200 and b["status"] == "pending" and b["approvals"] == ["u-mgr-eng"]
    assert b["current_approver_id"] == "u-vp-ops" and b["approvals_required"] == 2
    ev = hist(c, "u-emp-01", i)[-1]
    assert (ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"], ev["assigned_to"]) == (
        "first_approval", "u-mgr-eng", "pending", "pending", "u-vp-ops")
    waiting = c.call("GET", "/approvals", user="u-vp-ops")[1]["items"]
    assert i in [x["id"] for x in waiting]
    s, b = act(c, "u-vp-ops", i, "approve")
    assert s == 200 and b["status"] == "approved" and b["current_approver_id"] is None
    assert b["approvals"] == ["u-mgr-eng", "u-vp-ops"]
    ev = hist(c, "u-emp-01", i)[-1]
    assert (ev["event"], ev["actor_id"], ev["to_status"], ev["assigned_to"]) == (
        "approved", "u-vp-ops", "approved", None)
    assert [e["event"] for e in hist(c, "u-emp-01", i)] == ["submitted", "first_approval", "approved"]
    for who in ("u-vp-ops", "u-mgr-eng"):
        assert_err(act(c, who, i, "approve"), 409, "invalid_state")
        assert_err(act(c, who, i, "reject", {"reason": "x"}), 409, "invalid_state")


def test_ac4_escalation_is_not_an_approval(c):
    i, _ = submit(c, amount="6000.00")
    s, b = act(c, "u-mgr-eng", i, "approve")
    assert (s, b["status"], b["current_approver_id"], b["approvals"]) == (200, "pending", "u-vp-ops", [])
    assert hist(c, "u-emp-01", i)[-1]["event"] == "escalated"
    b = act(c, "u-vp-ops", i, "approve")[1]
    assert b["approvals"] == ["u-vp-ops"] and b["current_approver_id"] == "u-ceo"
    b = act(c, "u-ceo", i, "approve")[1]
    assert b["status"] == "approved" and b["approvals"] == ["u-vp-ops", "u-ceo"]


def test_ac5_first_approver_locked_out_and_reject_keeps_approvals(c):
    i, _ = submit(c, amount="1500.00")
    act(c, "u-mgr-eng", i, "approve")
    before = snap(c, "u-emp-01", i)
    assert_err(act(c, "u-mgr-eng", i, "approve"), 403, "forbidden")
    assert_err(act(c, "u-mgr-eng", i, "reject", {"reason": "x"}), 403, "forbidden")
    assert_err(act(c, "u-ceo", i, "approve"), 403, "forbidden")
    assert snap(c, "u-emp-01", i) == before
    s, b = act(c, "u-vp-ops", i, "reject", {"reason": "no"})
    assert s == 200 and b["status"] == "rejected" and b["approvals"] == ["u-mgr-eng"]


def test_ac6_no_manager_first_approval_refused(c):
    i, _ = submit(c, "u-vp-ops", amount="1500.00")
    before = snap(c, "u-vp-ops", i)
    assert_err(act(c, "u-ceo", i, "approve"), 403, "forbidden")
    assert snap(c, "u-vp-ops", i) == before
    assert before[0]["approvals"] == [] and before[0]["status"] == "pending"
    assert act(c, "u-ceo", i, "reject", {"reason": "r"})[1]["status"] == "rejected"


def test_ac7_single_approval_below_threshold(c):
    i, b = submit(c, amount="999.99")
    assert b["approvals_required"] == 1
    s, b = act(c, "u-mgr-eng", i, "approve")
    assert (s, b["status"], b["approvals"]) == (200, "approved", ["u-mgr-eng"])
    assert hist(c, "u-emp-01", i)[-1]["event"] == "approved"
