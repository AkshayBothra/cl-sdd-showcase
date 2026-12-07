"""SPEC-003 AC3 (locks SPEC-002 AC1-AC4): routing, approval, escalation, rejection."""
import pytest

from char_support import (CEO, EMP1, EMP2, EMP4, EMP5, EMP6, MGR_ENG, MGR_FIN, MGR_ZERO, VP,
                          assert_err, assert_events, assert_expense, svc)  # noqa: F401


def test_SPEC_003_AC3_routing_and_approvals_list(svc):
    a = svc.submit(EMP1)
    b = svc.submit(EMP2)
    c = svc.submit(EMP4)
    assert [x["current_approver_id"] for x in (a, b, c)] == [MGR_ENG, MGR_ENG, MGR_FIN]
    assert_expense(a, rejection_reason=None, status="pending")
    st, out = svc.req("GET", "/approvals", MGR_ENG)
    assert st == 200 and out == {"items": [a, b]}
    assert svc.req("GET", "/approvals", MGR_FIN)[1] == {"items": [c]}
    for u in (EMP1, VP, CEO):
        assert svc.req("GET", "/approvals", u) == (200, {"items": []})
    svc.act(a["id"], MGR_ENG, "approve")
    assert svc.req("GET", "/approvals", MGR_ENG)[1] == {"items": [b]}


def test_SPEC_003_AC3_submitter_without_manager(svc):
    e = svc.submit(CEO)
    assert_expense(e, status="pending", current_approver_id=None)
    assert_events(svc.audit(e["id"], CEO), [("submitted", CEO, None, "pending", None, None)])
    for u in (MGR_ENG, VP, CEO):
        assert svc.req("GET", "/approvals", u) == (200, {"items": []})


@pytest.mark.parametrize("amount", ["999.99", "10.00"])
def test_SPEC_003_AC3_approve_within_and_equal_to_limit(svc, amount):
    e = svc.submit(EMP1, amount=amount)
    st, out = svc.act(e["id"], MGR_ENG, "approve")
    assert st == 200
    assert_expense(out, id=e["id"], status="approved", current_approver_id=None, rejection_reason=None,
                   amount=amount, amount_usd=amount, submitter_id=EMP1)
    assert svc.get(e["id"], EMP1) == out
    assert_events(svc.audit(e["id"], EMP1), [
        ("submitted", EMP1, None, "pending", MGR_ENG, None),
        ("approved", MGR_ENG, "pending", "approved", None, None)])
    assert svc.req("GET", "/approvals", MGR_ENG)[1] == {"items": []}


@pytest.mark.parametrize("amount", ["5000.00", "4999.99"])
def test_SPEC_003_AC3_approve_within_and_equal_to_limit_two_level(svc, amount):
    # changed by SPEC-004: at or above the threshold the first within-limit approval does not finalise
    e = svc.submit(EMP1, amount=amount)
    st, out = svc.act(e["id"], MGR_ENG, "approve")
    assert st == 200
    assert_expense(out, id=e["id"], status="pending", current_approver_id=VP, rejection_reason=None,
                   amount=amount, amount_usd=amount, submitter_id=EMP1, approvals_required=2,
                   approvals=[MGR_ENG])
    st, out = svc.act(e["id"], VP, "approve")
    assert st == 200 and out["status"] == "approved" and out["approvals"] == [MGR_ENG, VP]
    assert_events(svc.audit(e["id"], EMP1), [
        ("submitted", EMP1, None, "pending", MGR_ENG, None),
        ("first_approval", MGR_ENG, "pending", "pending", VP, None),
        ("approved", VP, "pending", "approved", None, None)])


def test_SPEC_003_AC3_approve_body_is_ignored(svc):
    e = svc.submit(EMP1)
    st, out = svc.act(e["id"], MGR_ENG, "approve", raw=b"garbage{")
    assert st == 200 and out["status"] == "approved"


