"""Locks SPEC-002 AC1-AC4 (delta D3, D4, D6 outcomes, D7)."""
import re

import pytest

from conftest import TS_RE


def events(svc, uid, eid):
    st, a = svc.audit(uid, eid)
    assert st == 200
    ats = [e["at"] for e in a["items"]]
    assert all(re.match(TS_RE, t) for t in ats) and ats == sorted(ats)
    return [(e["seq"], e["event"], e["actor_id"], e["from_status"], e["to_status"], e["assigned_to"], e["reason"])
            for e in a["items"]]


def pending_ids(svc, uid):
    return [e["id"] for e in svc.req("GET", "/approvals", uid)[1]["items"]]


def test_routing_at_submission(svc):
    cases = {"u-emp-01": "u-mgr-eng", "u-emp-04": "u-mgr-fin", "u-emp-06": "u-mgr-zero",
             "u-mgr-eng": "u-vp-ops", "u-vp-ops": "u-ceo", "u-ceo": None}
    for sub, mgr in cases.items():
        b = svc.new(sub)
        assert b["status"] == "pending" and b["current_approver_id"] == mgr
        assert b["rejection_reason"] is None
        assert events(svc, sub, b["id"]) == [(1, "submitted", sub, None, "pending", mgr, None)]


def test_approvals_listing(svc):
    e1 = svc.new("u-emp-01")
    e2 = svc.new("u-emp-04")
    e3 = svc.new("u-emp-02")
    e4 = svc.new("u-ceo")
    assert svc.req("GET", "/approvals", "u-mgr-eng") == (200, {"items": [e1, e3]})
    assert svc.req("GET", "/approvals", "u-mgr-fin") == (200, {"items": [e2]})
    for u in ("u-ceo", "u-emp-01", "u-vp-ops"):
        assert svc.req("GET", "/approvals", u) == (200, {"items": []})
    assert e4["current_approver_id"] is None


def test_approvals_follows_escalation_and_finality(svc):
    e1 = svc.new("u-emp-01", amount="6000.00")
    e2 = svc.new("u-emp-01", amount="10.00")
    e3 = svc.new("u-emp-01", amount="10.00")
    assert pending_ids(svc, "u-mgr-eng") == [1, 2, 3]
    svc.approve("u-mgr-eng", e1["id"])          # escalates
    svc.approve("u-mgr-eng", e2["id"])          # approves
    svc.reject("u-mgr-eng", e3["id"], "x")      # rejects
    assert pending_ids(svc, "u-mgr-eng") == []
    assert pending_ids(svc, "u-vp-ops") == [1]


def test_approve_within_limit(svc):
    e = svc.new("u-emp-01", amount="100.00")
    st, b = svc.approve("u-mgr-eng", e["id"])
    assert st == 200
    assert set(b) == set(e)
    assert b["status"] == "approved" and b["current_approver_id"] is None and b["rejection_reason"] is None
    for k in ("id", "submitter_id", "amount", "currency", "amount_usd", "category", "description", "created_at"):
        assert b[k] == e[k]
    assert svc.get("u-emp-01", e["id"]) == (200, b)
    assert events(svc, "u-emp-01", e["id"]) == [
        (1, "submitted", "u-emp-01", None, "pending", "u-mgr-eng", None),
        (2, "approved", "u-mgr-eng", "pending", "approved", None, None)]


def test_approve_ignores_request_body(svc):
    e = svc.new("u-emp-01")
    st, b = svc.req("POST", "/expenses/%d/approve" % e["id"], "u-mgr-eng", raw=b"not json {{")
    assert st == 200 and b["status"] == "approved"


def test_approve_at_exactly_the_limit(svc):
    e = svc.new("u-emp-01", amount="5000.00")
    st, b = svc.approve("u-mgr-eng", e["id"])
    assert st == 200 and b["status"] == "approved"
    f = svc.new("u-emp-04", amount="2500.00")
    assert svc.approve("u-mgr-fin", f["id"])[1]["status"] == "approved"


def test_one_cent_over_limit_escalates(svc):
    e = svc.new("u-emp-01", amount="5000.01")
    st, b = svc.approve("u-mgr-eng", e["id"])
    assert st == 200 and b["status"] == "pending" and b["current_approver_id"] == "u-vp-ops"


