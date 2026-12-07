"""Adversarial black-box tests for SPEC-004. Chain observed: u-emp-01 -> u-mgr-eng -> u-vp-ops -> u-ceo."""
import os
import json
import urllib.request
import urllib.error
import pytest

B = os.environ.get("CL_SDD_BASE_URL")
pytestmark = pytest.mark.skipif(not B, reason="CL_SDD_BASE_URL unset")
EMP, MGR, VP, CEO = "u-emp-01", "u-mgr-eng", "u-vp-ops", "u-ceo"


def call(m, p, u=None, body=None):
    h = {"X-User-Id": u} if u else {}
    d = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(B + p, data=d, method=m, headers=h)
    try:
        x = urllib.request.urlopen(r, timeout=10)
        return x.status, json.loads(x.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def submit(u, amount, cur="USD"):
    s, e = call("POST", "/expenses", u, dict(amount=amount, currency=cur, category="travel", description="adv"))
    assert s == 201, e
    return e


def snap(i, u):
    return call("GET", "/expenses/%d" % i, u)[1], call("GET", "/expenses/%d/audit" % i, u)[1]


def evs(i, u=EMP):
    return [x["event"] for x in call("GET", "/expenses/%d/audit" % i, u)[1]["items"]]


def ap(i, u):
    return call("POST", "/expenses/%d/approve" % i, u)


def rj(i, u, body=None):
    return call("POST", "/expenses/%d/reject" % i, u, body if body is not None else dict(reason="x"))


@pytest.mark.parametrize("amt,cur,req", [("1000.00", "USD", 2), ("999.99", "USD", 1), ("925.93", "EUR", 2),
                                         ("925.92", "EUR", 1), ("1000.01", "USD", 2), ("0.01", "USD", 1),
                                         ("999999999.99", "INR", 2), ("83333.34", "INR", 2),
                                         ("83333.33", "INR", 1)])
def test_SPEC_004_AC1_threshold_boundaries(amt, cur, req):
    e = submit(EMP, amt, cur)
    assert e["approvals_required"] == req and e["approvals"] == []
    assert call("GET", "/expenses/%d" % e["id"], EMP)[1]["approvals_required"] == req
    assert call("GET", "/expenses", EMP)[1]["items"][-1]["approvals_required"] == req


def test_SPEC_004_AC2_AC3_full_flow():
    i = submit(EMP, "1500.00")["id"]
    s, r = ap(i, MGR)
    assert s == 200 and r["status"] == "pending" and r["approvals"] == [MGR] and r["current_approver_id"] == VP
    a = call("GET", "/expenses/%d/audit" % i, EMP)[1]["items"][-1]
    assert (a["event"], a["actor_id"], a["from_status"], a["to_status"], a["assigned_to"]) == (
        "first_approval", MGR, "pending", "pending", VP)
    s, r = ap(i, VP)
    assert s == 200 and r["status"] == "approved" and r["current_approver_id"] is None and r["approvals"] == [MGR, VP]
    a = call("GET", "/expenses/%d/audit" % i, EMP)[1]["items"][-1]
    assert (a["event"], a["actor_id"], a["assigned_to"]) == ("approved", VP, None)
    assert evs(i) == ["submitted", "first_approval", "approved"]
    for u in (MGR, VP):
        assert ap(i, u)[0] == 409
        assert rj(i, u)[0] == 409


def test_SPEC_004_AC4_escalation_not_approval():
    i = submit(EMP, "6000.00")["id"]
    s, r = ap(i, MGR)
    assert s == 200 and r["status"] == "pending" and r["current_approver_id"] == VP and r["approvals"] == []
    assert evs(i)[-1] == "escalated"
    s, r = ap(i, VP)
    assert r["approvals"] == [VP] and r["current_approver_id"] == CEO and evs(i)[-1] == "first_approval"
    s, r = ap(i, CEO)
    assert r["status"] == "approved" and r["approvals"] == [VP, CEO]


def test_SPEC_004_AC4_escalator_cannot_act_again():
    i = submit(EMP, "6000.00")["id"]
    ap(i, MGR)
    before = snap(i, EMP)
    assert ap(i, MGR)[0] == 403
    assert rj(i, MGR)[0] == 403
    assert snap(i, EMP) == before


def test_SPEC_004_AC5_first_approver_and_out_of_turn_403_then_reject():
    i = submit(EMP, "1500.00")["id"]
    ap(i, MGR)
    before = snap(i, EMP)
    for u in (MGR, CEO, EMP):
        assert ap(i, u)[0] == 403
        s, r = rj(i, u)
        assert s == 403 and r["error"]["code"] == "forbidden"
    assert snap(i, EMP) == before
    s, r = rj(i, VP, dict(reason="no"))
    assert s == 200 and r["status"] == "rejected" and r["approvals"] == [MGR] and r["current_approver_id"] is None
    assert evs(i) == ["submitted", "first_approval", "rejected"]
    assert ap(i, VP)[0] == 409


def test_SPEC_004_AC5_reject_invalid_reason_after_first_approval():
    i = submit(EMP, "1500.00")["id"]
    ap(i, MGR)
    before = snap(i, EMP)
    for body in (dict(reason="   "), dict(reason=""), dict(reason="a" * 501), {}):
        assert rj(i, VP, body)[0] == 422
    assert snap(i, EMP) == before


def test_SPEC_004_AC6_no_manager_within_limit_403():
    e = submit(VP, "1500.00")
    i = e["id"]
    assert e["current_approver_id"] == CEO and e["approvals_required"] == 2
    before = snap(i, VP)
    s, r = ap(i, CEO)
    assert s == 403 and r["error"]["code"] == "forbidden" and r["error"]["field"] is None
    assert snap(i, VP) == before
    s, r = rj(i, CEO, dict(reason="ok"))
    assert s == 200 and r["status"] == "rejected"


def test_SPEC_004_AC6_above_every_limit_cannot_approve():
    i = submit(EMP, "999999999.99")["id"]
    ap(i, MGR)
    ap(i, VP)
    assert ap(i, CEO)[0] == 403
    assert call("GET", "/expenses/%d" % i, EMP)[1]["status"] == "pending"


def test_SPEC_004_AC7_single_approval_expense():
    e = submit(EMP, "999.99")
    i = e["id"]
    assert e["approvals_required"] == 1 and e["approvals"] == []
    s, r = ap(i, MGR)
    assert s == 200 and r["status"] == "approved" and r["approvals"] == [MGR] and r["current_approver_id"] is None
    assert evs(i) == ["submitted", "approved"]


def test_SPEC_004_AC7_single_approval_converted_below_threshold():
    i = submit(EMP, "925.92", "EUR")["id"]
    r = ap(i, MGR)[1]
    assert r["status"] == "approved" and r["approvals"] == [MGR]


def test_SPEC_004_AC5_auth_and_visibility_unchanged():
    i = submit(EMP, "1500.00")["id"]
    assert ap(i, None)[0] == 401
    assert ap(i, "nobody")[0] == 401
    assert ap(9999999, MGR)[0] == 404
    assert evs(i) == ["submitted"]


def test_SPEC_004_AC3_get_approvals_lists_second_approval():
    i = submit(EMP, "1500.00")["id"]
    ap(i, MGR)
    assert i in [x["id"] for x in call("GET", "/approvals", VP)[1]["items"]]
    assert i not in [x["id"] for x in call("GET", "/approvals", MGR)[1]["items"]]
