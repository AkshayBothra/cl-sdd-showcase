"""Locks SPEC-002 AC5 and AC7: the check order of delta D6, steps 1-7 (SEC-FF-01).

Every refusal asserts status and error.code and that the expense and history are unchanged.
"""
import pytest


def refused(svc, eid, resp, status, code, field=None):
    st, b = resp
    assert st == status
    assert set(b) == {"error"}
    assert set(b["error"]) == {"code", "message", "field"}
    assert b["error"]["code"] == code
    assert b["error"]["field"] == field


def act(svc, action, uid, eid, body=None, raw=None):
    if action == "approve":
        return svc.req("POST", "/expenses/%s/approve" % eid, uid, raw=raw)
    if raw is None and body is None:
        body = {"reason": "because"}
    return svc.req("POST", "/expenses/%s/reject" % eid, uid, body, raw=raw)


ACTIONS = ["approve", "reject"]


# ---- step 1: identity
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("uid", [None, "", "nobody", "U-MGR-ENG"])
def test_step1_unauthenticated(svc, action, uid):
    e = svc.new()
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, uid, e["id"]), 401, "unauthenticated")
    refused(svc, e["id"], act(svc, action, uid, 999), 401, "unauthenticated")      # before 404
    refused(svc, e["id"], act(svc, action, uid, e["id"], raw=b"junk"), 401, "unauthenticated")  # before 422
    assert svc.snapshot(e["id"]) == before


# ---- step 2: not found / not visible
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("sid", ["999", "0", "01", "1.0", "abc", "-1", "99999999999999999999"])
def test_step2_nonexistent(svc, action, sid):
    e = svc.new()
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-mgr-eng", sid), 404, "not_found")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("outsider", ["u-mgr-fin", "u-emp-02", "u-mgr-zero", "u-emp-06"])
def test_step2_outsider_sees_404_not_403(svc, action, outsider):
    e = svc.new("u-emp-01")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, outsider, e["id"]), 404, "not_found")
    # 404 also beats the 422 check
    refused(svc, e["id"], act(svc, action, outsider, e["id"], raw=b"junk"), 404, "not_found")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_step2_outsider_on_final_expense_is_404_not_409(svc, action):
    e = svc.new("u-emp-01")
    svc.approve("u-mgr-eng", e["id"])
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-mgr-fin", e["id"]), 404, "not_found")
    assert svc.snapshot(e["id"]) == before


def test_step2_subordinate_cannot_act_on_managers_expense(svc):
    e = svc.new("u-mgr-eng")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, "approve", "u-emp-01", e["id"]), 404, "not_found")
    refused(svc, e["id"], act(svc, "reject", "u-mgr-zero", e["id"]), 404, "not_found")
    assert svc.snapshot(e["id"]) == before


# ---- step 3: self-approval / self-rejection
@pytest.mark.parametrize("action", ACTIONS)
def test_step3_self_pending(svc, action):
    e = svc.new("u-emp-01")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-emp-01", e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_step3_self_beats_validation(svc, action):
    e = svc.new("u-emp-01")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-emp-01", e["id"], raw=b"junk"), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("final", ["approve", "reject"])
def test_step3_self_on_final_is_403_not_409(svc, action, final):
    e = svc.new("u-emp-01")
    act(svc, final, "u-mgr-eng", e["id"])
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-emp-01", e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_step3_self_with_nobody_to_approve(svc, action):
    e = svc.new("u-ceo")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-ceo", e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_step3_manager_cannot_act_on_own_expense(svc, action):
    e = svc.new("u-mgr-eng", amount="1.00")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-mgr-eng", e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


# ---- step 4: not pending
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("final", ["approve", "reject"])
@pytest.mark.parametrize("actor", ["u-mgr-eng", "u-vp-ops", "u-ceo"])
def test_step4_final_expense_is_409(svc, action, final, actor):
    e = svc.new("u-emp-01")
    assert act(svc, final, "u-mgr-eng", e["id"])[0] == 200
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, actor, e["id"]), 409, "invalid_state")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("final", ["approve", "reject"])
def test_step4_beats_validation(svc, final):
    e = svc.new("u-emp-01")
    act(svc, final, "u-mgr-eng", e["id"])
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, "reject", "u-mgr-eng", e["id"], raw=b"junk"), 409, "invalid_state")
    refused(svc, e["id"], act(svc, "reject", "u-mgr-eng", e["id"], body={"reason": ""}), 409, "invalid_state")
    assert svc.snapshot(e["id"]) == before


