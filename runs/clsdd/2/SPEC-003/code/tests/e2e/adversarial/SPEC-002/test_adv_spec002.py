"""Adversarial black-box tests for SPEC-002. Org (observed): u-emp-01 -> u-mgr-eng(limit 5000) -> u-vp-ops -> u-ceo."""
import json
import os
import urllib.request as u

import pytest

BASE = os.environ.get("CL_SDD_BASE_URL")
pytestmark = pytest.mark.skipif(not BASE, reason="CL_SDD_BASE_URL unset")

SUB, MGR, VP, CEO = "u-emp-01", "u-mgr-eng", "u-vp-ops", "u-ceo"


def call(method, path, user, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    h = {} if user is None else {"X-User-Id": user}
    r = u.Request(BASE + path, data=data, headers=h, method=method)
    try:
        a = u.urlopen(r)
        return a.status, json.loads(a.read())
    except u.HTTPError as e:
        return e.code, json.loads(e.read())


def sub(amount="10.00", cur="USD", user=SUB):
    s, j = call("POST", "/expenses", user, {"amount": amount, "currency": cur, "category": "meals", "description": "d"})
    assert s == 201, j
    return j


def snap(i, user=SUB):
    return call("GET", "/expenses/%d" % i, user), call("GET", "/expenses/%d/audit" % i, user)


def test_SPEC_002_AC1_routing_and_events():
    e = sub()
    assert e["current_approver_id"] == MGR and e["rejection_reason"] is None and e["status"] == "pending"
    ev = call("GET", "/expenses/%d/audit" % e["id"], SUB)[1]["items"]
    assert len(ev) == 1 and ev[0]["assigned_to"] == MGR and ev[0]["reason"] is None


def test_SPEC_002_AC1_approvals_list_exact_and_ordered():
    a, b = sub(), sub()
    s, j = call("GET", "/approvals", MGR)
    ids = [x["id"] for x in j["items"]]
    assert s == 200 and ids == sorted(ids) and a["id"] in ids and b["id"] in ids
    assert all(x["status"] == "pending" and x["current_approver_id"] == MGR for x in j["items"])
    call("POST", "/expenses/%d/approve" % a["id"], MGR)
    ids2 = [x["id"] for x in call("GET", "/approvals", MGR)[1]["items"]]
    assert a["id"] not in ids2 and b["id"] in ids2
    assert call("GET", "/approvals", SUB)[1] == {"items": [] } or all(
        x["current_approver_id"] == SUB for x in call("GET", "/approvals", SUB)[1]["items"])


def test_SPEC_002_AC1_approvals_requires_identity():
    assert call("GET", "/approvals", None)[0] == 401
    assert call("GET", "/approvals", "nobody")[0] == 401


def test_SPEC_002_AC1_no_manager_submitter():
    e = sub(user=CEO)
    assert e["current_approver_id"] is None
    ev = call("GET", "/expenses/%d/audit" % e["id"], CEO)[1]["items"][0]
    assert ev["assigned_to"] is None
    before = snap(e["id"], CEO)
    for who in (CEO, MGR, VP):
        for act in ("approve", "reject"):
            s, j = call("POST", "/expenses/%d/%s" % (e["id"], act), who, {"reason": "r"})
            assert s in (403, 404), (who, act, s)
    assert snap(e["id"], CEO) == before


def test_SPEC_002_AC2_approve_at_limit_exact():
    e = sub("5000.00")
    s, j = call("POST", "/expenses/%d/approve" % e["id"], MGR)
    assert s == 200 and j["status"] == "approved" and j["current_approver_id"] is None
    ev = call("GET", "/expenses/%d/audit" % e["id"], SUB)[1]["items"]
    assert ev[-1] == {**ev[-1], "event": "approved", "actor_id": MGR, "from_status": "pending",
                      "to_status": "approved", "assigned_to": None, "reason": None, "seq": 2}


def test_SPEC_002_AC2_converted_below_limit_with_rounding_up_display():
    # 4629.62 EUR * 1.08 = 4999.9896 exact -> within limit 5000
    e = sub("4629.62", "EUR")
    s, j = call("POST", "/expenses/%d/approve" % e["id"], MGR)
    assert s == 200 and j["status"] == "approved", j


def test_SPEC_002_AC3_one_cent_over_escalates():
    e = sub("5000.01")
    s, j = call("POST", "/expenses/%d/approve" % e["id"], MGR)
    assert s == 200 and j["status"] == "pending" and j["current_approver_id"] == VP
    ev = call("GET", "/expenses/%d/audit" % e["id"], SUB)[1]["items"]
    assert ev[-1]["event"] == "escalated" and ev[-1]["actor_id"] == MGR and ev[-1]["assigned_to"] == VP
    assert ev[-1]["from_status"] == ev[-1]["to_status"] == "pending" and ev[-1]["seq"] == 2


def test_SPEC_002_AC3_display_equals_limit_but_exact_exceeds():
    # 4629.63 EUR * 1.08 = 5000.0004 exact; amount_usd displays 5000.00
    e = sub("4629.63", "EUR")
    assert e["amount_usd"] == "5000.00"
    s, j = call("POST", "/expenses/%d/approve" % e["id"], MGR)
    assert s == 200 and j["status"] == "pending" and j["current_approver_id"] == VP, j


def test_SPEC_002_AC3_top_of_chain_over_limit_forbidden_no_change():
    e = sub("999999999.99", "GBP")
    for who in (MGR, VP):
        assert call("POST", "/expenses/%d/approve" % e["id"], who)[0] == 200
    before = snap(e["id"])
    s, j = call("POST", "/expenses/%d/approve" % e["id"], CEO)
    assert s == 403 and j["error"]["code"] == "forbidden" and j["error"]["field"] is None
    assert snap(e["id"]) == before
    # reject still allowed at the top regardless of limit
    s, j = call("POST", "/expenses/%d/reject" % e["id"], CEO, {"reason": "too much"})
    assert s == 200 and j["status"] == "rejected"


def test_SPEC_002_AC3_full_climb_history():
    e = sub("20000.00")
    assert call("POST", "/expenses/%d/approve" % e["id"], MGR)[1]["current_approver_id"] == VP
    s, j = call("POST", "/expenses/%d/approve" % e["id"], VP)
    assert s == 200
    evs = [x["event"] for x in call("GET", "/expenses/%d/audit" % e["id"], SUB)[1]["items"]]
    assert evs[:2] == ["submitted", "escalated"] and len(evs) == 3 and evs[2] in ("escalated", "approved")


def test_SPEC_002_AC4_reject_ok_and_reason_exact():
    reason = "  not ok é中  "
    e = sub()
    s, j = call("POST", "/expenses/%d/reject" % e["id"], MGR, {"reason": reason, "extra": 1})
    assert s == 200 and j["status"] == "rejected" and j["current_approver_id"] is None and j["rejection_reason"] == reason
    ev = call("GET", "/expenses/%d/audit" % e["id"], SUB)[1]["items"][-1]
    assert ev["event"] == "rejected" and ev["reason"] == reason and ev["assigned_to"] is None
    assert call("GET", "/expenses/%d" % e["id"], SUB)[1]["rejection_reason"] == reason


def test_SPEC_002_AC4_reason_length_boundaries():
    for r, ok in (("a", True), ("a" * 500, True), ("a" * 501, False), ("é" * 500, True), ("é" * 501, False)):
        e = sub()
        s, j = call("POST", "/expenses/%d/reject" % e["id"], MGR, {"reason": r})
        assert (s == 200) == ok, (len(r), s)
        if not ok:
            assert s == 422 and j["error"]["field"] == "reason"
            assert call("GET", "/expenses/%d" % e["id"], SUB)[1]["status"] == "pending"


@pytest.mark.parametrize("body", [{}, {"reason": ""}, {"reason": "   "}, {"reason": "\t\n"}, {"reason": "  "},
                                  {"reason": None}, {"reason": 5}, {"reason": ["x"]}, {"reason": True}, {"other": "x"}])
def test_SPEC_002_AC4_invalid_reason_field(body):
    e = sub()
    before = snap(e["id"])
    s, j = call("POST", "/expenses/%d/reject" % e["id"], MGR, body)
    assert s == 422 and j["error"]["code"] == "validation_error" and j["error"]["field"] == "reason", (s, j)
    assert snap(e["id"]) == before


@pytest.mark.parametrize("raw", [None, b"", b"garbage", b"[]", b'"x"', b"null", b"5"])
def test_SPEC_002_AC4_non_object_body_field_null(raw):
    e = sub()
    before = snap(e["id"])
    s, j = call("POST", "/expenses/%d/reject" % e["id"], MGR, raw=raw if raw is not None else b"")
    assert s == 422 and j["error"]["field"] is None, (s, j)
    assert snap(e["id"]) == before


def test_SPEC_002_AC5_submitter_self_actions_any_status():
    e = sub()
    before = snap(e["id"])
    for act in ("approve", "reject"):
        s, j = call("POST", "/expenses/%d/%s" % (e["id"], act), SUB, {"reason": "r"})
        assert s == 403 and j["error"]["code"] == "forbidden" and j["error"]["field"] is None
    assert snap(e["id"]) == before
    call("POST", "/expenses/%d/approve" % e["id"], MGR)  # now final
    for act in ("approve", "reject"):
        s, j = call("POST", "/expenses/%d/%s" % (e["id"], act), SUB, {"reason": "r"})
        assert s == 403, "submitter on final expense must be 403 (check 3 before 4)"


def test_SPEC_002_AC5_self_action_even_with_invalid_body():
    e = sub()
    s, j = call("POST", "/expenses/%d/reject" % e["id"], SUB, raw=b"garbage")
    assert s == 403


def test_SPEC_002_AC5_non_current_chain_members():
    e = sub("20000.00")
    before = snap(e["id"])
    for act in ("approve", "reject"):
        for who in (VP, CEO):  # higher, not reached
            s, j = call("POST", "/expenses/%d/%s" % (e["id"], act), who, {"reason": "r"})
            assert s == 403 and j["error"]["code"] == "forbidden", (who, act, s)
    assert snap(e["id"]) == before
    call("POST", "/expenses/%d/approve" % e["id"], MGR)  # escalated
    for act in ("approve", "reject"):
        s, j = call("POST", "/expenses/%d/%s" % (e["id"], act), MGR, {"reason": "r"})
        assert s == 403, "manager that already escalated"


def test_SPEC_002_AC5_forbidden_precedes_validation():
    e = sub()
    s, _ = call("POST", "/expenses/%d/reject" % e["id"], VP, raw=b"garbage")
    assert s == 403


def test_SPEC_002_AC5_validation_precedes_limit_check():
    e = sub("999999999.99", "GBP")
    call("POST", "/expenses/%d/approve" % e["id"], MGR)
    call("POST", "/expenses/%d/approve" % e["id"], VP)
    s, j = call("POST", "/expenses/%d/reject" % e["id"], CEO, {"reason": ""})
    assert s == 422 and j["error"]["field"] == "reason"


def test_SPEC_002_AC6_visibility():
    e = sub()
    i = e["id"]
    for who in (SUB, MGR, VP, CEO):
        assert call("GET", "/expenses/%d" % i, who)[0] == 200
        assert call("GET", "/expenses/%d/audit" % i, who)[0] == 200
    outsiders = [x for x in ("u-emp-02", "u-emp-03", "u-emp-04", "u-emp-05", "u-mgr-fin")]
    before = snap(i)
    seen = 0
    for who in outsiders:
        if call("GET", "/approvals", who)[0] != 200:
            continue
        s, j = call("GET", "/expenses/%d" % i, who)
        if s == 200:
            continue  # may be in chain (e.g. unseen org); skip
        seen += 1
        assert s == 404 and j["error"]["code"] == "not_found" and j["error"]["field"] is None
        assert call("GET", "/expenses/%d/audit" % i, who)[0] == 404
        for act in ("approve", "reject"):
            s, j = call("POST", "/expenses/%d/%s" % (i, act), who, {"reason": "r"})
            assert s == 404, (who, act, s)
    assert seen >= 1, "no outsider found"
    assert snap(i) == before


def test_SPEC_002_AC6_peer_not_visible_and_list_own_only():
    e = sub()
    s, j = call("GET", "/expenses/%d" % e["id"], "u-emp-02")
    assert s == 404
    assert all(x["submitter_id"] == MGR for x in call("GET", "/expenses", MGR)[1]["items"])
    assert all(x["submitter_id"] == SUB for x in call("GET", "/expenses", SUB)[1]["items"])


@pytest.mark.parametrize("p", ["999999", "0", "-1", "abc", "01", "1.0", "1e0"])
def test_SPEC_002_AC6_bad_ids_404(p):
    e = sub()
    s, j = call("POST", "/expenses/%s/approve" % p, MGR)
    assert s == 404 and j["error"]["code"] == "not_found"
    assert call("GET", "/expenses/0%d" % e["id"], SUB)[0] == 404


def test_SPEC_002_AC6_unauthenticated_before_404():
    assert call("POST", "/expenses/999999/approve", None)[0] == 401
    assert call("POST", "/expenses/999999/reject", "ghost", {"reason": "x"})[0] == 401


def test_SPEC_002_AC7_final_expenses_409():
    for final in ("approve", "reject"):
        e = sub()
        if final == "approve":
            call("POST", "/expenses/%d/approve" % e["id"], MGR)
        else:
            call("POST", "/expenses/%d/reject" % e["id"], MGR, {"reason": "no"})
        before = snap(e["id"])
        for who in (MGR, VP, CEO):
            for act in ("approve", "reject"):
                s, j = call("POST", "/expenses/%d/%s" % (e["id"], act), who, {"reason": "r"})
                assert s == 409 and j["error"]["code"] == "invalid_state" and j["error"]["field"] is None, (who, act, s, j)
        # 409 precedes validation
        assert call("POST", "/expenses/%d/reject" % e["id"], MGR, raw=b"garbage")[0] == 409
        assert snap(e["id"]) == before


def test_SPEC_002_AC7_no_double_event_on_repeat_approve():
    e = sub()
    call("POST", "/expenses/%d/approve" % e["id"], MGR)
    call("POST", "/expenses/%d/approve" % e["id"], MGR)
    assert len(call("GET", "/expenses/%d/audit" % e["id"], SUB)[1]["items"]) == 2
