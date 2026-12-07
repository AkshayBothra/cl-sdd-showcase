"""Locks SPEC-002 AC1-AC4 (delta D3, D4, D6, D7 outcomes)."""
import pytest

from charlib import assert_error, assert_events, assert_expense

USD = {"currency": "USD"}


def sub(c, user, amount, currency="USD"):
    return c.submit(user, amount=amount, currency=currency)


def test_routing_to_submitters_manager(c):
    cases = {"u-emp-01": "u-mgr-eng", "u-emp-04": "u-mgr-fin", "u-emp-06": "u-mgr-zero",
             "u-mgr-eng": "u-vp-ops", "u-vp-ops": "u-ceo", "u-ceo": None}
    for user, mgr in cases.items():
        e = c.submit(user)
        assert_expense(e, current_approver_id=mgr, status="pending", rejection_reason=None)
        assert_events(c.history(e["id"], user), [("submitted", user, None, "pending", mgr, None)])


def test_approve_within_limit(c):
    e = sub(c, "u-emp-01", "100.00")
    st, b = c.approve(e["id"], "u-mgr-eng")
    assert st == 200
    assert_expense(b, id=e["id"], status="approved", current_approver_id=None,
                   rejection_reason=None, submitter_id="u-emp-01", amount="100.00")
    assert b["created_at"] == e["created_at"]
    assert c.call("GET", "/expenses/%d" % e["id"], "u-emp-01") == (200, b)
    assert_events(c.history(e["id"], "u-emp-01"), [
        ("submitted", "u-emp-01", None, "pending", "u-mgr-eng", None),
        ("approved", "u-mgr-eng", "pending", "approved", None, None)])


def test_approve_exactly_at_limit(c):
    # SPEC-004: both amounts are at or above the threshold, so within-limit is a first approval
    e = sub(c, "u-emp-01", "5000.00")
    st, b = c.approve(e["id"], "u-mgr-eng")
    assert st == 200
    assert_expense(b, status="pending", current_approver_id="u-vp-ops", approvals=["u-mgr-eng"])
    st, b = c.approve(e["id"], "u-vp-ops")
    assert_expense(b, status="approved", current_approver_id=None, approvals=["u-mgr-eng", "u-vp-ops"])
    e2 = sub(c, "u-emp-04", "2500.00")
    assert c.approve(e2["id"], "u-mgr-fin")[1]["status"] == "pending"
    assert c.approve(e2["id"], "u-vp-ops")[1]["status"] == "approved"


def test_one_cent_over_limit_escalates(c):
    e = sub(c, "u-emp-01", "5000.01")
    st, b = c.approve(e["id"], "u-mgr-eng")
    assert st == 200
    assert_expense(b, status="pending", current_approver_id="u-vp-ops")


def test_displayed_usd_equals_limit_but_exact_exceeds_escalates(c):
    # 4629.63 EUR -> exact 5000.0004 (shown 5000.00) is above u-mgr-eng's 5000.00 limit
    e = c.submit("u-emp-01", amount="4629.63", currency="EUR")
    assert e["amount_usd"] == "5000.00"
    st, b = c.approve(e["id"], "u-mgr-eng")
    assert st == 200
    assert_expense(b, status="pending", current_approver_id="u-vp-ops", amount_usd="5000.00")
    assert_events(c.history(e["id"], "u-emp-01"), [
        ("submitted", "u-emp-01", None, "pending", "u-mgr-eng", None),
        ("escalated", "u-mgr-eng", "pending", "pending", "u-vp-ops", None)])


def test_displayed_usd_equals_limit_but_exact_below_is_approved(c):
    # 416666.66 INR -> exact 4999.99992 (shown 5000.00) is within the limit
    e = c.submit("u-emp-01", amount="416666.66", currency="INR")
    assert e["amount_usd"] == "5000.00"
    assert c.approve(e["id"], "u-mgr-eng")[1]["status"] == "pending"   # SPEC-004: first approval
    assert c.approve(e["id"], "u-vp-ops")[1]["status"] == "approved"


def test_converted_amount_over_limit_by_rate(c):
    # 2315.00 GBP -> exact 2940.05; u-mgr-fin limit 2500.00 -> escalate
    e = c.submit("u-emp-04", amount="2315.00", currency="GBP")
    st, b = c.approve(e["id"], "u-mgr-fin")
    assert (st, b["status"], b["current_approver_id"]) == (200, "pending", "u-vp-ops")
    # 208333.33 INR -> exact 2499.99996 within 2500.00
    e = c.submit("u-emp-04", amount="208333.33", currency="INR")
    assert c.approve(e["id"], "u-mgr-fin")[1]["status"] == "pending"   # SPEC-004: first approval
    assert c.approve(e["id"], "u-vp-ops")[1]["status"] == "approved"


