"""SPEC-003-AC3: characterize routing, approval, escalation, rejection outcomes."""
import pytest

from spec003_helpers import (CEO, MGR, VP, SUBMITTER, approve, err, ev, events, reject,
                             strip_at, submit)


def test_spec003_ac3_routing_at_submission_and_approvals_list(fresh):
    """SPEC-003-AC3"""
    a = submit(fresh)                       # emp-01 -> mgr-eng
    b = submit(fresh, user="u-emp-04")      # emp-04 -> mgr-fin
    c = submit(fresh, user="u-emp-02")      # emp-02 -> mgr-eng
    d = submit(fresh, user=CEO)             # no manager
    assert [a["current_approver_id"], b["current_approver_id"], c["current_approver_id"],
            d["current_approver_id"]] == [MGR, "u-mgr-fin", MGR, None]
    assert all(x["status"] == "pending" and x["rejection_reason"] is None
               for x in (a, b, c, d))
    r = fresh.req("GET", "/approvals", MGR)
    assert (r.status_code, r.json()) == (200, {"items": [a, c]})
    assert fresh.req("GET", "/approvals", "u-mgr-fin").json() == {"items": [b]}
    for u in (SUBMITTER, VP, CEO, "u-mgr-zero"):
        assert fresh.req("GET", "/approvals", u).json() == {"items": []}
    assert events(fresh, d["id"], CEO)[0]["assigned_to"] is None


def test_spec003_ac3_approvals_list_follows_escalation_and_drops_final(fresh):
    """SPEC-003-AC3"""
    a = submit(fresh, amount="6000.00")
    b = submit(fresh, amount="10.00")
    approve(fresh, a["id"], MGR)
    approve(fresh, b["id"], MGR)
    assert fresh.req("GET", "/approvals", MGR).json() == {"items": []}
    items = fresh.req("GET", "/approvals", VP).json()["items"]
    assert [i["id"] for i in items] == [a["id"]]
    assert items[0]["current_approver_id"] == VP


def test_spec003_ac3_approve_within_limit(svc):
    """SPEC-003-AC3"""
    e = submit(svc, amount="100.00")
    r = approve(svc, e["id"], MGR)
    assert r.status_code == 200
    assert r.json() == {**e, "status": "approved", "current_approver_id": None,
                        "approvals": [MGR]}  # SPEC-004: approvals field
    assert strip_at(events(svc, e["id"], SUBMITTER)) == [
        ev(1, "submitted", SUBMITTER, None, "pending", MGR),
        ev(2, "approved", MGR, "pending", "approved", None)]
    assert svc.req("GET", f"/expenses/{e['id']}", SUBMITTER).json() == r.json()


def test_spec003_ac3_approve_exactly_at_limit(svc):
    """SPEC-003-AC3: 5000.00 USD equals mgr-eng's limit -> within limit (no escalation).
    SPEC-004: 5000.00 needs two approvals, so this is the first approval; vp-ops finalises."""
    e = submit(svc, amount="5000.00")
    r = approve(svc, e["id"], MGR)
    assert r.status_code == 200
    assert r.json()["status"] == "pending" and r.json()["current_approver_id"] == VP
    assert r.json()["approvals"] == [MGR]
    r = approve(svc, e["id"], VP)
    assert r.json()["status"] == "approved" and r.json()["current_approver_id"] is None


def test_spec003_ac3_exact_amount_over_limit_though_display_equals_limit(svc):
    """SPEC-003-AC3: 4629.63 EUR = exact 5000.0004, displayed 5000.00 -> escalates."""
    e = submit(svc, amount="4629.63", currency="EUR")
    assert e["amount_usd"] == "5000.00"
    r = approve(svc, e["id"], MGR)
    assert r.status_code == 200
    assert r.json()["status"] == "pending" and r.json()["current_approver_id"] == VP
    assert r.json()["amount_usd"] == "5000.00"
    assert strip_at(events(svc, e["id"], SUBMITTER))[1] == ev(
        2, "escalated", MGR, "pending", "pending", VP)


