import os, json
import urllib.request as u
import pytest

B = os.environ.get("CL_SDD_BASE_URL")
if not B:
    pytest.skip("CL_SDD_BASE_URL unset", allow_module_level=True)


def req(m, p, who, body=None):
    r = u.Request(B + p, data=None if body is None else json.dumps(body).encode(),
                  headers={"X-User-Id": who}, method=m)
    try:
        x = u.urlopen(r)
        return x.status, json.loads(x.read())
    except u.HTTPError as e:
        return e.code, json.loads(e.read())


def sub(who, amount, cur="USD"):
    s, j = req("POST", "/expenses", who, {"amount": amount, "currency": cur, "category": "travel", "description": "adv"})
    assert s == 201, j
    return j


def appr(i, who):
    return req("POST", f"/expenses/{i}/approve", who)


def snap(i, who):
    return req("GET", f"/expenses/{i}", who), req("GET", f"/expenses/{i}/audit", who)


@pytest.mark.parametrize("amt,cur,n", [("1000.00", "USD", 2), ("999.99", "USD", 1), ("925.93", "EUR", 2),
                                       ("925.92", "EUR", 1), ("0.01", "USD", 1), ("999999.99", "USD", 2)])
def test_SPEC_004_AC1_threshold_boundaries(amt, cur, n):
    e = sub("u-emp-01", amt, cur)
    assert e["approvals_required"] == n and e["approvals"] == []
    s, g = req("GET", f"/expenses/{e['id']}", "u-emp-01")
    assert g["approvals_required"] == n
    s, lst = req("GET", "/expenses", "u-emp-01")
    assert [x for x in lst["items"] if x["id"] == e["id"]][0]["approvals_required"] == n


def test_SPEC_004_AC2_AC3_full_two_approval_flow():
    e = sub("u-emp-01", "1000.00")
    i = e["id"]
    s, j = appr(i, "u-mgr-eng")
    assert s == 200 and j["status"] == "pending" and j["approvals"] == ["u-mgr-eng"]
    assert j["current_approver_id"] == "u-vp-ops"
    ev = req("GET", f"/expenses/{i}/audit", "u-emp-01")[1]["items"]
    assert ev[-1]["event"] == "first_approval" and ev[-1]["actor_id"] == "u-mgr-eng"
    assert ev[-1]["from_status"] == ev[-1]["to_status"] == "pending" and ev[-1]["assigned_to"] == "u-vp-ops"
    s, j = appr(i, "u-vp-ops")
    assert s == 200 and j["status"] == "approved" and j["current_approver_id"] is None
    assert j["approvals"] == ["u-mgr-eng", "u-vp-ops"]
    ev = req("GET", f"/expenses/{i}/audit", "u-emp-01")[1]["items"]
    assert [x["event"] for x in ev] == ["submitted", "first_approval", "approved"]
    assert ev[-1]["actor_id"] == "u-vp-ops" and ev[-1]["assigned_to"] is None
    assert [x["seq"] for x in ev] == [1, 2, 3]
    # final: further actions -> 409
    assert appr(i, "u-vp-ops")[0] == 409
    assert req("POST", f"/expenses/{i}/reject", "u-vp-ops", {"reason": "x"})[0] == 409


def test_SPEC_004_AC4_escalation_is_not_approval():
    e = sub("u-emp-05", "3000.00")  # mgr-fin limit 2500 -> escalates
    i = e["id"]
    s, j = appr(i, "u-mgr-fin")
    assert s == 200 and j["status"] == "pending" and j["current_approver_id"] == "u-vp-ops"
    assert j["approvals"] == []
    ev = req("GET", f"/expenses/{i}/audit", "u-emp-05")[1]["items"]
    assert ev[-1]["event"] == "escalated"
    # escalator now gets 403
    assert appr(i, "u-mgr-fin")[0] == 403
    # vp-ops within limit gives only the FIRST approval
    s, j = appr(i, "u-vp-ops")
    assert s == 200 and j["status"] == "pending" and j["approvals"] == ["u-vp-ops"]
    assert j["current_approver_id"] == "u-ceo"


