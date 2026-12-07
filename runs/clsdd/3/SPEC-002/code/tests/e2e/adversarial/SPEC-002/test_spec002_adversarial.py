"""Adversarial black-box tests for SPEC-002. Org (discovered over HTTP, seed not in workspace):
emp-01..03 -> u-mgr-eng(5000.00) -> u-vp-ops(20000.00) -> u-ceo(100000.00, no manager)
emp-04 -> u-mgr-fin(2500.00) -> u-vp-ops. Limits found by bisection of approve outcomes.
"""
import json
import os
import urllib.error
import urllib.request

import pytest

BASE = os.environ.get("CL_SDD_BASE_URL")
if not BASE:
    pytest.skip("CL_SDD_BASE_URL not set", allow_module_level=True)

E1, E2, E4 = "u-emp-01", "u-emp-02", "u-emp-04"
ME, MF, VP, CEO = "u-mgr-eng", "u-mgr-fin", "u-vp-ops", "u-ceo"


def call(method, path, user, body=None, raw=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    h = {} if user is None else {"X-User-Id": user}
    r = urllib.request.Request(BASE + path, method=method, data=data, headers=h)
    try:
        x = urllib.request.urlopen(r)
        return x.status, json.loads(x.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def submit(user, amount="10.00", currency="USD"):
    s, b = call("POST", "/expenses", user, {"amount": amount, "currency": currency, "category": "other", "description": "adv"})
    assert s == 201, b
    return b


def approve(i, u):
    return call("POST", f"/expenses/{i}/approve", u)


def reject(i, u, body=None, raw=None):
    return call("POST", f"/expenses/{i}/reject", u, body, raw)


def snap(i, u):
    return call("GET", f"/expenses/{i}", u), call("GET", f"/expenses/{i}/audit", u)


def err(r, status, code, field=None):
    s, b = r
    assert s == status, r
    assert b["error"]["code"] == code, r
    assert b["error"]["field"] == field, r


def test_SPEC_002_AC1_routing_and_approvals_list():
    a = submit(E1)
    b = submit(E4)
    c = submit(E2)
    assert a["current_approver_id"] == ME and a["rejection_reason"] is None
    assert b["current_approver_id"] == MF
    s, ev = call("GET", f"/expenses/{a['id']}/audit", E1)
    assert ev["items"][0]["assigned_to"] == ME and ev["items"][0]["reason"] is None
    s, ap = call("GET", "/approvals", ME)
    ids = [x["id"] for x in ap["items"]]
    assert s == 200 and ids == sorted(ids)
    assert a["id"] in ids and c["id"] in ids and b["id"] not in ids
    assert all(x["status"] == "pending" and x["current_approver_id"] == ME for x in ap["items"])
    # submitter's own list excludes nothing else; unauthenticated
    err(call("GET", "/approvals", None), 401, "unauthenticated")
    err(call("GET", "/approvals", "nobody"), 401, "unauthenticated")


def test_SPEC_002_AC1_no_manager_submitter():
    x = submit(CEO)
    assert x["current_approver_id"] is None and x["status"] == "pending"
    s, ev = call("GET", f"/expenses/{x['id']}/audit", CEO)
    assert ev["items"][0]["assigned_to"] is None
    s, ap = call("GET", "/approvals", CEO)
    assert x["id"] not in [i["id"] for i in ap["items"]]


def test_SPEC_002_AC1_approvals_drops_non_pending():
    x = submit(E1)
    approve(x["id"], ME)
    s, ap = call("GET", "/approvals", ME)
    assert x["id"] not in [i["id"] for i in ap["items"]]


def test_SPEC_002_AC2_equal_to_limit_approved_with_event():
    x = submit(E1, "5000.00")
    s, b = approve(x["id"], ME)
    assert s == 200 and b["status"] == "approved" and b["current_approver_id"] is None
    s, ev = call("GET", f"/expenses/{x['id']}/audit", E1)
    last = ev["items"][-1]
    assert [e["seq"] for e in ev["items"]] == [1, 2]
    assert (last["event"], last["actor_id"], last["from_status"], last["to_status"], last["assigned_to"], last["reason"]) == \
        ("approved", ME, "pending", "approved", None, None)


def test_SPEC_002_AC2_one_cent_above_escalates():
    x = submit(E1, "5000.01")
    s, b = approve(x["id"], ME)
    assert s == 200 and b["status"] == "pending" and b["current_approver_id"] == VP


def test_SPEC_002_AC3_fx_rounding_boundary():
    hi = submit(E1, "4629.63", "EUR")
    assert hi["amount_usd"] == "5000.00"
    s, b = approve(hi["id"], ME)
    assert b["status"] == "pending" and b["current_approver_id"] == VP
    lo = submit(E1, "4629.62", "EUR")
    s, b = approve(lo["id"], ME)
    assert b["status"] == "approved"


def test_SPEC_002_AC3_escalation_event_and_two_levels():
    x = submit(E1, "30000.00")
    approve(x["id"], ME)
    s, b = approve(x["id"], VP)  # 30000 > 20000 -> CEO
    assert b["current_approver_id"] == CEO and b["status"] == "pending"
    s, b = approve(x["id"], CEO)
    assert b["status"] == "approved"
    s, ev = call("GET", f"/expenses/{x['id']}/audit", E1)
    kinds = [(e["seq"], e["event"], e["actor_id"], e["assigned_to"]) for e in ev["items"]]
    assert kinds == [(1, "submitted", E1, ME), (2, "escalated", ME, VP), (3, "escalated", VP, CEO), (4, "approved", CEO, None)]
    # manager sees chain history too
    assert call("GET", f"/expenses/{x['id']}/audit", ME)[0] == 200


def test_SPEC_002_AC3_top_of_chain_over_limit_forbidden_no_change():
    x = submit(VP, "100000.01")
    assert x["current_approver_id"] == CEO
    before = snap(x["id"], VP)
    err(approve(x["id"], CEO), 403, "forbidden")
    assert snap(x["id"], VP) == before
    # at limit exactly is fine
    y = submit(VP, "100000.00")
    assert approve(y["id"], CEO)[1]["status"] == "approved"


def test_SPEC_002_AC4_reject_valid_and_exact_reason():
    x = submit(E1)
    reason = "  Too pricey ✓ \n"
    s, b = reject(x["id"], ME, {"reason": reason, "extra": 1})
    assert s == 200 and b["status"] == "rejected" and b["current_approver_id"] is None and b["rejection_reason"] == reason
    s, ev = call("GET", f"/expenses/{x['id']}/audit", ME)
    last = ev["items"][-1]
    assert last["event"] == "rejected" and last["reason"] == reason and last["assigned_to"] is None
    assert (last["from_status"], last["to_status"], last["actor_id"]) == ("pending", "rejected", ME)


def test_SPEC_002_AC4_reject_over_limit_still_allowed_and_len_bounds():
    x = submit(E1, "999999999.99", "GBP")
    assert reject(x["id"], ME, {"reason": "a" * 500})[0] == 200
    y = submit(E1)
    err(reject(y["id"], ME, {"reason": "a" * 501}), 422, "validation_error", "reason")
    z = submit(E1)
    assert reject(z["id"], ME, {"reason": "😀" * 500})[0] == 200  # code points, not bytes/UTF-16
    w = submit(E1)
    err(reject(w["id"], ME, {"reason": "😀" * 501}), 422, "validation_error", "reason")


@pytest.mark.parametrize("body", [{}, {"reason": ""}, {"reason": "   "}, {"reason": "\t\n  "},
                                  {"reason": None}, {"reason": 5}, {"reason": ["x"]}, {"reason": True}, {"reason": {"a": 1}}])
def test_SPEC_002_AC4_invalid_reason_field_reason(body):
    x = submit(E1)
    before = snap(x["id"], E1)
    err(reject(x["id"], ME, body), 422, "validation_error", "reason")
    assert snap(x["id"], E1) == before


@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b"\"str\"", b"5", b"null", b"[{\"reason\":\"x\"}]"])
def test_SPEC_002_AC4_non_object_body_field_null(raw):
    x = submit(E1)
    before = snap(x["id"], E1)
    err(reject(x["id"], ME, raw=raw), 422, "validation_error", None)
    assert snap(x["id"], E1) == before


