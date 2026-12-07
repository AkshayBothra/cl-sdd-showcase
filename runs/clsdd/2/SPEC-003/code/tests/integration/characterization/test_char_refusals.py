"""SPEC-003 AC4 / SEC-FF-01 (locks SPEC-002 AC5, AC7): refusals in the D6 check order."""
import pytest

from char_support import (CEO, EMP1, EMP2, MGR_ENG, MGR_FIN, VP, assert_err, svc)  # noqa: F401

ACTIONS = ["approve", "reject"]


def do(svc, eid, user, action, reason="r"):
    if action == "approve":
        return svc.act(eid, user, "approve")
    return svc.reject(eid, user, reason)


def refused(svc, eid, viewer, res, status, code, field=None):
    """Assert the refusal and that the expense and its history are unchanged."""
    before = svc.snap(eid, viewer) if eid is not None else None
    # `res` is a callable so the snapshot is taken first
    assert_err(res(), status, code, field)
    if eid is not None:
        assert svc.snap(eid, viewer) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_SPEC_003_AC4_step1_unauthenticated(svc, action):
    e = svc.submit(EMP1)
    for hdr in (None, "", "u-nobody"):
        h = {"X-User-Id": hdr} if hdr is not None else {}
        before = svc.snap(e["id"], EMP1)
        assert_err(svc.req("POST", f"/expenses/{e['id']}/{action}", data={"reason": "r"}, headers=h),
                   401, "unauthenticated")
        assert_err(svc.req("POST", f"/expenses/999/{action}", headers=h), 401, "unauthenticated")
        assert svc.snap(e["id"], EMP1) == before


@pytest.mark.parametrize("action", ACTIONS)
def test_SPEC_003_AC4_step2_not_found_or_not_visible(svc, action):
    e = svc.submit(EMP1)
    for path in ("999", "0", "01", "abc", "1.0", "99999999999999999999999"):
        assert_err(svc.req("POST", f"/expenses/{path}/{action}", MGR_ENG, data={"reason": "r"}),
                   404, "not_found")
    # outsiders (not submitter, not in chain) get 404 even though expense exists and body is invalid
    for outsider in (EMP2, MGR_FIN):
        refused(svc, e["id"], EMP1, lambda: svc.req("POST", f"/expenses/{e['id']}/{action}", outsider, raw=b"x"),
                404, "not_found")


@pytest.mark.parametrize("action", ACTIONS)
def test_SPEC_003_AC4_step3_self_action_forbidden_even_when_final(svc, action):
    e = svc.submit(EMP1)
    refused(svc, e["id"], EMP1, lambda: do(svc, e["id"], EMP1, action), 403, "forbidden")
    # a manager acting on their own pending expense (their approver is VP): still self
    m = svc.submit(MGR_ENG)
    refused(svc, m["id"], VP, lambda: do(svc, m["id"], MGR_ENG, action), 403, "forbidden")
    # submitter on a final expense: 403 (step 3) before 409 (step 4)
    svc.act(e["id"], MGR_ENG, "approve")
    refused(svc, e["id"], EMP1, lambda: do(svc, e["id"], EMP1, action), 403, "forbidden")
    r = svc.submit(EMP1)
    svc.reject(r["id"], MGR_ENG)
    refused(svc, r["id"], EMP1, lambda: do(svc, r["id"], EMP1, action), 403, "forbidden")


@pytest.mark.parametrize("action", ACTIONS)
def test_SPEC_003_AC4_step3_before_step6_invalid_reason(svc, action):
    e = svc.submit(EMP1)
    refused(svc, e["id"], EMP1, lambda: svc.req("POST", f"/expenses/{e['id']}/reject", EMP1, raw=b"nope"),
            403, "forbidden")


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("final", ["approved", "rejected"])
def test_SPEC_003_AC4_step4_invalid_state_on_final_expense(svc, action, final):
    e = svc.submit(EMP1)
    i = e["id"]
    if final == "approved":
        assert svc.act(i, MGR_ENG, "approve")[0] == 200
    else:
        assert svc.reject(i, MGR_ENG)[0] == 200
    for caller in (MGR_ENG, VP, CEO):   # former approver, non-current chain members
        refused(svc, i, EMP1, lambda: do(svc, i, caller, action), 409, "invalid_state")
    # 409 comes before the reason check (step 6)
    refused(svc, i, EMP1, lambda: svc.req("POST", f"/expenses/{i}/{action}", MGR_ENG, raw=b"nope"),
            409, "invalid_state")


