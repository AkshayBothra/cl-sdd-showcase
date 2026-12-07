"""SPEC-003-AC4: characterize the check order of contracts/SPEC-002-delta.md D6 (steps 1-7).

Every refusal also asserts the expense and its history are unchanged.
"""
import httpx
import pytest

from spec003_helpers import (CEO, MGR, VP, SUBMITTER, approve, err, events, reject,
                             snapshot, submit)

ACTIONS = ["approve", "reject"]
GOOD_BODY = {"reason": "because"}


def act(svc, action, eid, user, body=GOOD_BODY):
    if action == "approve":
        return approve(svc, eid, user)
    return reject(svc, eid, user, body)


def refused(svc, action, eid, user, status, code, field=None, body=GOOD_BODY, view=SUBMITTER):
    before = snapshot(svc, eid, view)
    err(act(svc, action, eid, user, body), status, code, field)
    assert snapshot(svc, eid, view) == before


def finalize(svc, how):
    e = submit(svc)
    if how == "approved":
        assert approve(svc, e["id"], MGR).status_code == 200
    else:
        assert reject(svc, e["id"], MGR, {"reason": "no"}).status_code == 200
    return e["id"]


# ---- step 1: identity ------------------------------------------------------
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("user", [None, "", "nobody", "U-MGR-ENG"])
def test_spec003_ac4_step1_unauthenticated(svc, action, user):
    """SPEC-003-AC4 step 1"""
    e = submit(svc)
    before = snapshot(svc, e["id"])
    headers = {} if user is None else {"X-User-Id": user}
    r = httpx.post(f"{svc.url}/expenses/{e['id']}/{action}", headers=headers,
                   json=GOOD_BODY, timeout=5)
    err(r, 401, "unauthenticated")
    assert snapshot(svc, e["id"]) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_spec003_ac4_step1_before_404(svc, action):
    """SPEC-003-AC4 step 1: 401 even for an id that does not exist."""
    r = httpx.post(f"{svc.url}/expenses/999999/{action}", timeout=5)
    err(r, 401, "unauthenticated")


# ---- step 2: not found / not visible --------------------------------------
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("user", ["u-emp-02", "u-mgr-fin", "u-mgr-zero"])
def test_spec003_ac4_step2_outsider_404(svc, action, user):
    """SPEC-003-AC4 step 2"""
    e = submit(svc)
    refused(svc, action, e["id"], user, 404, "not_found")


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("path", ["999999", "0", "abc", "01"])
def test_spec003_ac4_step2_nonexistent_404(svc, action, path):
    """SPEC-003-AC4 step 2"""
    r = svc.req("POST", f"/expenses/{path}/{action}", MGR, json=GOOD_BODY)
    err(r, 404, "not_found")


@pytest.mark.parametrize("action", ACTIONS)
def test_spec003_ac4_step2_before_validation(svc, action):
    """SPEC-003-AC4 step 2 precedes step 6 (outsider with an invalid body gets 404)."""
    e = submit(svc)
    r = svc.req("POST", f"/expenses/{e['id']}/{action}", "u-emp-02", content=b"garbage")
    err(r, 404, "not_found")


# ---- step 3: self action ---------------------------------------------------
@pytest.mark.parametrize("action", ACTIONS)
def test_spec003_ac4_step3_self_action_pending(svc, action):
    """SPEC-003-AC4 step 3"""
    e = submit(svc)
    refused(svc, action, e["id"], SUBMITTER, 403, "forbidden")


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("final", ["approved", "rejected"])
def test_spec003_ac4_step3_self_action_on_final_is_403_not_409(svc, action, final):
    """SPEC-003-AC4 step 3 precedes step 4"""
    eid = finalize(svc, final)
    refused(svc, action, eid, SUBMITTER, 403, "forbidden")


@pytest.mark.parametrize("action", ACTIONS)
def test_spec003_ac4_step3_manager_cannot_act_on_own_expense(svc, action):
    """SPEC-003-AC4 step 3: even a user who is the current approver of nothing else."""
    e = submit(svc, user=MGR, amount="1.00")
    assert e["current_approver_id"] == VP
    refused(svc, action, e["id"], MGR, 403, "forbidden", view=MGR)


@pytest.mark.parametrize("action", ACTIONS)
def test_spec003_ac4_step3_self_action_without_manager(svc, action):
    """SPEC-003-AC4 step 3: pending expense with no approver, submitter acts."""
    e = submit(svc, user=CEO, amount="1.00")
    assert e["current_approver_id"] is None and e["status"] == "pending"
    refused(svc, action, e["id"], CEO, 403, "forbidden", view=CEO)