def test_escalation_over_two_levels_full_history(c):
    e = sub(c, "u-emp-01", "6000.00")
    st, b = c.approve(e["id"], "u-mgr-eng")
    assert (st, b["status"], b["current_approver_id"]) == (200, "pending", "u-vp-ops")
    st, b = c.approve(e["id"], "u-vp-ops")   # SPEC-004: first approval, second from u-ceo
    assert_expense(b, status="pending", current_approver_id="u-ceo", approvals=["u-vp-ops"])
    st, b = c.approve(e["id"], "u-ceo")
    assert_expense(b, status="approved", current_approver_id=None, approvals=["u-vp-ops", "u-ceo"])
    assert_events(c.history(e["id"], "u-emp-01"), [
        ("submitted", "u-emp-01", None, "pending", "u-mgr-eng", None),
        ("escalated", "u-mgr-eng", "pending", "pending", "u-vp-ops", None),
        ("first_approval", "u-vp-ops", "pending", "pending", "u-ceo", None),
        ("approved", "u-ceo", "pending", "approved", None, None)])


def test_escalation_over_three_levels(c):
    e = sub(c, "u-emp-01", "30000.00")
    assert c.approve(e["id"], "u-mgr-eng")[1]["current_approver_id"] == "u-vp-ops"
    assert c.approve(e["id"], "u-vp-ops")[1]["current_approver_id"] == "u-ceo"
    # SPEC-004: u-ceo is within limit but has no manager, so cannot give the first approval
    before = c.snapshot(e["id"], "u-emp-01")
    assert_error(c.approve(e["id"], "u-ceo"), 403, "forbidden")
    assert c.snapshot(e["id"], "u-emp-01") == before
    assert [h["event"] for h in before[1]] == ["submitted", "escalated", "escalated"]


def test_zero_limit_approver_escalates_everything(c):
    e = sub(c, "u-emp-06", "0.01")
    st, b = c.approve(e["id"], "u-mgr-zero")
    assert (st, b["status"], b["current_approver_id"]) == (200, "pending", "u-mgr-eng")
    assert c.approve(e["id"], "u-mgr-eng")[1]["status"] == "approved"
    assert_events(c.history(e["id"], "u-emp-06"), [
        ("submitted", "u-emp-06", None, "pending", "u-mgr-zero", None),
        ("escalated", "u-mgr-zero", "pending", "pending", "u-mgr-eng", None),
        ("approved", "u-mgr-eng", "pending", "approved", None, None)])


def test_zero_limit_approver_tiny_converted_amount_still_escalates(c):
    e = c.submit("u-emp-06", amount="0.04", currency="INR")   # exact 0.00048, shown 0.00
    assert e["amount_usd"] == "0.00"
    b = c.approve(e["id"], "u-mgr-zero")[1]
    assert (b["status"], b["current_approver_id"]) == ("pending", "u-mgr-eng")


def test_approver_without_manager_not_within_limit_is_refused(c):
    e = sub(c, "u-vp-ops", "100000.01")
    before = c.snapshot(e["id"], "u-vp-ops")
    assert_error(c.approve(e["id"], "u-ceo"), 403, "forbidden")
    assert c.snapshot(e["id"], "u-vp-ops") == before
    assert before[0]["current_approver_id"] == "u-ceo"
    assert len(before[1]) == 1


def test_approver_without_manager_at_exact_limit_approves(c):
    # SPEC-004: within limit but no manager for the second approver -> refused (E4)
    e = sub(c, "u-vp-ops", "100000.00")
    before = c.snapshot(e["id"], "u-vp-ops")
    assert_error(c.approve(e["id"], "u-ceo"), 403, "forbidden")
    assert c.snapshot(e["id"], "u-vp-ops") == before


def test_approver_without_manager_can_still_reject_over_limit(c):
    e = sub(c, "u-vp-ops", "999999999.99")
    st, b = c.reject(e["id"], "u-ceo", "too big")
    assert (st, b["status"], b["rejection_reason"]) == (200, "rejected", "too big")