def test_spec003_ac3_converted_amount_just_under_limit_is_within(svc):
    """SPEC-003-AC3: 4629.62 EUR = exact 4999.9896 <= 5000."""
    e = submit(svc, amount="4629.62", currency="EUR")
    r = approve(svc, e["id"], MGR)   # SPEC-004: within limit = first of two approvals
    assert (r.json()["status"], r.json()["current_approver_id"]) == ("pending", VP)
    assert r.json()["approvals"] == [MGR]
    assert approve(svc, e["id"], VP).json()["status"] == "approved"


def test_spec003_ac3_escalation_over_two_levels(svc):
    """SPEC-003-AC3"""
    e = submit(svc, amount="6000.00")
    r1 = approve(svc, e["id"], MGR)
    assert r1.status_code == 200
    assert r1.json() == {**e, "current_approver_id": VP}
    # SPEC-004: 6000.00 needs two approvals: vp-ops first, ceo second.
    r2 = approve(svc, e["id"], VP)
    assert r2.json() == {**e, "current_approver_id": CEO, "approvals": [VP]}
    r3 = approve(svc, e["id"], CEO)
    assert r3.json() == {**e, "status": "approved", "current_approver_id": None,
                         "approvals": [VP, CEO]}
    assert strip_at(events(svc, e["id"], SUBMITTER)) == [
        ev(1, "submitted", SUBMITTER, None, "pending", MGR),
        ev(2, "escalated", MGR, "pending", "pending", VP),
        ev(3, "first_approval", VP, "pending", "pending", CEO),
        ev(4, "approved", CEO, "pending", "approved", None)]


def test_spec003_ac3_escalation_over_three_levels(svc):
    """SPEC-003-AC3"""
    e = submit(svc, amount="30000.00")
    assert approve(svc, e["id"], MGR).json()["current_approver_id"] == VP
    assert approve(svc, e["id"], VP).json()["current_approver_id"] == CEO
    # SPEC-004: the ceo is within limit but has no manager, so cannot give the first of
    # two approvals (contracts/SPEC-004-delta.md E4): 403, nothing changes.
    err(approve(svc, e["id"], CEO), 403, "forbidden")
    assert [x["event"] for x in events(svc, e["id"], SUBMITTER)] == [
        "submitted", "escalated", "escalated"]


def test_spec003_ac3_zero_limit_approver_escalates(svc):
    """SPEC-003-AC3: u-mgr-zero (limit 0) cannot approve even 0.01."""
    e = submit(svc, user="u-emp-06", amount="0.01")
    assert e["current_approver_id"] == "u-mgr-zero"
    r = approve(svc, e["id"], "u-mgr-zero")
    assert r.status_code == 200
    assert r.json()["status"] == "pending" and r.json()["current_approver_id"] == MGR
    assert approve(svc, e["id"], MGR).json()["status"] == "approved"
    assert strip_at(events(svc, e["id"], "u-emp-06")) == [
        ev(1, "submitted", "u-emp-06", None, "pending", "u-mgr-zero"),
        ev(2, "escalated", "u-mgr-zero", "pending", "pending", MGR),
        ev(3, "approved", MGR, "pending", "approved", None)]


def test_spec003_ac3_no_manager_not_within_limit_is_forbidden(svc):
    """SPEC-003-AC3: ceo (limit 100000.00, no manager) cannot approve 100000.01."""
    e = submit(svc, amount="100000.01")
    approve(svc, e["id"], MGR)
    approve(svc, e["id"], VP)
    before = (svc.req("GET", f"/expenses/{e['id']}", CEO).json(),
              events(svc, e["id"], CEO))
    err(approve(svc, e["id"], CEO), 403, "forbidden")
    after = (svc.req("GET", f"/expenses/{e['id']}", CEO).json(),
             events(svc, e["id"], CEO))
    assert before == after
    assert after[0]["status"] == "pending" and after[0]["current_approver_id"] == CEO
    assert len(after[1]) == 3
    # the ceo can still reject it
    assert reject(svc, e["id"], CEO, {"reason": "too big"}).status_code == 200