@pytest.mark.parametrize("action", ACTIONS)
def test_SPEC_003_AC4_step5_not_current_approver(svc, action):
    e = svc.submit(EMP1)
    i = e["id"]
    for caller in (VP, CEO):            # chain members who are not the current approver
        refused(svc, i, EMP1, lambda: do(svc, i, caller, action), 403, "forbidden")
    # after escalation the previous approver is no longer current
    big = svc.submit(EMP1, amount="6000.00")
    svc.act(big["id"], MGR_ENG, "approve")
    refused(svc, big["id"], EMP1, lambda: do(svc, big["id"], MGR_ENG, action), 403, "forbidden")
    refused(svc, big["id"], EMP1, lambda: do(svc, big["id"], CEO, action), 403, "forbidden")


def test_SPEC_003_AC4_step5_before_step6_invalid_reason(svc):
    e = svc.submit(EMP1)
    refused(svc, e["id"], EMP1, lambda: svc.req("POST", f"/expenses/{e['id']}/reject", VP, raw=b"nope"),
            403, "forbidden")


def test_SPEC_003_AC4_pending_without_approver_nobody_else_can_act(svc):
    e = svc.submit(CEO)
    for caller in (MGR_ENG, VP, EMP1):
        refused(svc, e["id"], CEO, lambda: svc.act(e["id"], caller, "approve"), 404, "not_found")
        refused(svc, e["id"], CEO, lambda: svc.reject(e["id"], caller), 404, "not_found")
    refused(svc, e["id"], CEO, lambda: svc.act(e["id"], CEO, "approve"), 403, "forbidden")
    refused(svc, e["id"], CEO, lambda: svc.reject(e["id"], CEO), 403, "forbidden")


@pytest.mark.parametrize("raw", [b"", b"nope", b"[]", b'"s"', b"null", b"5"])
def test_SPEC_003_AC4_step6_reject_body_not_object(svc, raw):
    e = svc.submit(EMP1)
    refused(svc, e["id"], EMP1, lambda: svc.req("POST", f"/expenses/{e['id']}/reject", MGR_ENG, raw=raw),
            422, "validation_error", None)


@pytest.mark.parametrize("data", [{}, {"reason": ""}, {"reason": " "}, {"reason": "\t\n"}, {"reason": "x" * 501},
                                  {"reason": 5}, {"reason": None}, {"reason": ["r"]}, {"Reason": "r"},
                                  {"reason": True}])
def test_SPEC_003_AC4_step6_reject_invalid_reason(svc, data):
    e = svc.submit(EMP1)
    refused(svc, e["id"], EMP1, lambda: svc.act(e["id"], MGR_ENG, "reject", data=data),
            422, "validation_error", "reason")


def test_SPEC_003_AC4_step7_approve_no_manager_not_within_limit(svc):
    e = svc.submit(EMP1, amount="100000.01")
    svc.act(e["id"], MGR_ENG, "approve")
    svc.act(e["id"], VP, "approve")
    refused(svc, e["id"], EMP1, lambda: svc.act(e["id"], CEO, "approve"), 403, "forbidden")


def test_SPEC_003_AC4_refusal_after_refusal_still_actionable(svc):
    e = svc.submit(EMP1)
    assert_err(svc.act(e["id"], EMP1, "approve"), 403, "forbidden")
    assert_err(svc.reject(e["id"], MGR_ENG, ""), 422, "validation_error", "reason")
    assert svc.act(e["id"], MGR_ENG, "approve")[1]["status"] == "approved"
    assert len(svc.audit(e["id"], EMP1)) == 2
