"""Locks SPEC-002 AC5 and AC7: the check order of delta D6, steps 1-7.

Every refusal also asserts the expense and its history are unchanged.
"""
import pytest

from charlib import assert_error

ACTIONS = ["approve", "reject"]


def act(c, action, eid, user, body=None, raw=None):
    if action == "reject" and body is None and raw is None:
        body = {"reason": "because"}
    return c.call("POST", "/expenses/%s/%s" % (eid, action), user, body, raw)


def unchanged(c, eid, viewer, fn):
    before = c.snapshot(eid, viewer)
    resp = fn()
    assert c.snapshot(eid, viewer) == before
    return resp


# ---- step 1: identity ---------------------------------------------------------------

@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("user", [None, "", "nobody", "U-MGR-ENG"])
def test_step1_unauthenticated(c, action, user):
    e = c.submit("u-emp-01")
    resp = unchanged(c, e["id"], "u-emp-01", lambda: act(c, action, e["id"], user))
    assert_error(resp, 401, "unauthenticated")


@pytest.mark.parametrize("action", ACTIONS)
def test_step1_before_404(c, action):
    assert_error(act(c, action, 999, None), 401, "unauthenticated")
    assert_error(act(c, action, "abc", "ghost"), 401, "unauthenticated")


# ---- step 2: not found / not visible --------------------------------------------------

@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("sid", ["999", "0", "abc", "01", "1.0", "-1"])
def test_step2_unknown_id(c, action, sid):
    c.submit("u-emp-01")
    assert_error(act(c, action, sid, "u-mgr-eng"), 404, "not_found")


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("user", ["u-emp-02", "u-mgr-fin", "u-mgr-zero", "u-emp-04"])
def test_step2_outsider(c, action, user):
    e = c.submit("u-emp-01")
    resp = unchanged(c, e["id"], "u-emp-01", lambda: act(c, action, e["id"], user))
    assert_error(resp, 404, "not_found")


@pytest.mark.parametrize("action", ACTIONS)
def test_step2_before_state_and_validation(c, action):
    e = c.submit("u-emp-01")
    c.approve(e["id"], "u-mgr-eng")      # now final
    assert_error(act(c, action, e["id"], "u-emp-02"), 404, "not_found")
    assert_error(act(c, action, e["id"], "u-mgr-fin", raw=b"junk"), 404, "not_found")


def test_step2_subordinate_of_submitter_is_outsider(c):
    e = c.submit("u-mgr-eng")
    assert_error(act(c, "approve", e["id"], "u-emp-01"), 404, "not_found")
    assert_error(act(c, "reject", e["id"], "u-emp-01"), 404, "not_found")


# ---- step 3: self approval / rejection -------------------------------------------------

@pytest.mark.parametrize("action", ACTIONS)
def test_step3_submitter_on_pending(c, action):
    e = c.submit("u-emp-01")
    resp = unchanged(c, e["id"], "u-emp-01", lambda: act(c, action, e["id"], "u-emp-01"))
    assert_error(resp, 403, "forbidden")


@pytest.mark.parametrize("action", ACTIONS)
def test_step3_submitter_with_no_manager(c, action):
    e = c.submit("u-ceo")
    resp = unchanged(c, e["id"], "u-ceo", lambda: act(c, action, e["id"], "u-ceo"))
    assert_error(resp, 403, "forbidden")


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("final", ["approved", "rejected"])
def test_step3_before_409(c, action, final):
    e = c.submit("u-emp-01")
    (c.approve if final == "approved" else c.reject)(e["id"], "u-mgr-eng")
    resp = unchanged(c, e["id"], "u-emp-01", lambda: act(c, action, e["id"], "u-emp-01"))
    assert_error(resp, 403, "forbidden")


def test_step3_before_validation_of_reason(c):
    e = c.submit("u-emp-01")
    assert_error(act(c, "reject", e["id"], "u-emp-01", raw=b"junk"), 403, "forbidden")


def test_step3_manager_cannot_approve_own_expense_even_as_approver_of_chain(c):
    e = c.submit("u-mgr-eng")
    assert c.snapshot(e["id"], "u-mgr-eng")[0]["current_approver_id"] == "u-vp-ops"
    assert_error(act(c, "approve", e["id"], "u-mgr-eng"), 403, "forbidden")
    assert_error(act(c, "reject", e["id"], "u-mgr-eng"), 403, "forbidden")


# ---- step 4: not pending -----------------------------------------------------------------

@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("final", ["approved", "rejected"])
def test_step4_final_expense_current_approver(c, action, final):
    e = c.submit("u-emp-01", amount="100.00", currency="USD")
    (c.approve if final == "approved" else c.reject)(e["id"], "u-mgr-eng")
    resp = unchanged(c, e["id"], "u-emp-01", lambda: act(c, action, e["id"], "u-mgr-eng"))
    assert_error(resp, 409, "invalid_state")


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("final", ["approved", "rejected"])
@pytest.mark.parametrize("user", ["u-vp-ops", "u-ceo"])
def test_step4_final_expense_other_chain_member(c, action, final, user):
    e = c.submit("u-emp-01", amount="100.00", currency="USD")
    (c.approve if final == "approved" else c.reject)(e["id"], "u-mgr-eng")
    resp = unchanged(c, e["id"], "u-emp-01", lambda: act(c, action, e["id"], user))
    assert_error(resp, 409, "invalid_state")


@pytest.mark.parametrize("final", ["approved", "rejected"])
def test_step4_before_reason_validation(c, final):
    e = c.submit("u-emp-01", amount="100.00", currency="USD")
    (c.approve if final == "approved" else c.reject)(e["id"], "u-mgr-eng")
    assert_error(act(c, "reject", e["id"], "u-mgr-eng", raw=b"junk"), 409, "invalid_state")
    assert_error(act(c, "reject", e["id"], "u-mgr-eng", body={"reason": ""}), 409, "invalid_state")


