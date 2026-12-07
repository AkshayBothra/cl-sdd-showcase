"""SPEC-004 AC1-AC7: two approvals at or above the threshold."""
import sys, os
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "characterization"))
from conftest import svc  # noqa: F401,E402


def events(svc, uid, eid):
    return svc.audit(uid, eid)[1]["items"]


@pytest.mark.parametrize("amount,cur,need", [
    ("1000.00", "USD", 2), ("999.99", "USD", 1), ("925.93", "EUR", 2), ("925.92", "EUR", 1)])
def test_ac1_required_fixed_at_submission(svc, amount, cur, need):
    e = svc.new("u-emp-01", amount=amount, currency=cur)
    assert e["approvals_required"] == need and e["approvals"] == []
    assert svc.get("u-emp-01", e["id"])[1]["approvals_required"] == need
    assert svc.req("GET", "/expenses", "u-emp-01")[1]["items"][0]["approvals_required"] == need


def test_ac2_ac3_full_flow(svc):
    e = svc.new("u-emp-01", amount="1500.00")
    st, b = svc.approve("u-mgr-eng", e["id"])
    assert st == 200 and b["status"] == "pending" and b["approvals"] == ["u-mgr-eng"]
    assert b["current_approver_id"] == "u-vp-ops"
    assert [i["id"] for i in svc.req("GET", "/approvals", "u-vp-ops")[1]["items"]] == [e["id"]]
    st, b = svc.approve("u-vp-ops", e["id"])
    assert st == 200 and b["status"] == "approved" and b["current_approver_id"] is None
    assert b["approvals"] == ["u-mgr-eng", "u-vp-ops"] and b["approvals_required"] == 2
    ev = events(svc, "u-emp-01", e["id"])
    assert [(i["event"], i["actor_id"], i["from_status"], i["to_status"], i["assigned_to"]) for i in ev] == [
        ("submitted", "u-emp-01", None, "pending", "u-mgr-eng"),
        ("first_approval", "u-mgr-eng", "pending", "pending", "u-vp-ops"),
        ("approved", "u-vp-ops", "pending", "approved", None)]
    assert svc.approve("u-vp-ops", e["id"])[0] == 409
    assert svc.reject("u-vp-ops", e["id"])[0] == 409


def test_ac4_escalation_is_not_approval(svc):
    e = svc.new("u-emp-01", amount="6000.00")
    st, b = svc.approve("u-mgr-eng", e["id"])
    assert st == 200 and b["status"] == "pending" and b["current_approver_id"] == "u-vp-ops"
    assert b["approvals"] == []
    assert events(svc, "u-emp-01", e["id"])[-1]["event"] == "escalated"
    st, b = svc.approve("u-vp-ops", e["id"])
    assert b["approvals"] == ["u-vp-ops"] and b["current_approver_id"] == "u-ceo"


def test_ac5_first_approver_locked_out_and_reject(svc):
    e = svc.new("u-emp-01", amount="1000.00")
    svc.approve("u-mgr-eng", e["id"])
    before = svc.snapshot(e["id"])
    assert svc.approve("u-mgr-eng", e["id"])[0] == 403
    assert svc.reject("u-mgr-eng", e["id"])[0] == 403
    assert svc.approve("u-ceo", e["id"])[0] == 403       # higher than current approver
    assert svc.snapshot(e["id"]) == before
    st, b = svc.reject("u-vp-ops", e["id"], "no")
    assert st == 200 and b["status"] == "rejected" and b["approvals"] == ["u-mgr-eng"]


def test_ac6_first_approver_without_manager(svc):
    e = svc.new("u-vp-ops", amount="1000.00")   # current approver ceo: no manager
    before = svc.snapshot(e["id"])
    st, b = svc.approve("u-ceo", e["id"])
    assert st == 403 and b["error"]["code"] == "forbidden"
    assert svc.snapshot(e["id"]) == before
    assert svc.reject("u-ceo", e["id"], "no")[1]["status"] == "rejected"


def test_ac7_single_approval(svc):
    e = svc.new("u-emp-01", amount="999.99")
    assert e["approvals_required"] == 1
    st, b = svc.approve("u-mgr-eng", e["id"])
    assert st == 200 and b["status"] == "approved" and b["approvals"] == ["u-mgr-eng"]
    assert events(svc, "u-emp-01", e["id"])[-1]["event"] == "approved"