def test_SPEC_003_AC3_escalation_over_two_levels(svc):
    e = svc.submit(EMP1, amount="5000.01")
    i = e["id"]
    st, out = svc.act(i, MGR_ENG, "approve")
    assert st == 200
    assert_expense(out, status="pending", current_approver_id=VP, rejection_reason=None)
    assert svc.req("GET", "/approvals", MGR_ENG)[1] == {"items": []}
    assert svc.req("GET", "/approvals", VP)[1] == {"items": [out]}
    # changed by SPEC-004: 5000.01 needs two approvals; VP's is the first, CEO's the second
    st, out = svc.act(i, VP, "approve")
    assert st == 200
    assert_expense(out, status="pending", current_approver_id=CEO, approvals=[VP])
    st, out = svc.act(i, CEO, "approve")
    assert st == 200
    assert_expense(out, status="approved", current_approver_id=None, approvals=[VP, CEO])
    assert_events(svc.audit(i, EMP1), [
        ("submitted", EMP1, None, "pending", MGR_ENG, None),
        ("escalated", MGR_ENG, "pending", "pending", VP, None),
        ("first_approval", VP, "pending", "pending", CEO, None),
        ("approved", CEO, "pending", "approved", None, None)])


def test_SPEC_003_AC3_escalation_over_three_levels(svc):
    e = svc.submit(EMP1, amount="20000.01")
    i = e["id"]
    assert svc.act(i, MGR_ENG, "approve")[1]["current_approver_id"] == VP
    assert svc.act(i, VP, "approve")[1]["current_approver_id"] == CEO
    # changed by SPEC-004: CEO is within limit but has no manager for a second approval -> 403
    before = svc.snap(i, CEO)
    assert_err(svc.act(i, CEO, "approve"), 403, "forbidden")
    assert svc.snap(i, CEO) == before
    assert [x["event"] for x in svc.audit(i, EMP1)] == ["submitted", "escalated", "escalated"]


def test_SPEC_003_AC3_zero_limit_approver_escalates(svc):
    e = svc.submit(EMP6, amount="0.01")
    assert e["current_approver_id"] == MGR_ZERO
    st, out = svc.act(e["id"], MGR_ZERO, "approve")
    assert st == 200
    assert_expense(out, status="pending", current_approver_id=MGR_ENG)
    st, out = svc.act(e["id"], MGR_ENG, "approve")
    assert st == 200 and out["status"] == "approved"
    assert_events(svc.audit(e["id"], EMP6), [
        ("submitted", EMP6, None, "pending", MGR_ZERO, None),
        ("escalated", MGR_ZERO, "pending", "pending", MGR_ENG, None),
        ("approved", MGR_ENG, "pending", "approved", None, None)])


def test_SPEC_003_AC3_displayed_usd_equals_limit_but_exact_exceeds(svc):
    # 208333.67 INR = exact 2500.00404 USD, shown "2500.00"; mgr-fin limit is 2500.00 -> escalates.
    e = svc.submit(EMP5, amount="208333.67", currency="INR")
    assert e["amount_usd"] == "2500.00" and e["current_approver_id"] == MGR_FIN
    st, out = svc.act(e["id"], MGR_FIN, "approve")
    assert st == 200
    assert_expense(out, status="pending", current_approver_id=VP, amount_usd="2500.00")
    assert svc.audit(e["id"], EMP5)[1]["event"] == "escalated"


def test_SPEC_003_AC3_converted_amount_exactly_at_limit_is_approved(svc):
    # 2314.81 EUR = exact 2499.9948 USD <= 2500; and 2500.00 USD equal to limit.
    e = svc.submit(EMP5, amount="2314.81", currency="EUR")
    assert e["amount_usd"] == "2499.99"
    # changed by SPEC-004: within limit but >= threshold -> first approval, VP is second approver
    out = svc.act(e["id"], MGR_FIN, "approve")[1]
    assert out["status"] == "pending" and out["current_approver_id"] == VP and out["approvals"] == [MGR_FIN]
    e = svc.submit(EMP5, amount="2500.00")
    out = svc.act(e["id"], MGR_FIN, "approve")[1]
    assert out["status"] == "pending" and out["approvals"] == [MGR_FIN]
    e = svc.submit(EMP5, amount="2500.01")
    assert svc.act(e["id"], MGR_FIN, "approve")[1]["current_approver_id"] == VP


