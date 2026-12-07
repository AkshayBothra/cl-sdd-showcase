"""Locks SPEC-002 AC1-AC4 (FR3) and AC5/AC7 (FR4, check order of SPEC-002-delta D6)."""
import pytest

from helpers import *  # noqa: F401,F403


# ---------- routing ----------

def test_routing_and_approvals_list(svc):
    a = new(svc, E1)
    b = new(svc, E5)
    c = new(svc, E7)
    d = new(svc, E1)
    assert (a["current_approver_id"], b["current_approver_id"], c["current_approver_id"]) == (MGR, FIN, ZERO)
    assert approvals(svc, MGR) == [a["id"], d["id"]]
    assert approvals(svc, FIN) == [b["id"]]
    assert approvals(svc, ZERO) == [c["id"]]
    assert approvals(svc, E1) == [] and approvals(svc, CEO) == []
    assert get(svc, "/approvals", MGR).json() == {"items": [a, d]}
    assert ev_tuple(events(svc, a["id"])[0]) == (1, "submitted", E1, None, "pending", MGR, None)


def test_no_manager_submitter(svc):
    e = new(svc, CEO)
    assert e["current_approver_id"] is None and e["status"] == "pending"
    assert ev_tuple(events(svc, e["id"], CEO)[0]) == (1, "submitted", CEO, None, "pending", None, None)
    assert approvals(svc, CEO) == [] and approvals(svc, VP) == []
    check_err(act(svc, CEO, e["id"], "approve"), 403, "forbidden")
    check_err(act(svc, CEO, e["id"], "reject", {"reason": "x"}), 403, "forbidden")
    check_err(act(svc, VP, e["id"], "approve"), 404, "not_found")  # not in CEO's chain


def test_approvals_requires_identity(svc):
    check_err(get(svc, "/approvals", None), 401, "unauthenticated")


# ---------- approve ----------

def test_approve_within_limit(svc):
    e = new(svc, amount="100.00")
    r = act(svc, MGR, e["id"], "approve")
    assert r.status_code == 200
    out = r.json()
    check_expense(out)
    assert out == {**e, "status": "approved", "current_approver_id": None, "rejection_reason": None,
                   "approvals": [MGR]}
    evs = events(svc, e["id"])
    check_events(evs)
    assert [ev_tuple(x) for x in evs] == [
        (1, "submitted", E1, None, "pending", MGR, None),
        (2, "approved", MGR, "pending", "approved", None, None)]
    assert approvals(svc, MGR) == []


def test_approve_ignores_body(svc):
    e = new(svc)
    assert act(svc, MGR, e["id"], "approve", raw=b"garbage{").status_code == 200


def test_approve_exactly_at_limit(svc):
    # SPEC-004: amounts >= 1000 need two approvals; "within limit" now shows as a first approval
    e = new(svc, amount="5000.00", currency="USD")
    r = act(svc, MGR, e["id"], "approve")
    assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["approvals"] == [MGR]
    assert act(svc, VP, e["id"], "approve").json()["status"] == "approved"
    e2 = new(svc, amount="4629.62", currency="EUR")  # exact 4999.9896
    assert act(svc, MGR, e2["id"], "approve").json()["approvals"] == [MGR]
    assert act(svc, VP, e2["id"], "approve").json()["status"] == "approved"
    e3 = new(svc, E5, amount="2500.00")
    assert act(svc, FIN, e3["id"], "approve").json()["approvals"] == [FIN]
    assert act(svc, VP, e3["id"], "approve").json()["status"] == "approved"


def test_exact_amount_over_limit_but_displayed_equal(svc):
    # 4629.63 EUR -> exact 5000.0004 (> 5000.00) but amount_usd displays "5000.00"
    e = new(svc, amount="4629.63", currency="EUR")
    assert e["amount_usd"] == "5000.00"
    r = act(svc, MGR, e["id"], "approve")
    assert r.status_code == 200
    assert r.json()["status"] == "pending" and r.json()["current_approver_id"] == VP
    assert [x["event"] for x in events(svc, e["id"])] == ["submitted", "escalated"]