def test_displayed_usd_equals_limit_but_exact_exceeds(svc):
    e = svc.new("u-emp-01", amount="4629.63", currency="EUR")   # exact 5000.0004
    assert e["amount_usd"] == "5000.00"
    st, b = svc.approve("u-mgr-eng", e["id"])
    assert st == 200 and b["status"] == "pending" and b["current_approver_id"] == "u-vp-ops"
    assert b["amount_usd"] == "5000.00"
    assert events(svc, "u-emp-01", e["id"])[1] == (2, "escalated", "u-mgr-eng", "pending", "pending", "u-vp-ops", None)
    st, b = svc.approve("u-vp-ops", e["id"])
    assert st == 200 and b["status"] == "approved"


def test_exact_below_limit_approves(svc):
    e = svc.new("u-emp-01", amount="4629.62", currency="EUR")   # exact 4999.9896
    assert e["amount_usd"] == "4999.99"
    assert svc.approve("u-mgr-eng", e["id"])[1]["status"] == "approved"


def test_escalation_over_two_levels(svc):
    e = svc.new("u-emp-01", amount="25000.00")
    st, b = svc.approve("u-mgr-eng", e["id"])
    assert st == 200 and b["status"] == "pending" and b["current_approver_id"] == "u-vp-ops"
    assert b["rejection_reason"] is None
    st, b = svc.approve("u-vp-ops", e["id"])
    assert st == 200 and b["status"] == "pending" and b["current_approver_id"] == "u-ceo"
    st, b = svc.approve("u-ceo", e["id"])
    assert st == 200 and b["status"] == "approved" and b["current_approver_id"] is None
    assert events(svc, "u-emp-01", e["id"]) == [
        (1, "submitted", "u-emp-01", None, "pending", "u-mgr-eng", None),
        (2, "escalated", "u-mgr-eng", "pending", "pending", "u-vp-ops", None),
        (3, "escalated", "u-vp-ops", "pending", "pending", "u-ceo", None),
        (4, "approved", "u-ceo", "pending", "approved", None, None)]


def test_illustrative_history_6000(svc):
    e = svc.new("u-emp-01", amount="6000.00")
    svc.approve("u-mgr-eng", e["id"])
    svc.approve("u-vp-ops", e["id"])
    assert [x[1] for x in events(svc, "u-emp-01", e["id"])] == ["submitted", "escalated", "approved"]


def test_zero_limit_approver_escalates_anything(svc):
    e = svc.new("u-emp-06", amount="0.01")
    assert e["current_approver_id"] == "u-mgr-zero"
    st, b = svc.approve("u-mgr-zero", e["id"])
    assert st == 200 and b["status"] == "pending" and b["current_approver_id"] == "u-mgr-eng"
    st, b = svc.approve("u-mgr-eng", e["id"])
    assert st == 200 and b["status"] == "approved"
    assert [x[1:3] for x in events(svc, "u-emp-06", e["id"])] == [
        ("submitted", "u-emp-06"), ("escalated", "u-mgr-zero"), ("approved", "u-mgr-eng")]


def test_zero_limit_approver_can_reject(svc):
    e = svc.new("u-emp-07")
    st, b = svc.reject("u-mgr-zero", e["id"], "too much")
    assert st == 200 and b["status"] == "rejected"


def test_top_without_limit_cannot_approve(svc):
    e = svc.new("u-vp-ops", amount="100000.01")
    assert e["current_approver_id"] == "u-ceo"
    before = svc.snapshot(e["id"])
    st, b = svc.approve("u-ceo", e["id"])
    assert st == 403 and b["error"]["code"] == "forbidden" and b["error"]["field"] is None
    assert svc.snapshot(e["id"]) == before
    assert svc.approve("u-ceo", e["id"])[0] == 403
    # reject is still allowed
    assert svc.reject("u-ceo", e["id"], "too big")[0] == 200


def test_top_at_limit_can_approve(svc):
    e = svc.new("u-vp-ops", amount="100000.00")
    st, b = svc.approve("u-ceo", e["id"])
    assert st == 200 and b["status"] == "approved"


def test_escalate_to_top_then_refused(svc):
    e = svc.new("u-emp-01", amount="200000.00")
    svc.approve("u-mgr-eng", e["id"])
    svc.approve("u-vp-ops", e["id"])
    before = svc.snapshot(e["id"])
    assert svc.approve("u-ceo", e["id"])[0] == 403
    assert svc.snapshot(e["id"]) == before
    assert [x[1] for x in events(svc, "u-ceo", e["id"])] == ["submitted", "escalated", "escalated"]