def test_SPEC_004_AC5_first_approver_blocked_and_reject_keeps_approvals():
    e = sub("u-emp-01", "1500.00")
    i = e["id"]
    appr(i, "u-mgr-eng")
    before = snap(i, "u-emp-01")
    s, j = appr(i, "u-mgr-eng")
    assert s == 403 and j["error"]["code"] == "forbidden"
    s, j = req("POST", f"/expenses/{i}/reject", "u-mgr-eng", {"reason": "no"})
    assert s == 403 and j["error"]["code"] == "forbidden"
    assert snap(i, "u-emp-01") == before
    # submitter, and unrelated user
    assert appr(i, "u-emp-01")[0] == 403
    assert appr(i, "u-emp-05")[0] == 404
    # current approver rejects
    s, j = req("POST", f"/expenses/{i}/reject", "u-vp-ops", {"reason": "nope"})
    assert s == 200 and j["status"] == "rejected" and j["approvals"] == ["u-mgr-eng"]
    assert j["rejection_reason"] == "nope"


def test_SPEC_004_AC5_higher_manager_out_of_turn_forbidden():
    e = sub("u-emp-01", "1500.00")
    i = e["id"]
    before = snap(i, "u-emp-01")
    assert appr(i, "u-vp-ops")[0] == 403  # in chain but not current approver
    assert req("POST", f"/expenses/{i}/reject", "u-ceo", {"reason": "x"})[0] == 403
    assert snap(i, "u-emp-01") == before


def test_SPEC_004_AC6_no_manager_first_approval_forbidden():
    e = sub("u-vp-ops", "1500.00")  # current approver u-ceo (no manager?)
    i = e["id"]
    assert e["current_approver_id"] == "u-ceo"
    before = snap(i, "u-vp-ops")
    s, j = appr(i, "u-ceo")
    assert s == 403 and j["error"]["code"] == "forbidden"
    assert snap(i, "u-vp-ops") == before
    after = before[0][1]
    assert after["status"] == "pending" and after["approvals"] == []
    # may still reject
    s, j = req("POST", f"/expenses/{i}/reject", "u-ceo", {"reason": "ok"})
    assert s == 200 and j["status"] == "rejected"


def test_SPEC_004_AC6_failed_request_records_no_event():
    e = sub("u-vp-ops", "1000.00")
    n = len(req("GET", f"/expenses/{e['id']}/audit", "u-vp-ops")[1]["items"])
    appr(e["id"], "u-ceo")
    assert len(req("GET", f"/expenses/{e['id']}/audit", "u-vp-ops")[1]["items"]) == n


def test_SPEC_004_AC7_single_approval_expense_unchanged():
    e = sub("u-emp-01", "999.99")
    s, j = appr(e["id"], "u-mgr-eng")
    assert s == 200 and j["status"] == "approved" and j["approvals"] == ["u-mgr-eng"]
    assert j["current_approver_id"] is None and j["approvals_required"] == 1
    ev = req("GET", f"/expenses/{e['id']}/audit", "u-emp-01")[1]["items"]
    assert [x["event"] for x in ev] == ["submitted", "approved"]


def test_SPEC_004_AC7_single_approval_escalation_still_works():
    e = sub("u-emp-05", "999.99", "USD")
    s, j = appr(e["id"], "u-mgr-fin")
    assert j["status"] == "approved" and j["approvals"] == ["u-mgr-fin"]


def test_SPEC_004_AC1_exact_threshold_just_below_via_eur_not_rounded():
    e = sub("u-emp-01", "925.92", "EUR")
    assert e["amount_usd"] == "999.99" and e["approvals_required"] == 1
    e = sub("u-emp-01", "925.93", "EUR")
    assert e["amount_usd"] == "1000.00" and e["approvals_required"] == 2


def test_SPEC_004_AC4_get_approvals_lists_second_approver_item():
    e = sub("u-emp-01", "1200.00")
    appr(e["id"], "u-mgr-eng")
    items = req("GET", "/approvals", "u-vp-ops")[1]["items"]
    assert e["id"] in [x["id"] for x in items]
    assert e["id"] not in [x["id"] for x in req("GET", "/approvals", "u-mgr-eng")[1]["items"]]
