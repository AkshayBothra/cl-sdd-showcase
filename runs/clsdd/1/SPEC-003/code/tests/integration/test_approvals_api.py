"""Integration tests over HTTP. IDs: SPEC-002-AC#."""
import pytest

from conftest import VALID

EMP, MGR, VP, CEO = "u-emp-01", "u-mgr-eng", "u-vp-ops", "u-ceo"


def sub(svc, user=EMP, **kw):
    r = svc.post({**VALID, **kw}, user=user)
    assert r.status_code == 201
    return r.json()


def snap(svc, e, user=EMP):
    return (svc.req("GET", f"/expenses/{e['id']}", user).json(),
            svc.req("GET", f"/expenses/{e['id']}/audit", user).json())


def approve(svc, e, user):
    return svc.req("POST", f"/expenses/{e['id']}/approve", user)


def reject(svc, e, user, **kw):
    return svc.req("POST", f"/expenses/{e['id']}/reject", user, **kw)


def err(r, status, code, field=None):
    assert r.status_code == status
    assert r.json()["error"]["code"] == code and r.json()["error"]["field"] == field


def test_SPEC_002_AC1_routing_and_approvals_list(fresh):
    a = sub(fresh)
    b = sub(fresh, user="u-emp-03")
    c = sub(fresh, user="u-emp-04")
    assert a["current_approver_id"] == MGR and a["rejection_reason"] is None
    ev = fresh.req("GET", f"/expenses/{a['id']}/audit", EMP).json()["items"][0]
    assert ev["assigned_to"] == MGR and ev["reason"] is None
    r = fresh.req("GET", "/approvals", MGR)
    assert [x["id"] for x in r.json()["items"]] == [a["id"], b["id"]]
    assert c["id"] not in [x["id"] for x in r.json()["items"]]
    assert fresh.req("GET", "/approvals", EMP).json() == {"items": []}
    top = sub(fresh, user=CEO)
    assert top["current_approver_id"] is None
    assert fresh.req("GET", f"/expenses/{top['id']}/audit", CEO).json()["items"][0][
        "assigned_to"] is None


def test_SPEC_002_AC1_approvals_requires_identity(fresh):
    err(fresh.req("GET", "/approvals"), 401, "unauthenticated")


@pytest.mark.parametrize("amount,cur", [("5000.00", "USD"), ("4629.62", "EUR")])
def test_SPEC_002_AC2_approve_within_limit(fresh, amount, cur):
    e = sub(fresh, amount=amount, currency=cur)
    r = approve(fresh, e, MGR)
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "approved" and j["current_approver_id"] is None
    ev = fresh.req("GET", f"/expenses/{e['id']}/audit", EMP).json()["items"]
    assert [x["event"] for x in ev] == ["submitted", "approved"]
    x = ev[1]
    assert (x["seq"], x["actor_id"], x["from_status"], x["to_status"], x["assigned_to"],
            x["reason"]) == (2, MGR, "pending", "approved", None, None)
    assert fresh.req("GET", "/approvals", MGR).json() == {"items": []}


def test_SPEC_002_AC3_escalation_climbs_and_approves(fresh):
    e = sub(fresh, amount="25000.00", currency="USD")
    j = approve(fresh, e, MGR).json()
    assert j["status"] == "pending" and j["current_approver_id"] == VP
    assert approve(fresh, e, VP).json()["current_approver_id"] == CEO
    assert approve(fresh, e, CEO).json()["status"] == "approved"
    ev = fresh.req("GET", f"/expenses/{e['id']}/audit", EMP).json()["items"]
    assert [(x["event"], x["actor_id"], x["assigned_to"]) for x in ev] == [
        ("submitted", EMP, MGR), ("escalated", MGR, VP), ("escalated", VP, CEO),
        ("approved", CEO, None)]
    assert [x["seq"] for x in ev] == [1, 2, 3, 4]
    assert ev[1]["from_status"] == ev[1]["to_status"] == "pending"


def test_SPEC_002_AC3_rounding_trap_escalates(fresh):
    e = sub(fresh, amount="4629.63", currency="EUR")
    assert e["amount_usd"] == "5000.00"
    assert approve(fresh, e, MGR).json()["current_approver_id"] == VP


def test_SPEC_002_AC3_one_cent_above_and_zero_limit(fresh):
    e = sub(fresh, amount="5000.01", currency="USD")
    assert approve(fresh, e, MGR).json()["status"] == "pending"
    z = sub(fresh, user="u-emp-06", amount="0.01")
    assert z["current_approver_id"] == "u-mgr-zero"
    assert approve(fresh, z, "u-mgr-zero").json()["current_approver_id"] == MGR


def test_SPEC_002_AC3_top_of_chain_not_within_limit_forbidden(fresh):
    e = sub(fresh, amount="999999999.99", currency="GBP")
    assert approve(fresh, e, MGR).status_code == 200
    assert approve(fresh, e, VP).status_code == 200
    before = snap(fresh, e)
    err(approve(fresh, e, CEO), 403, "forbidden")
    assert snap(fresh, e) == before
    assert reject(fresh, e, CEO, json={"reason": "no"}).status_code == 200