@pytest.mark.parametrize("amount,currency,approver,submitter", [
    ("50.00", "USD", "u-mgr-eng", "u-emp-01"),       # below 100 USD
    ("99.99", "USD", "u-mgr-eng", "u-emp-01"),
    ("1000.00", "USD", "u-mgr-eng", "u-emp-01"),
    ("1000.01", "USD", "u-mgr-eng", "u-emp-01"),     # between 1000 and 5000
    ("2000.00", "USD", "u-mgr-eng", "u-emp-01"),
    ("4999.99", "USD", "u-mgr-eng", "u-emp-01"),
    ("2500.00", "USD", "u-mgr-fin", "u-emp-04"),
    ("5000.01", "USD", "u-vp-ops", "u-mgr-eng"),     # above 5000
    ("6000.00", "USD", "u-vp-ops", "u-mgr-fin"),
    ("20000.00", "USD", "u-vp-ops", "u-mgr-eng"),
    ("15000.00", "EUR", "u-vp-ops", "u-mgr-eng"),    # 16200 USD
])
def test_single_approval_finalises_any_amount(svc, amount, currency, approver, submitter):
    e = svc.new(submitter, amount=amount, currency=currency)
    assert e["current_approver_id"] == approver
    st, b = svc.approve(approver, e["id"])
    assert st == 200 and b["status"] == "approved" and b["current_approver_id"] is None
    assert [x[1] for x in events(svc, submitter, e["id"])] == ["submitted", "approved"]


def test_currency_conversion_used_for_limit(svc):
    e = svc.new("u-emp-01", amount="3937.01", currency="GBP")    # 5000.0027 USD -> escalate
    assert svc.approve("u-mgr-eng", e["id"])[1]["current_approver_id"] == "u-vp-ops"
    f = svc.new("u-emp-01", amount="3937.00", currency="GBP")    # 4999.99 -> approve
    assert svc.approve("u-mgr-eng", f["id"])[1]["status"] == "approved"
    g = svc.new("u-emp-01", amount="500000.00", currency="INR")  # 6000 USD
    assert svc.approve("u-mgr-eng", g["id"])[1]["current_approver_id"] == "u-vp-ops"


def test_reject(svc):
    e = svc.new("u-emp-01")
    reason = "  Not allowed é \n"
    st, b = svc.reject("u-mgr-eng", e["id"], reason)
    assert st == 200
    assert b["status"] == "rejected" and b["current_approver_id"] is None and b["rejection_reason"] == reason
    assert svc.get("u-emp-01", e["id"]) == (200, b)
    assert events(svc, "u-emp-01", e["id"]) == [
        (1, "submitted", "u-emp-01", None, "pending", "u-mgr-eng", None),
        (2, "rejected", "u-mgr-eng", "pending", "rejected", None, reason)]
    assert pending_ids(svc, "u-mgr-eng") == []


def test_reject_ignores_limits_and_other_fields(svc):
    e = svc.new("u-emp-01", amount="99999.00")
    st, b = svc.req("POST", "/expenses/%d/reject" % e["id"], "u-mgr-eng",
                    {"reason": "x" * 500, "other": 1})
    assert st == 200 and b["rejection_reason"] == "x" * 500


def test_reject_after_escalation(svc):
    e = svc.new("u-emp-01", amount="6000.00")
    svc.approve("u-mgr-eng", e["id"])
    st, b = svc.reject("u-vp-ops", e["id"], "no")
    assert st == 200 and b["status"] == "rejected"
    assert [x[1] for x in events(svc, "u-emp-01", e["id"])] == ["submitted", "escalated", "rejected"]
    assert events(svc, "u-emp-01", e["id"])[2][2] == "u-vp-ops"


@pytest.mark.parametrize("body", [
    {"reason": "x" * 500}, {"reason": "\U0001F600" * 500}, {"reason": " a "}, {"reason": "a"},
])
def test_valid_reasons(svc, body):
    e = svc.new("u-emp-01")
    st, b = svc.req("POST", "/expenses/%d/reject" % e["id"], "u-mgr-eng", body)
    assert st == 200 and b["rejection_reason"] == body["reason"]