def test_step4_double_approval_and_reject_after_approve(svc):
    e = svc.new("u-emp-01")
    assert svc.approve("u-mgr-eng", e["id"])[0] == 200
    refused(svc, e["id"], svc.approve("u-mgr-eng", e["id"]), 409, "invalid_state")
    refused(svc, e["id"], svc.reject("u-mgr-eng", e["id"]), 409, "invalid_state")
    assert [x["event"] for x in svc.audit("u-emp-01", e["id"])[1]["items"]] == ["submitted", "approved"]


def test_step4_rejected_stays_rejected(svc):
    e = svc.new("u-emp-01")
    svc.reject("u-mgr-eng", e["id"], "first")
    refused(svc, e["id"], svc.reject("u-mgr-eng", e["id"], "second"), 409, "invalid_state")
    st, b = svc.get("u-emp-01", e["id"])
    assert b["status"] == "rejected" and b["rejection_reason"] == "first"


# ---- step 5: not the current approver
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("actor", ["u-vp-ops", "u-ceo"])
def test_step5_chain_member_not_current(svc, action, actor):
    e = svc.new("u-emp-01")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, actor, e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_step5_beats_validation(svc, action):
    e = svc.new("u-emp-01")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-vp-ops", e["id"], raw=b"junk"), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_step5_previous_approver_after_escalation(svc, action):
    e = svc.new("u-emp-01", amount="6000.00")
    svc.approve("u-mgr-eng", e["id"])
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-mgr-eng", e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before
    # and the ceo is not current either
    refused(svc, e["id"], act(svc, action, "u-ceo", e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_step5_skipping_the_chain_is_refused(svc, action):
    e = svc.new("u-emp-06")   # current approver u-mgr-zero; u-mgr-eng is higher in chain
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], act(svc, action, "u-mgr-eng", e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


# ---- step 6: reject validation
@pytest.mark.parametrize("body", [
    {}, {"reason": ""}, {"reason": "   "}, {"reason": "\t\n"}, {"reason": " "}, {"reason": "x" * 501},
    {"reason": "\U0001F600" * 501}, {"reason": None}, {"reason": 5}, {"reason": ["a"]}, {"reason": True},
    {"Reason": "x"}, {"other": "x"},
])
def test_step6_invalid_reason(svc, body):
    e = svc.new("u-emp-01")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], svc.req("POST", "/expenses/%d/reject" % e["id"], "u-mgr-eng", body),
            422, "validation_error", "reason")
    assert svc.snapshot(e["id"]) == before


@pytest.mark.parametrize("raw", [b"", b"junk", b"{", b"[]", b'["reason"]', b'"reason"', b"null", b"1"])
def test_step6_body_unusable(svc, raw):
    e = svc.new("u-emp-01")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], svc.req("POST", "/expenses/%d/reject" % e["id"], "u-mgr-eng", raw=raw),
            422, "validation_error", None)
    assert svc.snapshot(e["id"]) == before


def test_step6_still_pending_and_can_retry(svc):
    e = svc.new("u-emp-01")
    svc.reject("u-mgr-eng", e["id"], "")
    assert svc.get("u-emp-01", e["id"])[1]["status"] == "pending"
    assert svc.reject("u-mgr-eng", e["id"], "ok")[0] == 200


# ---- step 7: approve with no one to escalate to
def test_step7_over_limit_no_manager(svc):
    e = svc.new("u-vp-ops", amount="100000.01")
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], svc.approve("u-ceo", e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before
    assert svc.get("u-ceo", e["id"])[1]["current_approver_id"] == "u-ceo"


def test_step7_after_full_escalation_history_unchanged(svc):
    e = svc.new("u-mgr-zero", amount="500000.00", currency="EUR")
    for u in ("u-mgr-eng", "u-vp-ops"):
        assert svc.approve(u, e["id"])[0] == 200
    before = svc.snapshot(e["id"])
    refused(svc, e["id"], svc.approve("u-ceo", e["id"]), 403, "forbidden")
    assert svc.snapshot(e["id"]) == before


def test_failed_requests_leave_other_expenses_alone(svc):
    a = svc.new("u-emp-01")
    b = svc.new("u-emp-01")
    svc.approve("u-vp-ops", a["id"])  # refused
    svc.reject("u-emp-01", b["id"])   # refused
    assert svc.req("GET", "/approvals", "u-mgr-eng")[1]["items"] == [a, b]