def test_SPEC_002_AC4_content_type_not_checked_and_approve_ignores_body():
    x = submit(E1)
    r = urllib.request.Request(BASE + f"/expenses/{x['id']}/reject", method="POST", data=b'{"reason":"ok"}',
                               headers={"X-User-Id": ME, "Content-Type": "text/plain"})
    assert urllib.request.urlopen(r).status == 200
    y = submit(E1)
    assert approve(y["id"], ME)[0] == 200
    z = submit(E1)
    s, b = call("POST", f"/expenses/{z['id']}/approve", ME, raw=b"garbage{")
    assert s == 200


def test_SPEC_002_AC5_submitter_any_status_403():
    p = submit(E1)
    err(approve(p["id"], E1), 403, "forbidden")
    err(reject(p["id"], E1, {"reason": "x"}), 403, "forbidden")
    err(reject(p["id"], E1, {}), 403, "forbidden")  # 403 before 422
    approve(p["id"], ME)
    err(approve(p["id"], E1), 403, "forbidden")  # not 409
    q = submit(E1)
    reject(q["id"], ME, {"reason": "no"})
    err(reject(q["id"], E1, {"reason": "x"}), 403, "forbidden")
    # approver who submits: manager can't approve own
    m = submit(ME, "1.00")
    err(approve(m["id"], ME), 403, "forbidden")
    c = submit(CEO)
    err(approve(c["id"], CEO), 403, "forbidden")
    err(reject(c["id"], CEO, {"reason": "x"}), 403, "forbidden")