def test_SPEC_002_AC4_reject(fresh):
    e = sub(fresh, amount="25000.00")
    reason = "  too much é "
    r = reject(fresh, e, MGR, json={"reason": reason, "extra": 1})
    j = r.json()
    assert r.status_code == 200 and j["status"] == "rejected"
    assert j["current_approver_id"] is None and j["rejection_reason"] == reason
    x = fresh.req("GET", f"/expenses/{e['id']}/audit", EMP).json()["items"][1]
    assert (x["event"], x["actor_id"], x["from_status"], x["to_status"], x["assigned_to"],
            x["reason"]) == ("rejected", MGR, "pending", "rejected", None, reason)


@pytest.mark.parametrize("body", [{}, {"reason": ""}, {"reason": "   "}, {"reason": None},
                                  {"reason": "x" * 501}, {"reason": 7}])
def test_SPEC_002_AC4_invalid_reason_422(fresh, body):
    e = sub(fresh)
    before = snap(fresh, e)
    err(reject(fresh, e, MGR, json=body), 422, "validation_error", "reason")
    assert snap(fresh, e) == before


@pytest.mark.parametrize("kw", [{}, {"content": b"not json"}, {"json": []}, {"json": "s"}])
def test_SPEC_002_AC4_unusable_body_422(fresh, kw):
    e = sub(fresh)
    before = snap(fresh, e)
    err(reject(fresh, e, MGR, **kw), 422, "validation_error", None)
    assert snap(fresh, e) == before


def test_SPEC_002_AC4_reason_500_ok(fresh):
    e = sub(fresh)
    assert reject(fresh, e, MGR, json={"reason": "x" * 500}).status_code == 200


def test_SPEC_002_AC5_forbidden_cases(fresh):
    e = sub(fresh, amount="25000.00")
    before = snap(fresh, e)
    for act in (lambda u: approve(fresh, e, u),
                lambda u: reject(fresh, e, u, json={"reason": "r"})):
        err(act(EMP), 403, "forbidden")      # submitter
        err(act(VP), 403, "forbidden")       # higher manager not reached
    assert snap(fresh, e) == before
    approve(fresh, e, MGR)                   # escalate
    before = snap(fresh, e)
    err(approve(fresh, e, MGR), 403, "forbidden")   # already escalated
    err(reject(fresh, e, MGR, json={"reason": "r"}), 403, "forbidden")
    assert snap(fresh, e) == before


def test_SPEC_002_AC5_no_approver_and_check_order(fresh):
    e = sub(fresh, user=CEO)
    before = snap(fresh, e, CEO)
    err(approve(fresh, e, CEO), 403, "forbidden")                    # submitter
    err(reject(fresh, e, CEO, json={"reason": "r"}), 403, "forbidden")
    assert snap(fresh, e, CEO) == before
    e2 = sub(fresh, user=VP)
    err(reject(fresh, e2, VP), 403, "forbidden")                     # 403 before 422
    err(reject(fresh, e2, CEO), 422, "validation_error", None)        # 422 before step 7


def test_SPEC_002_AC5_identity_first(fresh):
    e = sub(fresh)
    err(fresh.req("POST", f"/expenses/{e['id']}/approve"), 401, "unauthenticated")
    err(fresh.req("POST", f"/expenses/{e['id']}/reject", "nobody"), 401, "unauthenticated")


def test_SPEC_002_AC6_visibility(fresh):
    e = sub(fresh)
    for u in (EMP, MGR, VP, CEO):
        assert fresh.req("GET", f"/expenses/{e['id']}", u).status_code == 200
        assert fresh.req("GET", f"/expenses/{e['id']}/audit", u).status_code == 200
    before = snap(fresh, e)
    for u in ("u-emp-03", "u-mgr-fin", "u-mgr-zero"):
        err(fresh.req("GET", f"/expenses/{e['id']}", u), 404, "not_found")
        err(fresh.req("GET", f"/expenses/{e['id']}/audit", u), 404, "not_found")
        err(approve(fresh, e, u), 404, "not_found")
        err(reject(fresh, e, u, json={"reason": "r"}), 404, "not_found")
    m = sub(fresh, user=MGR)   # EMP is a subordinate of MGR
    err(fresh.req("GET", f"/expenses/{m['id']}", EMP), 404, "not_found")
    err(approve(fresh, m, EMP), 404, "not_found")
    err(approve(fresh, {"id": 9999}, MGR), 404, "not_found")
    assert snap(fresh, e) == before
    assert [x["id"] for x in fresh.req("GET", "/expenses", MGR).json()["items"]] == [m["id"]]


def test_SPEC_002_AC7_final_states_409(fresh):
    a = sub(fresh)
    b = sub(fresh)
    approve(fresh, a, MGR)
    reject(fresh, b, MGR, json={"reason": "r"})
    for e in (a, b):
        before = snap(fresh, e)
        for u in (MGR, VP, CEO):
            err(approve(fresh, e, u), 409, "invalid_state")
            err(reject(fresh, e, u, json={"reason": "r"}), 409, "invalid_state")
        err(approve(fresh, e, EMP), 403, "forbidden")   # submitter check precedes 409
        assert snap(fresh, e) == before


def test_SPEC_002_AC7_state_survives_restart(fresh):
    e = sub(fresh)
    approve(fresh, e, MGR)
    fresh.stop()
    fresh.start()
    assert fresh.req("GET", f"/expenses/{e['id']}", EMP).json()["status"] == "approved"