def test_SPEC_003_AC3_top_approver_not_within_limit_is_forbidden(svc):
    e = svc.submit(EMP1, amount="100000.01")
    i = e["id"]
    svc.act(i, MGR_ENG, "approve")
    svc.act(i, VP, "approve")
    before = svc.snap(i, CEO)
    assert_err(svc.act(i, CEO, "approve"), 403, "forbidden")
    assert svc.snap(i, CEO) == before
    assert before[0][1]["status"] == "pending" and before[0][1]["current_approver_id"] == CEO
    assert_expense(before[0][1])
    assert len(before[1][1]["items"]) == 3
    # a reject by the same approver is still allowed regardless of limits
    st, out = svc.reject(i, CEO, "too big")
    assert st == 200 and out["status"] == "rejected"


def test_SPEC_003_AC3_reject(svc):
    e = svc.submit(EMP1, amount="999999999.99")
    reason = "  Not allowed é  "
    st, out = svc.reject(e["id"], MGR_ENG, reason)
    assert st == 200
    assert_expense(out, id=e["id"], status="rejected", current_approver_id=None, rejection_reason=reason)
    assert svc.get(e["id"], EMP1) == out
    assert_events(svc.audit(e["id"], EMP1), [
        ("submitted", EMP1, None, "pending", MGR_ENG, None),
        ("rejected", MGR_ENG, "pending", "rejected", None, reason)])
    assert svc.req("GET", "/approvals", MGR_ENG)[1] == {"items": []}


def test_SPEC_003_AC3_reject_after_escalation_by_next_approver(svc):
    e = svc.submit(EMP1, amount="6000.00")
    svc.act(e["id"], MGR_ENG, "approve")
    st, out = svc.reject(e["id"], VP, "x" * 500)
    assert st == 200 and out["rejection_reason"] == "x" * 500
    assert_events(svc.audit(e["id"], EMP1), [
        ("submitted", EMP1, None, "pending", MGR_ENG, None),
        ("escalated", MGR_ENG, "pending", "pending", VP, None),
        ("rejected", VP, "pending", "rejected", None, "x" * 500)])


def test_SPEC_003_AC3_reject_ignores_extra_fields_and_content_type(svc):
    e = svc.submit(EMP1)
    st, out = svc.act(e["id"], MGR_ENG, "reject", data={"reason": "r", "other": 1})
    assert st == 200 and out["rejection_reason"] == "r"


@pytest.mark.parametrize("amount,currency,approver,submitter", [
    ("50.00", "USD", MGR_ENG, EMP1),            # below 100.00 USD
    ("99.99", "USD", MGR_ENG, EMP1),
])
def test_SPEC_003_AC3_single_within_limit_approval_finalises_any_amount(svc, amount, currency, approver, submitter):
    e = svc.submit(submitter, amount=amount, currency=currency)
    st, out = svc.act(e["id"], approver, "approve")
    assert st == 200 and out["status"] == "approved" and out["current_approver_id"] is None
    assert len(svc.audit(e["id"], submitter)) == 2


@pytest.mark.parametrize("amount,approver,submitter,second", [
    ("2000.00", MGR_ENG, EMP1, VP),             # changed by SPEC-004: first approval only
    ("1000.00", MGR_ENG, EMP1, VP),
    ("7000.00", VP, MGR_ENG, CEO),
    ("19999.99", VP, MGR_ENG, CEO),
    ("90000.00", CEO, VP, None),                # no manager: refused
])
def test_SPEC_003_AC3_at_or_above_threshold_first_approval_does_not_finalise(svc, amount, approver, submitter, second):
    e = svc.submit(submitter, amount=amount)
    if second is None:
        assert_err(svc.act(e["id"], approver, "approve"), 403, "forbidden")
        assert len(svc.audit(e["id"], submitter)) == 1
        return
    st, out = svc.act(e["id"], approver, "approve")
    assert st == 200 and out["status"] == "pending" and out["current_approver_id"] == second
    assert out["approvals"] == [approver] and len(svc.audit(e["id"], submitter)) == 2