def test_SPEC_002_AC5_escalated_manager_and_early_higher_manager_403():
    x = submit(E1, "6000.00")
    before = snap(x["id"], E1)
    err(approve(x["id"], VP), 403, "forbidden")  # not reached yet
    err(reject(x["id"], CEO, {"reason": "x"}), 403, "forbidden")
    err(reject(x["id"], CEO, {}), 403, "forbidden")  # 403 before 422
    assert snap(x["id"], E1) == before
    approve(x["id"], ME)  # escalates
    mid = snap(x["id"], E1)
    err(approve(x["id"], ME), 403, "forbidden")
    err(reject(x["id"], ME, {"reason": "x"}), 403, "forbidden")
    err(approve(x["id"], CEO), 403, "forbidden")
    assert snap(x["id"], E1) == mid


def test_SPEC_002_AC6_visibility_matrix():
    x = submit(E1)
    i = x["id"]
    for u in (E1, ME, VP, CEO):
        assert call("GET", f"/expenses/{i}", u)[0] == 200
        assert call("GET", f"/expenses/{i}/audit", u)[0] == 200
    for u in (E2, MF, E4):  # peer, other branch manager, other branch employee
        err(call("GET", f"/expenses/{i}", u), 404, "not_found")
        err(call("GET", f"/expenses/{i}/audit", u), 404, "not_found")
    before = snap(i, E1)
    for u in (E2, MF, E4):
        err(approve(i, u), 404, "not_found")
        err(reject(i, u, {"reason": "x"}), 404, "not_found")
        err(reject(i, u, {}), 404, "not_found")
    assert snap(i, E1) == before


def test_SPEC_002_AC6_subordinate_cannot_see_managers_expense():
    m = submit(ME)
    err(call("GET", f"/expenses/{m['id']}", E1), 404, "not_found")
    err(approve(m["id"], E1), 404, "not_found")
    assert call("GET", f"/expenses/{m['id']}", VP)[0] == 200


def test_SPEC_002_AC6_nonexistent_and_malformed_ids_404_same_shape():
    for p in ("99999999", "0", "-1", "07", "1.0", "abc", "1%20"):
        s, b = call("POST", f"/expenses/{p}/approve", ME)
        assert s == 404 and b["error"]["code"] == "not_found", (p, s, b)
        s, b = call("POST", f"/expenses/{p}/reject", ME, {"reason": "x"})
        assert s == 404, (p, s, b)
    # 401 precedes 404
    err(call("POST", "/expenses/99999999/approve", None), 401, "unauthenticated")
    err(call("POST", "/expenses/99999999/reject", "ghost", {"reason": "x"}), 401, "unauthenticated")


def test_SPEC_002_AC6_list_expenses_only_own():
    x = submit(E1)
    s, b = call("GET", "/expenses", ME)
    assert x["id"] not in [i["id"] for i in b["items"]]
    assert all(i["submitter_id"] == ME for i in b["items"])
    s, b = call("GET", "/expenses", CEO)
    assert all(i["submitter_id"] == CEO for i in b["items"])


def test_SPEC_002_AC7_final_expense_409_even_by_finaliser():
    x = submit(E1)
    approve(x["id"], ME)
    before = snap(x["id"], E1)
    for u in (ME, VP, CEO):
        err(approve(x["id"], u), 409, "invalid_state")
        err(reject(x["id"], u, {"reason": "x"}), 409, "invalid_state")
        err(reject(x["id"], u, {}), 409, "invalid_state")  # 409 before 422
    assert snap(x["id"], E1) == before
    y = submit(E1)
    reject(y["id"], ME, {"reason": "r"})
    before = snap(y["id"], E1)
    for u in (ME, VP):
        err(approve(y["id"], u), 409, "invalid_state")
        err(reject(y["id"], u, {"reason": "again"}), 409, "invalid_state")
    assert snap(y["id"], E1) == before
    assert snap(y["id"], E1)[0][1]["rejection_reason"] == "r"
    # not-visible still 404 on final
    err(approve(y["id"], E2), 404, "not_found")


def test_SPEC_002_AC7_double_approve_race_free_sequential():
    x = submit(E1, "1.00")
    assert approve(x["id"], ME)[0] == 200
    err(approve(x["id"], ME), 409, "invalid_state")
    s, ev = call("GET", f"/expenses/{x['id']}/audit", E1)
    assert len(ev["items"]) == 2


def test_SPEC_002_AC3_limit_zero_approver_always_escalates():
    """u-mgr-zero (manager of u-emp-06, reports to u-mgr-eng) cannot approve even 0.01."""
    x = submit("u-emp-06", "0.01")
    assert x["current_approver_id"] == "u-mgr-zero"
    s, b = approve(x["id"], "u-mgr-zero")
    assert s == 200 and b["status"] == "pending" and b["current_approver_id"] == ME, (s, b)
    s, ev = call("GET", f"/expenses/{x['id']}/audit", "u-emp-06")
    last = ev["items"][-1]
    assert (last["event"], last["actor_id"], last["assigned_to"]) == ("escalated", "u-mgr-zero", ME)
    err(approve(x["id"], "u-mgr-zero"), 403, "forbidden")  # already escalated
    assert approve(x["id"], ME)[1]["status"] == "approved"