def test_reject_outcome_and_history(c):
    e = sub(c, "u-emp-01", "50.00")
    st, b = c.reject(e["id"], "u-mgr-eng", "  Not allowed é ")
    assert st == 200
    assert_expense(b, id=e["id"], status="rejected", current_approver_id=None,
                   rejection_reason="  Not allowed é ", amount="50.00")
    assert c.call("GET", "/expenses/%d" % e["id"], "u-emp-01") == (200, b)
    assert_events(c.history(e["id"], "u-emp-01"), [
        ("submitted", "u-emp-01", None, "pending", "u-mgr-eng", None),
        ("rejected", "u-mgr-eng", "pending", "rejected", None, "  Not allowed é ")])


def test_reject_after_escalation_by_next_approver(c):
    e = sub(c, "u-emp-01", "6000.00")
    c.approve(e["id"], "u-mgr-eng")
    st, b = c.reject(e["id"], "u-vp-ops", "r")
    assert (st, b["status"], b["current_approver_id"], b["rejection_reason"]) == (200, "rejected", None, "r")
    assert_events(c.history(e["id"], "u-vp-ops"), [
        ("submitted", "u-emp-01", None, "pending", "u-mgr-eng", None),
        ("escalated", "u-mgr-eng", "pending", "pending", "u-vp-ops", None),
        ("rejected", "u-vp-ops", "pending", "rejected", None, "r")])


def test_reject_reason_bounds_and_extra_fields(c):
    e1 = sub(c, "u-emp-01", "1.00")
    st, b = c.call("POST", "/expenses/%d/reject" % e1["id"], "u-mgr-eng",
                   {"reason": "x" * 500, "other": 1})
    assert st == 200 and b["rejection_reason"] == "x" * 500
    e2 = sub(c, "u-emp-01", "1.00")
    assert c.reject(e2["id"], "u-mgr-eng", "\U0001F600" * 500)[0] == 200
    e3 = sub(c, "u-emp-01", "1.00")
    assert c.reject(e3["id"], "u-mgr-eng", "a")[1]["rejection_reason"] == "a"


def test_reject_without_manager_over_zero_limit_user(c):
    e = sub(c, "u-emp-06", "9999.00")
    assert c.reject(e["id"], "u-mgr-zero")[1]["status"] == "rejected"


@pytest.mark.parametrize("amount,cur", [
    ("50.00", "USD"),            # below 100.00 USD
    ("99.99", "USD"),
    ("999.99", "USD"),           # SPEC-004: highest USD amounts below the threshold stay single-approval
    ("925.92", "EUR"),           # exact 999.9936
])
def test_single_within_limit_approval_finalises_small_and_mid_amounts(c, amount, cur):
    e = c.submit("u-emp-01", amount=amount, currency=cur)
    st, b = c.approve(e["id"], "u-mgr-eng")
    assert (st, b["status"], b["current_approver_id"]) == (200, "approved", None)
    assert [h["event"] for h in c.history(e["id"], "u-emp-01")] == ["submitted", "approved"]


@pytest.mark.parametrize("amount,cur", [
    ("5000.01", "USD"),
    ("8000.00", "USD"),
    ("15000.00", "USD"),
    ("18518.52", "EUR"),         # exact 20000.0016 -> over vp limit; use below
])
def test_single_within_limit_approval_finalises_amounts_above_5000(c, amount, cur):
    # submitted by u-mgr-eng so the first approver is u-vp-ops (limit 20000.00)
    if cur == "EUR":
        amount, cur = "18518.51", "EUR"   # exact 19999.9908
    e = c.submit("u-mgr-eng", amount=amount, currency=cur)
    st, b = c.approve(e["id"], "u-vp-ops")   # SPEC-004: first of two approvals
    assert (st, b["status"], b["current_approver_id"]) == (200, "pending", "u-ceo")
    st, b = c.approve(e["id"], "u-ceo")
    assert (st, b["status"], b["current_approver_id"]) == (200, "approved", None)
    assert [h["event"] for h in c.history(e["id"], "u-mgr-eng")] == [
        "submitted", "first_approval", "approved"]


def test_single_approval_finalises_over_5000_from_regular_employee_chain(c):
    # SPEC-004: u-mgr-eng escalates; u-vp-ops's approval is only the first, u-ceo gives the second.
    e = sub(c, "u-emp-01", "5000.01")
    c.approve(e["id"], "u-mgr-eng")
    assert c.approve(e["id"], "u-vp-ops")[1]["status"] == "pending"
    assert c.approve(e["id"], "u-ceo")[1]["status"] == "approved"