def test_step4_final_stays_final_after_repeated_attempts(c):
    e = c.submit("u-emp-01")
    c.reject(e["id"], "u-mgr-eng", "first")
    before = c.snapshot(e["id"], "u-emp-01")
    for user in ("u-mgr-eng", "u-vp-ops"):
        for action in ACTIONS:
            assert act(c, action, e["id"], user)[0] == 409
    assert c.snapshot(e["id"], "u-emp-01") == before
    assert before[0]["rejection_reason"] == "first"


# ---- step 5: not the current approver ------------------------------------------------------

@pytest.mark.parametrize("action", ACTIONS)
def test_step5_chain_member_not_current_approver(c, action):
    e = c.submit("u-emp-01")   # current approver u-mgr-eng
    for user in ("u-vp-ops", "u-ceo"):
        resp = unchanged(c, e["id"], "u-emp-01", lambda: act(c, action, e["id"], user))
        assert_error(resp, 403, "forbidden")


@pytest.mark.parametrize("action", ACTIONS)
def test_step5_previous_approver_after_escalation(c, action):
    e = c.submit("u-emp-01", amount="6000.00", currency="USD")
    assert c.approve(e["id"], "u-mgr-eng")[0] == 200
    resp = unchanged(c, e["id"], "u-emp-01", lambda: act(c, action, e["id"], "u-mgr-eng"))
    assert_error(resp, 403, "forbidden")


def test_step5_before_reason_validation(c):
    e = c.submit("u-emp-01")
    assert_error(act(c, "reject", e["id"], "u-vp-ops", raw=b"junk"), 403, "forbidden")
    assert_error(act(c, "reject", e["id"], "u-vp-ops", body={"reason": ""}), 403, "forbidden")


def test_step5_before_limit_check(c):
    # u-ceo is not the current approver even though the amount is beyond every limit
    e = c.submit("u-emp-01", amount="999999999.99", currency="USD")
    assert_error(act(c, "approve", e["id"], "u-ceo"), 403, "forbidden")


# ---- step 6: reject reason validation ----------------------------------------------------------

@pytest.mark.parametrize("body", [
    {}, {"reason": None}, {"reason": 5}, {"reason": True}, {"reason": ["x"]}, {"reason": ""},
    {"reason": " "}, {"reason": "\t\n"}, {"reason": " 　"}, {"reason": "x" * 501},
    {"reason": "\U0001F600" * 501}, {"other": "x"},
])
def test_step6_invalid_reason_field(c, body):
    e = c.submit("u-emp-01")
    resp = unchanged(c, e["id"], "u-emp-01", lambda: act(c, "reject", e["id"], "u-mgr-eng", body=body))
    assert_error(resp, 422, "validation_error", "reason")


@pytest.mark.parametrize("raw", [b"", b"junk", b"[]", b'["reason"]', b"null", b'"x"', b"7", b'{"reason": '])
def test_step6_unusable_body(c, raw):
    e = c.submit("u-emp-01")
    resp = unchanged(c, e["id"], "u-emp-01",
                     lambda: c.call("POST", "/expenses/%d/reject" % e["id"], "u-mgr-eng", raw=raw))
    assert_error(resp, 422, "validation_error", None)


def test_step6_failed_validation_leaves_expense_actionable(c):
    e = c.submit("u-emp-01")
    assert act(c, "reject", e["id"], "u-mgr-eng", body={})[0] == 422
    assert c.reject(e["id"], "u-mgr-eng", "ok")[0] == 200


def test_step6_applies_to_over_limit_approver_with_no_manager(c):
    e = c.submit("u-vp-ops", amount="999999999.99", currency="USD")
    assert_error(act(c, "reject", e["id"], "u-ceo", body={}), 422, "validation_error", "reason")


# ---- step 7: approve, no manager and not within limit ----------------------------------------------

def test_step7_no_manager_not_within_limit(c):
    e = c.submit("u-vp-ops", amount="100000.01", currency="USD")
    resp = unchanged(c, e["id"], "u-vp-ops", lambda: act(c, "approve", e["id"], "u-ceo"))
    assert_error(resp, 403, "forbidden")


def test_step7_by_conversion_over_limit(c):
    e = c.submit("u-vp-ops", amount="92593.00", currency="EUR")   # exact 100000.44
    assert_error(act(c, "approve", e["id"], "u-ceo"), 403, "forbidden")
    e2 = c.submit("u-vp-ops", amount="92592.59", currency="EUR")  # exact 99999.9972
    # SPEC-004: within limit but no manager for a second approver -> 403
    assert_error(act(c, "approve", e2["id"], "u-ceo"), 403, "forbidden")


def test_step7_ignores_body_for_approve(c):
    e = c.submit("u-emp-01")
    assert c.call("POST", "/expenses/%d/approve" % e["id"], "u-mgr-eng", raw=b"junk")[0] == 200


def test_pending_without_approver_cannot_be_acted_on(c):
    e = c.submit("u-ceo")
    assert e["current_approver_id"] is None
    for user in ("u-ceo", "u-emp-01", "u-vp-ops"):
        for action in ACTIONS:
            assert act(c, action, e["id"], user)[0] in (403, 404)
    assert c.call("GET", "/expenses/%d" % e["id"], "u-ceo")[1]["status"] == "pending"
    assert len(c.history(e["id"], "u-ceo")) == 1
    assert_error(act(c, "approve", e["id"], "u-ceo"), 403, "forbidden")
    assert_error(act(c, "approve", e["id"], "u-vp-ops"), 404, "not_found")
