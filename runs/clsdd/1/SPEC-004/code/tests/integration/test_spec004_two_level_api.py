"""SPEC-004 integration tests (HTTP)."""
from spec003_helpers import (approve, reject, submit, events, strip_at, snapshot, err,
                             ev, SUBMITTER, MGR, VP, CEO)


def test_spec004_ac1_required_fields(fresh):
    """SPEC-004-AC1: required fields on submit and read"""
    for amt, cur, n in (("1000.00", "USD", 2), ("925.93", "EUR", 2),
                        ("999.99", "USD", 1), ("925.92", "EUR", 1)):
        e = submit(fresh, amount=amt, currency=cur)
        assert (e["approvals_required"], e["approvals"]) == (n, [])
        r = fresh.req("GET", f"/expenses/{e['id']}", SUBMITTER)
        assert r.json()["approvals_required"] == n


def test_spec004_ac2_first_approval(fresh):
    """SPEC-004-AC2: first approval"""
    e = submit(fresh, amount="1500.00")
    r = approve(fresh, e["id"], MGR)
    j = r.json()
    assert r.status_code == 200
    assert (j["status"], j["approvals"], j["current_approver_id"]) == ("pending", [MGR], VP)
    assert strip_at(events(fresh, e["id"], SUBMITTER))[-1] == ev(
        2, "first_approval", MGR, "pending", "pending", VP)


def test_spec004_ac3_second_approval(fresh):
    """SPEC-004-AC3: second approval"""
    e = submit(fresh, amount="1500.00")
    approve(fresh, e["id"], MGR)
    r = approve(fresh, e["id"], VP)
    j = r.json()
    assert r.status_code == 200
    assert (j["status"], j["approvals"], j["current_approver_id"]) == (
        "approved", [MGR, VP], None)
    assert strip_at(events(fresh, e["id"], SUBMITTER))[-1] == ev(
        3, "approved", VP, "pending", "approved", None)
    assert approve(fresh, e["id"], CEO).status_code == 409
    assert reject(fresh, e["id"], CEO, {"reason": "x"}).status_code == 409


def test_spec004_ac4_escalation_not_counted(fresh):
    """SPEC-004-AC4: escalation not counted"""
    e = submit(fresh, amount="6000.00")
    r = approve(fresh, e["id"], MGR)
    j = r.json()
    assert (j["status"], j["approvals"], j["current_approver_id"]) == ("pending", [], VP)
    assert strip_at(events(fresh, e["id"], SUBMITTER))[-1] == ev(
        2, "escalated", MGR, "pending", "pending", VP)
    j = approve(fresh, e["id"], VP).json()
    assert (j["approvals"], j["current_approver_id"]) == ([VP], CEO)


def test_spec004_ac5_first_approver_locked_out_and_reject(fresh):
    """SPEC-004-AC5: first approver locked out; reject keeps approvals"""
    e = submit(fresh, amount="1500.00")
    approve(fresh, e["id"], MGR)
    before = snapshot(fresh, e["id"])
    err(approve(fresh, e["id"], MGR), 403, "forbidden")
    err(reject(fresh, e["id"], MGR, {"reason": "x"}), 403, "forbidden")
    err(approve(fresh, e["id"], CEO), 403, "forbidden")
    assert snapshot(fresh, e["id"]) == before
    r = reject(fresh, e["id"], VP, {"reason": "no"})
    assert r.status_code == 200
    assert (r.json()["status"], r.json()["approvals"]) == ("rejected", [MGR])


def test_spec004_ac6_no_manager_refused(fresh):
    """SPEC-004-AC6: no manager refused"""
    # VP submits: current approver is the CEO, who has no manager.
    e = submit(fresh, user="u-vp-ops", amount="1500.00")
    before = snapshot(fresh, e["id"], "u-vp-ops")
    err(approve(fresh, e["id"], CEO), 403, "forbidden")
    assert snapshot(fresh, e["id"], "u-vp-ops") == before
    assert before[0]["approvals"] == [] and before[0]["status"] == "pending"
    assert reject(fresh, e["id"], CEO, {"reason": "no"}).status_code == 200


def test_spec004_ac7_single_approval_unchanged(fresh):
    """SPEC-004-AC7: single-approval unchanged"""
    e = submit(fresh, amount="999.99")
    r = approve(fresh, e["id"], MGR)
    j = r.json()
    assert (j["status"], j["approvals"], j["approvals_required"]) == ("approved", [MGR], 1)
    assert strip_at(events(fresh, e["id"], SUBMITTER))[-1] == ev(
        2, "approved", MGR, "pending", "approved", None)