def test_spec003_ac3_no_manager_exactly_at_limit_approves(svc):
    """SPEC-003-AC3"""
    e = submit(svc, amount="100000.00")
    approve(svc, e["id"], MGR)
    approve(svc, e["id"], VP)
    # SPEC-004: exactly at the ceo's limit is within limit, but the ceo has no manager
    # to be the second approver of a two-approval expense -> 403.
    err(approve(svc, e["id"], CEO), 403, "forbidden")
    assert svc.req("GET", f"/expenses/{e['id']}", CEO).json()["status"] == "pending"


def test_spec003_ac3_reject(svc):
    """SPEC-003-AC3"""
    e = submit(svc)
    reason = "  Not a business expense  "
    r = reject(svc, e["id"], MGR, {"reason": reason, "extra": 1})
    assert r.status_code == 200
    assert r.json() == {**e, "status": "rejected", "current_approver_id": None,
                        "rejection_reason": reason}
    assert strip_at(events(svc, e["id"], SUBMITTER)) == [
        ev(1, "submitted", SUBMITTER, None, "pending", MGR),
        ev(2, "rejected", MGR, "pending", "rejected", None, reason)]
    assert svc.req("GET", "/approvals", MGR).json()["items"] == [] or all(
        i["id"] != e["id"] for i in svc.req("GET", "/approvals", MGR).json()["items"])


def test_spec003_ac3_reject_regardless_of_limits(svc):
    """SPEC-003-AC3: zero-limit approver can reject; reject after escalation."""
    e = submit(svc, user="u-emp-06", amount="9999.00")
    assert reject(svc, e["id"], "u-mgr-zero", {"reason": "no"}).json()["status"] == "rejected"
    f = submit(svc, amount="6000.00")
    approve(svc, f["id"], MGR)
    r = reject(svc, f["id"], VP, {"reason": "r" * 500})
    assert r.status_code == 200 and r.json()["rejection_reason"] == "r" * 500
    assert [x["event"] for x in events(svc, f["id"], SUBMITTER)] == [
        "submitted", "escalated", "rejected"]


@pytest.mark.parametrize("amount,currency,approver_user,submitter", [
    ("50.00", "USD", MGR, SUBMITTER),            # below 100.00
    ("999.99", "USD", MGR, SUBMITTER),           # just below the SPEC-004 threshold
])
def test_spec003_ac3_single_within_limit_approval_finalises_below_threshold(
        svc, amount, currency, approver_user, submitter):
    """SPEC-003-AC3: below the SPEC-004 threshold one within-limit approval finalises."""
    e = submit(svc, user=submitter, amount=amount, currency=currency)
    assert e["current_approver_id"] == approver_user
    r = approve(svc, e["id"], approver_user)
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    assert r.json()["current_approver_id"] is None
    assert [x["event"] for x in events(svc, e["id"], submitter)] == ["submitted", "approved"]


@pytest.mark.parametrize("amount,currency,first,second,submitter", [
    ("1500.00", "USD", MGR, VP, SUBMITTER),      # between 1000 and 5000
    ("1388.89", "EUR", MGR, VP, SUBMITTER),      # exact 1500.0012 USD
    ("6000.00", "USD", VP, CEO, MGR),            # above 5000, vp-ops limit 20000
    ("19999.99", "USD", VP, CEO, "u-mgr-fin"),
])
def test_spec003_ac3_two_within_limit_approvals_finalise_at_or_above_threshold(
        svc, amount, currency, first, second, submitter):
    """SPEC-003-AC3 as changed by SPEC-004: at or above the threshold it takes two."""
    e = submit(svc, user=submitter, amount=amount, currency=currency)
    assert e["current_approver_id"] == first
    r = approve(svc, e["id"], first)
    assert r.status_code == 200
    assert r.json()["status"] == "pending" and r.json()["current_approver_id"] == second
    r = approve(svc, e["id"], second)
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    assert r.json()["current_approver_id"] is None
    assert [x["event"] for x in events(svc, e["id"], submitter)] == [
        "submitted", "first_approval", "approved"]