def test_escalation_one_level_then_approve(svc):
    e = new(svc, amount="6000.00")
    r = act(svc, MGR, e["id"], "approve")
    assert r.status_code == 200
    assert r.json() == {**e, "status": "pending", "current_approver_id": VP, "rejection_reason": None}
    assert approvals(svc, MGR) == [] and approvals(svc, VP) == [e["id"]]
    r = act(svc, VP, e["id"], "approve")  # SPEC-004: first approval, CEO is second approver
    assert r.json()["status"] == "pending" and r.json()["current_approver_id"] == CEO
    r = act(svc, CEO, e["id"], "approve")
    assert r.json()["status"] == "approved" and r.json()["current_approver_id"] is None
    evs = events(svc, e["id"])
    check_events(evs)
    assert [ev_tuple(x) for x in evs] == [
        (1, "submitted", E1, None, "pending", MGR, None),
        (2, "escalated", MGR, "pending", "pending", VP, None),
        (3, "first_approval", VP, "pending", "pending", CEO, None),
        (4, "approved", CEO, "pending", "approved", None, None)]


def test_escalation_multiple_levels(svc):
    e = new(svc, amount="30000.00")
    assert act(svc, MGR, e["id"], "approve").json()["current_approver_id"] == VP
    assert act(svc, VP, e["id"], "approve").json()["current_approver_id"] == CEO
    # SPEC-004: CEO would give the first approval but has no manager -> refused
    check_err(act(svc, CEO, e["id"], "approve"), 403, "forbidden")
    assert [(x["event"], x["actor_id"], x["assigned_to"]) for x in events(svc, e["id"])] == [
        ("submitted", E1, MGR), ("escalated", MGR, VP), ("escalated", VP, CEO)]


def test_zero_limit_approver_escalates(svc):
    e = new(svc, E7, amount="0.01")
    assert e["current_approver_id"] == ZERO
    r = act(svc, ZERO, e["id"], "approve")
    assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["current_approver_id"] == MGR
    assert act(svc, MGR, e["id"], "approve").json()["status"] == "approved"
    assert [x["event"] for x in events(svc, e["id"], E7)] == ["submitted", "escalated", "approved"]