# ---- step 4: final state ---------------------------------------------------
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("final", ["approved", "rejected"])
@pytest.mark.parametrize("user", [MGR, VP, CEO])
def test_spec003_ac4_step4_final_is_409(svc, action, final, user):
    """SPEC-003-AC4 step 4 (also precedes step 5: VP/CEO are not current approvers)"""
    eid = finalize(svc, final)
    refused(svc, action, eid, user, 409, "invalid_state")


@pytest.mark.parametrize("final", ["approved", "rejected"])
def test_spec003_ac4_step4_before_validation(svc, final):
    """SPEC-003-AC4 step 4 precedes step 6"""
    eid = finalize(svc, final)
    before = snapshot(svc, eid)
    r = reject(svc, eid, MGR, content=b"garbage")
    err(r, 409, "invalid_state")
    assert snapshot(svc, eid) == before


# ---- step 5: not current approver -----------------------------------------
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("user", [VP, CEO])
def test_spec003_ac4_step5_chain_member_not_current(svc, action, user):
    """SPEC-003-AC4 step 5"""
    e = submit(svc)
    refused(svc, action, e["id"], user, 403, "forbidden")


@pytest.mark.parametrize("action", ACTIONS)
def test_spec003_ac4_step5_previous_approver_after_escalation(svc, action):
    """SPEC-003-AC4 step 5: mgr-eng escalated, so is no longer current."""
    e = submit(svc, amount="6000.00")
    assert approve(svc, e["id"], MGR).status_code == 200
    refused(svc, action, e["id"], MGR, 403, "forbidden")


def test_spec003_ac4_step5_before_validation(svc):
    """SPEC-003-AC4 step 5 precedes step 6 (non-current with invalid reject body)"""
    e = submit(svc)
    before = snapshot(svc, e["id"])
    err(reject(svc, e["id"], VP, content=b"garbage"), 403, "forbidden")
    err(reject(svc, e["id"], VP, {"reason": ""}), 403, "forbidden")
    assert snapshot(svc, e["id"]) == before


# ---- step 6: reject validation ---------------------------------------------
@pytest.mark.parametrize("body,field", [
    ({}, "reason"), ({"reason": ""}, "reason"), ({"reason": " "}, "reason"),
    ({"reason": "\t\n"}, "reason"), ({"reason": "　"}, "reason"),
    ({"reason": "x" * 501}, "reason"), ({"reason": 5}, "reason"),
    ({"reason": None}, "reason"), ({"reason": ["x"]}, "reason"),
    ({"other": "x"}, "reason"),
])
def test_spec003_ac4_step6_invalid_reason(svc, body, field):
    """SPEC-003-AC4 step 6"""
    e = submit(svc)
    refused(svc, "reject", e["id"], MGR, 422, "validation_error", field, body=body)


@pytest.mark.parametrize("raw", [b"", b"garbage", b"[]", b'"x"', b"null", b"123", b"{"])
def test_spec003_ac4_step6_unusable_body_field_null(svc, raw):
    """SPEC-003-AC4 step 6"""
    e = submit(svc)
    before = snapshot(svc, e["id"])
    err(svc.req("POST", f"/expenses/{e['id']}/reject", MGR, content=raw),
        422, "validation_error", None)
    assert snapshot(svc, e["id"]) == before


def test_spec003_ac4_step6_boundary_reasons_accepted(svc):
    """SPEC-003-AC4 step 6: 1 and 500 characters are valid (positive edge)."""
    a, b = submit(svc), submit(svc)
    assert reject(svc, a["id"], MGR, {"reason": "x"}).status_code == 200
    assert reject(svc, b["id"], MGR, {"reason": "\U0001F600" * 500}).status_code == 200


def test_spec003_ac4_approve_ignores_body(svc):
    """SPEC-003-AC4 (approve body is ignored, even garbage)"""
    e = submit(svc)
    r = svc.req("POST", f"/expenses/{e['id']}/approve", MGR, content=b"garbage")
    assert r.status_code == 200 and r.json()["status"] == "approved"


# ---- step 7: approve, not within limit, no manager --------------------------
def test_spec003_ac4_step7_no_manager_over_limit(svc):
    """SPEC-003-AC4 step 7"""
    e = submit(svc, amount="100000.01")
    approve(svc, e["id"], MGR)
    approve(svc, e["id"], VP)
    refused(svc, "approve", e["id"], CEO, 403, "forbidden")


def test_spec003_ac4_step7_after_step_6_not_applicable_to_reject(svc):
    """SPEC-003-AC4 step 7 applies to approve only; reject at the top succeeds."""
    e = submit(svc, amount="100000.01")
    approve(svc, e["id"], MGR)
    approve(svc, e["id"], VP)
    r = reject(svc, e["id"], CEO, {"reason": "over"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert [x["event"] for x in events(svc, e["id"], SUBMITTER)][-1] == "rejected"