def test_top_of_chain_over_limit_refused(svc):
    e = new(svc, amount="150000.00")
    for who in (MGR, VP):
        assert act(svc, who, e["id"], "approve").json()["status"] == "pending"
    before = snap(svc, e["id"])
    assert before[0]["current_approver_id"] == CEO
    check_err(act(svc, CEO, e["id"], "approve"), 403, "forbidden")
    assert snap(svc, e["id"]) == before
    # reject is still allowed regardless of limits
    r = act(svc, CEO, e["id"], "reject", {"reason": "too much"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_top_of_chain_exactly_at_limit_approves(svc):
    e = new(svc, amount="100000.00")
    act(svc, MGR, e["id"], "approve")
    act(svc, VP, e["id"], "approve")
    # SPEC-004: first approval by CEO needs a manager -> refused
    check_err(act(svc, CEO, e["id"], "approve"), 403, "forbidden")


# A single within-limit approval finalises an expense below the threshold.
@pytest.mark.parametrize("amount", ["50.00", "99.99", "999.99"])
def test_single_approval_finalises_amount_range(svc, amount):
    e = new(svc, amount=amount)
    r = act(svc, MGR, e["id"], "approve")
    assert r.status_code == 200
    assert r.json()["status"] == "approved" and r.json()["current_approver_id"] is None
    assert [x["event"] for x in events(svc, e["id"])] == ["submitted", "approved"]


@pytest.mark.parametrize("amount", ["1000.00", "1000.01", "1500.00", "4999.99", "5000.00"])
def test_two_approvals_needed_at_or_above_threshold(svc, amount):
    e = new(svc, amount=amount)
    r = act(svc, MGR, e["id"], "approve")
    assert r.status_code == 200
    assert r.json()["status"] == "pending" and r.json()["current_approver_id"] == VP
    assert act(svc, VP, e["id"], "approve").json()["status"] == "approved"
    assert [x["event"] for x in events(svc, e["id"])] == ["submitted", "first_approval", "approved"]


def test_single_approval_finalises_above_5000(svc):
    e = new(svc, amount="12000.00")
    assert act(svc, MGR, e["id"], "approve").json()["status"] == "pending"
    r = act(svc, VP, e["id"], "approve")
    assert r.json()["status"] == "pending" and r.json()["current_approver_id"] == CEO
    assert act(svc, CEO, e["id"], "approve").json()["status"] == "approved"
    assert [x["event"] for x in events(svc, e["id"])] == [
        "submitted", "escalated", "first_approval", "approved"]
    e2 = new(svc, E5, amount="2500.01")
    assert act(svc, FIN, e2["id"], "approve").json()["current_approver_id"] == VP
    assert act(svc, VP, e2["id"], "approve").json()["current_approver_id"] == CEO
    assert act(svc, CEO, e2["id"], "approve").json()["status"] == "approved"


# ---------- reject ----------

def test_reject(svc):
    e = new(svc)
    r = act(svc, MGR, e["id"], "reject", {"reason": "  not ok  ", "other": 1})
    assert r.status_code == 200
    assert r.json() == {**e, "status": "rejected", "current_approver_id": None, "rejection_reason": "  not ok  "}
    evs = events(svc, e["id"])
    check_events(evs)
    assert [ev_tuple(x) for x in evs] == [
        (1, "submitted", E1, None, "pending", MGR, None),
        (2, "rejected", MGR, "pending", "rejected", None, "  not ok  ")]
    assert approvals(svc, MGR) == []
    assert get(svc, f"/expenses/{e['id']}", E1).json()["rejection_reason"] == "  not ok  "


def test_reject_ignores_limit(svc):
    e = new(svc, amount="90000.00")
    assert act(svc, MGR, e["id"], "reject", {"reason": "no"}).json()["status"] == "rejected"


def test_reject_after_escalation(svc):
    e = new(svc, amount="6000.00")
    act(svc, MGR, e["id"], "approve")
    r = act(svc, VP, e["id"], "reject", {"reason": "r" * 500})
    assert r.json()["rejection_reason"] == "r" * 500
    assert [x["event"] for x in events(svc, e["id"])] == ["submitted", "escalated", "rejected"]


def test_reject_zero_limit_approver(svc):
    e = new(svc, E7)
    assert act(svc, ZERO, e["id"], "reject", {"reason": "x"}).json()["status"] == "rejected"


@pytest.mark.parametrize("payload", [
    {}, {"reason": ""}, {"reason": "   "}, {"reason": " \t\n"}, {"reason": "x" * 501},
    {"reason": None}, {"reason": 5}, {"reason": ["a"]}, {"other": "x"},
])
def test_reject_invalid_reason(svc, payload):
    e = new(svc)
    before = snap(svc, e["id"])
    check_err(act(svc, MGR, e["id"], "reject", payload), 422, "validation_error", "reason")
    assert snap(svc, e["id"]) == before


@pytest.mark.parametrize("raw", [b"", b"nope", b"[]", b'"x"', b"null", b"1"])
def test_reject_unusable_body(svc, raw):
    e = new(svc)
    before = snap(svc, e["id"])
    check_err(act(svc, MGR, e["id"], "reject", raw=raw), 422, "validation_error", None)
    assert snap(svc, e["id"]) == before


# ---------- refusals: D6 check order ----------

@pytest.mark.parametrize("what", ["approve", "reject"])
def test_step1_identity(svc, what):
    e = new(svc)
    before = snap(svc, e["id"])
    check_err(act(svc, None, e["id"], what, {"reason": "x"}), 401, "unauthenticated")
    check_err(act(svc, "nobody", 999, what, raw=b"junk"), 401, "unauthenticated")
    assert snap(svc, e["id"]) == before


@pytest.mark.parametrize("what", ["approve", "reject"])
def test_step2_not_found(svc, what):
    e = new(svc)
    before = snap(svc, e["id"])
    for bad in (999, "abc", "01", 0):
        check_err(act(svc, MGR, bad, what, {"reason": "x"}), 404, "not_found")
    # outsider: same 404, even with an unusable body
    check_err(act(svc, E2, e["id"], what, raw=b"junk"), 404, "not_found")
    check_err(act(svc, FIN, e["id"], what, {"reason": "x"}), 404, "not_found")
    assert snap(svc, e["id"]) == before


@pytest.mark.parametrize("what", ["approve", "reject"])
def test_step3_self_action(svc, what):
    e = new(svc, E1)
    before = snap(svc, e["id"])
    check_err(act(svc, E1, e["id"], what, {"reason": "x"}), 403, "forbidden")
    check_err(act(svc, E1, e["id"], what, raw=b"junk"), 403, "forbidden")  # before body validation
    assert snap(svc, e["id"]) == before


@pytest.mark.parametrize("what", ["approve", "reject"])
@pytest.mark.parametrize("final", ["approve", "reject"])
def test_step3_self_action_on_final(svc, what, final):
    e = new(svc, E1)
    act(svc, MGR, e["id"], final, {"reason": "x"})
    before = snap(svc, e["id"])
    assert before[0]["status"] in ("approved", "rejected")
    check_err(act(svc, E1, e["id"], what, {"reason": "x"}), 403, "forbidden")  # 403, not 409
    assert snap(svc, e["id"]) == before


@pytest.mark.parametrize("what", ["approve", "reject"])
@pytest.mark.parametrize("final", ["approve", "reject"])
def test_step4_final_expense(svc, what, final):
    e = new(svc)
    act(svc, MGR, e["id"], final, {"reason": "x"})
    before = snap(svc, e["id"])
    check_err(act(svc, MGR, e["id"], what, {"reason": "x"}), 409, "invalid_state")
    # 409 comes before steps 5 and 6
    check_err(act(svc, VP, e["id"], what, {"reason": "x"}), 409, "invalid_state")
    check_err(act(svc, MGR, e["id"], what, raw=b"junk"), 409, "invalid_state")
    assert snap(svc, e["id"]) == before


@pytest.mark.parametrize("what", ["approve", "reject"])
def test_step5_not_current_approver(svc, what):
    e = new(svc, amount="6000.00")
    before = snap(svc, e["id"])
    for who in (VP, CEO):  # chain members, but not current
        check_err(act(svc, who, e["id"], what, {"reason": "x"}), 403, "forbidden")
        check_err(act(svc, who, e["id"], what, raw=b"junk"), 403, "forbidden")  # before body validation
    assert snap(svc, e["id"]) == before
    # after escalation the previous approver is no longer current
    act(svc, MGR, e["id"], "approve")
    before = snap(svc, e["id"])
    check_err(act(svc, MGR, e["id"], what, {"reason": "x"}), 403, "forbidden")
    assert snap(svc, e["id"]) == before


@pytest.mark.parametrize("what", ["approve", "reject"])
def test_step5_pending_without_approver(svc, what):
    e = new(svc, CEO)
    assert e["current_approver_id"] is None
    before = snap(svc, e["id"], CEO)
    check_err(act(svc, CEO, e["id"], what, {"reason": "x"}), 403, "forbidden")
    assert snap(svc, e["id"], CEO) == before


def test_step6_reject_validation_after_authorisation(svc):
    e = new(svc)
    check_err(act(svc, MGR, e["id"], "reject", {}), 422, "validation_error", "reason")
    check_err(act(svc, MGR, e["id"], "reject", raw=b""), 422, "validation_error", None)
    # an escalated-away approver gets 403 before 422
    e2 = new(svc, amount="6000.00")
    act(svc, MGR, e2["id"], "approve")
    check_err(act(svc, MGR, e2["id"], "reject", {}), 403, "forbidden")


def test_step7_no_manager_not_within_limit(svc):
    e = new(svc, amount="100001.00")
    act(svc, MGR, e["id"], "approve")
    act(svc, VP, e["id"], "approve")
    before = snap(svc, e["id"])
    check_err(act(svc, CEO, e["id"], "approve"), 403, "forbidden")
    assert snap(svc, e["id"]) == before
    assert approvals(svc, CEO) == [e["id"]]


def test_failed_requests_record_nothing_and_ids_unaffected(svc):
    e = new(svc)
    act(svc, E1, e["id"], "approve")
    act(svc, VP, e["id"], "approve")
    act(svc, MGR, e["id"], "reject", {})
    assert len(events(svc, e["id"])) == 1
    assert new(svc)["id"] == e["id"] + 1


def test_chain_visibility_after_approval(svc):
    e = new(svc, amount="6000.00")
    act(svc, MGR, e["id"], "approve")
    act(svc, VP, e["id"], "approve")
    act(svc, CEO, e["id"], "approve")
    for v in (E1, MGR, VP, CEO):
        r = get(svc, f"/expenses/{e['id']}", v)
        assert r.status_code == 200 and r.json()["status"] == "approved"
        assert len(get(svc, f"/expenses/{e['id']}/audit", v).json()["items"]) == 4
    assert get(svc, "/expenses", MGR).json() == {"items": []}
