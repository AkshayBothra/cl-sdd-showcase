"""SPEC-003 characterization tests (HTTP only, fresh DB per module).

Test IDs: SPEC-003-AC1 .. SPEC-003-AC4 (function names use underscores).
AC5 (repeatability, DEVIATION listing) and AC6 (no app/ change) are verified by
running this file three times / on its own and by `git diff -- app`.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_http import Server, VALID, TS_RE, err_of  # noqa: E402


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    s = Server(tmp_path_factory.mktemp("db3") / "t.db").start()
    yield s
    s.stop()


def sub(srv, user, amount="100.00", cur="USD", **kw):
    r = srv.req("POST", "/expenses", user, json=dict(VALID, amount=amount, currency=cur, **kw))
    assert r.status_code == 201, r.text
    return r.json()


def act(srv, user, eid, what="approve", **kw):
    return srv.req("POST", f"/expenses/{eid}/{what}", user, **kw)


def hist(srv, user, eid):
    r = srv.req("GET", f"/expenses/{eid}/audit", user)
    assert r.status_code == 200
    return r.json()["items"]


def get(srv, user, eid):
    r = srv.req("GET", f"/expenses/{eid}", user)
    assert r.status_code == 200
    return r.json()


# ---------------------------------------------------------------- AC1
def test_SPEC_003_AC1_submit_each_currency_and_rounding(srv):
    """SPEC-003-AC1: successful POST per currency, amount_usd rounding (api 6.3)."""
    cases = [("12.50", "USD", "12.50", 1), ("925.93", "EUR", "1000.00", 2),
             ("10.05", "INR", "0.12", 1), ("0.04", "INR", "0.00", 1), ("10.00", "GBP", "12.70", 1)]
    last = 0
    for amount, cur, usd, need in cases:
        r = srv.req("POST", "/expenses", "u-emp-01",
                    json={"amount": amount, "currency": cur, "category": "meals",
                          "description": "  keep spaces  "})
        assert r.status_code == 201
        assert r.headers["content-type"].startswith("application/json")
        j = r.json()
        assert j["id"] > last
        last = j["id"]
        assert TS_RE.match(j["created_at"])
        ts = j.pop("created_at")
        assert ts
        assert j == {"id": last, "submitter_id": "u-emp-01", "amount": amount, "currency": cur,
                     "amount_usd": usd, "category": "meals", "description": "  keep spaces  ",
                     "status": "pending", "current_approver_id": "u-mgr-eng",
                     "rejection_reason": None, "approvals_required": need, "approvals": []}


def test_SPEC_003_AC1_validation_each_field(srv):
    """SPEC-003-AC1: every invalid-field rule of api section 7."""
    bad = [
        ("amount", "12.5"), ("amount", "12"), ("amount", "012.50"), ("amount", "-1.00"),
        ("amount", "0.00"), ("amount", ""), ("amount", " "), ("amount", "12.50\n"),
        ("amount", "1e2.00"), ("amount", "1000000000.00"), ("amount", 12.5), ("amount", 12),
        ("amount", None), ("amount", True), ("amount", []),
        ("currency", "usd"), ("currency", "JPY"), ("currency", ""), ("currency", " "),
        ("currency", 1), ("currency", None),
        ("category", "Travel"), ("category", "food"), ("category", ""), ("category", " "),
        ("category", 5), ("category", None),
        ("description", ""), ("description", " \t\n"), ("description", "x" * 501),
        ("description", 5), ("description", None),
    ]
    for f, v in bad:
        err_of(srv.req("POST", "/expenses", "u-emp-01", json=dict(VALID, **{f: v})),
               422, "validation_error", f)
    for f in ("amount", "currency", "category", "description"):
        body = {k: v for k, v in VALID.items() if k != f}
        err_of(srv.req("POST", "/expenses", "u-emp-01", json=body), 422, "validation_error", f)
    # boundaries that are valid
    for d in ("x", "x" * 500, "é" * 500):
        assert srv.req("POST", "/expenses", "u-emp-01",
                       json=dict(VALID, description=d)).status_code == 201
    assert srv.req("POST", "/expenses", "u-emp-01",
                   json=dict(VALID, amount="999999999.99")).status_code == 201
    r = srv.req("POST", "/expenses", "u-emp-01", json=dict(VALID, extra="ignored"))
    assert r.status_code == 201
    # nothing stored by failed requests
    n = len(srv.req("GET", "/expenses", "u-emp-01").json()["items"])
    srv.req("POST", "/expenses", "u-emp-01", json=dict(VALID, amount="0.00"))
    assert len(srv.req("GET", "/expenses", "u-emp-01").json()["items"]) == n


def test_SPEC_003_AC1_two_invalid_fields_and_bad_bodies(srv):
    """SPEC-003-AC1: first invalid field in order; non-object / non-JSON bodies."""
    err_of(srv.req("POST", "/expenses", "u-emp-01",
                   json=dict(VALID, amount="bad", currency="XXX")), 422, "validation_error", "amount")
    err_of(srv.req("POST", "/expenses", "u-emp-01",
                   json=dict(VALID, category="x", description="")), 422, "validation_error", "category")
    err_of(srv.req("POST", "/expenses", "u-emp-01",
                   json=dict(VALID, currency="x", description="")), 422, "validation_error", "currency")
    for raw in ("[]", '"s"', "5", "null", "not json", ""):
        err_of(srv.req("POST", "/expenses", "u-emp-01", content=raw),
               422, "validation_error", None)


def test_SPEC_003_AC1_identity_and_health(srv):
    """SPEC-003-AC1: identity failures (api 4) and GET /health."""
    r = srv.req("GET", "/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert srv.req("GET", "/health", "nobody").json() == {"status": "ok"}
    for user in (None, "", "nobody", "U-EMP-01", "u-emp-01x"):
        err_of(srv.req("POST", "/expenses", user, json=VALID), 401, "unauthenticated", None)
        err_of(srv.req("GET", "/expenses", user), 401, "unauthenticated", None)
        err_of(srv.req("GET", "/expenses/999999", user), 401, "unauthenticated", None)
        err_of(srv.req("GET", "/expenses/1/audit", user), 401, "unauthenticated", None)
    # identity is checked before validation
    err_of(srv.req("POST", "/expenses", "nobody", content="garbage"), 401, "unauthenticated", None)


# ---------------------------------------------------------------- AC2
def test_SPEC_003_AC2_list_own_and_order(srv):
    """SPEC-003-AC2: GET /expenses lists only the caller's, ascending id."""
    assert srv.req("GET", "/expenses", "u-emp-08").json() == {"items": []}
    a = sub(srv, "u-emp-07")
    sub(srv, "u-emp-08")
    b = sub(srv, "u-emp-07")
    items = srv.req("GET", "/expenses", "u-emp-07").json()["items"]
    assert [i["id"] for i in items] == [a["id"], b["id"]]
    assert all(i["submitter_id"] == "u-emp-07" for i in items)
    # chain members do not see subordinates' expenses in the list
    assert all(i["submitter_id"] == "u-mgr-zero"
               for i in srv.req("GET", "/expenses", "u-mgr-zero").json()["items"])


def test_SPEC_003_AC2_read_as_submitter_chain_outsider(srv):
    """SPEC-003-AC2: get + audit for submitter, chain member, outsider."""
    e = sub(srv, "u-emp-07")
    eid = e["id"]
    for who in ("u-emp-07", "u-mgr-zero", "u-mgr-eng", "u-vp-ops", "u-ceo"):
        j = get(srv, who, eid)
        assert j["id"] == eid and j["status"] == "pending"
        ev = hist(srv, who, eid)
        assert len(ev) == 1
        x = ev[0]
        assert TS_RE.match(x.pop("at"))
        assert x == {"seq": 1, "event": "submitted", "actor_id": "u-emp-07", "from_status": None,
                     "to_status": "pending", "assigned_to": "u-mgr-zero", "reason": None}
    for who in ("u-emp-08", "u-mgr-fin", "u-emp-01", "u-emp-05"):
        err_of(srv.req("GET", f"/expenses/{eid}", who), 404, "not_found", None)
        err_of(srv.req("GET", f"/expenses/{eid}/audit", who), 404, "not_found", None)
    # nonexistent and malformed ids are 404
    for bad in ("999999", "0", "-1", "abc", "07", "7.0", "%20"):
        err_of(srv.req("GET", f"/expenses/{bad}", "u-ceo"), 404, "not_found", None)
        err_of(srv.req("GET", f"/expenses/{bad}/audit", "u-ceo"), 404, "not_found", None)
    # outsider cannot approve/reject either, and nothing changes
    err_of(act(srv, "u-emp-08", eid), 404, "not_found", None)
    err_of(act(srv, "u-emp-08", eid, "reject", json={"reason": "x"}), 404, "not_found", None)
    assert len(hist(srv, "u-emp-07", eid)) == 1


# ---------------------------------------------------------------- AC3
def test_SPEC_003_AC3_routing_and_approvals_list(srv):
    """SPEC-003-AC3: routing at submission and GET /approvals."""
    a = sub(srv, "u-emp-04")  # manager u-mgr-fin
    top = sub(srv, "u-ceo")
    assert a["current_approver_id"] == "u-mgr-fin"
    assert top["current_approver_id"] is None and top["status"] == "pending"
    assert hist(srv, "u-ceo", top["id"])[0]["assigned_to"] is None
    b = sub(srv, "u-emp-05")
    items = srv.req("GET", "/approvals", "u-mgr-fin").json()["items"]
    ids = [i["id"] for i in items]
    assert ids == sorted(ids) and {a["id"], b["id"]} <= set(ids)
    assert top["id"] not in ids
    assert all(i["current_approver_id"] == "u-mgr-fin" and i["status"] == "pending" for i in items)
    assert srv.req("GET", "/approvals", "u-emp-04").json() == {"items": []}
    assert top["id"] not in [i["id"] for i in srv.req("GET", "/approvals", "u-ceo").json()["items"]]
    err_of(srv.req("GET", "/approvals"), 401, "unauthenticated", None)
    # once approved it leaves the list
    act(srv, "u-mgr-fin", a["id"])
    assert a["id"] not in [i["id"] for i in srv.req("GET", "/approvals", "u-mgr-fin").json()["items"]]


def test_SPEC_003_AC3_approve_at_exactly_limit(srv):
    """SPEC-003-AC3: equal to the limit is within limit."""
    e = sub(srv, "u-emp-01", "5000.00")  # two approvals since SPEC-004
    r = act(srv, "u-mgr-eng", e["id"])
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "pending" and j["current_approver_id"] == "u-vp-ops"
    assert j["approvals"] == ["u-mgr-eng"]
    j = act(srv, "u-vp-ops", e["id"]).json()
    assert j["status"] == "approved" and j["current_approver_id"] is None
    assert j["rejection_reason"] is None and j["amount_usd"] == "5000.00"
    assert j["approvals"] == ["u-mgr-eng", "u-vp-ops"]
    ev = hist(srv, "u-emp-01", e["id"])
    assert [(x["seq"], x["event"], x["actor_id"], x["from_status"], x["to_status"], x["assigned_to"],
             x["reason"]) for x in ev] == [
        (1, "submitted", "u-emp-01", None, "pending", "u-mgr-eng", None),
        (2, "first_approval", "u-mgr-eng", "pending", "pending", "u-vp-ops", None),
        (3, "approved", "u-vp-ops", "pending", "approved", None, None)]
    assert TS_RE.match(ev[2]["at"]) and ev[2]["at"] >= ev[0]["at"]
    assert get(srv, "u-emp-01", e["id"]) == j


def test_SPEC_003_AC3_escalation_two_levels(srv):
    """SPEC-003-AC3: escalate mgr-fin -> vp-ops, then approve; history."""
    e = sub(srv, "u-emp-05", "4629.63", "EUR")  # exact 5000.0004 > mgr-eng? manager is mgr-fin (2500)
    r = act(srv, "u-mgr-fin", e["id"])
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "pending" and j["current_approver_id"] == "u-vp-ops"
    assert j["rejection_reason"] is None
    assert e["id"] in [i["id"] for i in srv.req("GET", "/approvals", "u-vp-ops").json()["items"]]
    assert e["id"] not in [i["id"] for i in srv.req("GET", "/approvals", "u-mgr-fin").json()["items"]]
    # the previous approver can no longer act
    err_of(act(srv, "u-mgr-fin", e["id"]), 403, "forbidden", None)
    j = act(srv, "u-vp-ops", e["id"]).json()  # first approval (SPEC-004)
    assert j["status"] == "pending" and j["current_approver_id"] == "u-ceo"
    j = act(srv, "u-ceo", e["id"]).json()
    assert j["status"] == "approved" and j["current_approver_id"] is None
    ev = hist(srv, "u-emp-05", e["id"])
    assert [(x["seq"], x["event"], x["actor_id"], x["from_status"], x["to_status"], x["assigned_to"])
            for x in ev] == [
        (1, "submitted", "u-emp-05", None, "pending", "u-mgr-fin"),
        (2, "escalated", "u-mgr-fin", "pending", "pending", "u-vp-ops"),
        (3, "first_approval", "u-vp-ops", "pending", "pending", "u-ceo"),
        (4, "approved", "u-ceo", "pending", "approved", None)]
    assert all(x["reason"] is None for x in ev)
    ats = [x["at"] for x in ev]
    assert ats == sorted(ats)


def test_SPEC_003_AC3_zero_limit_approver(srv):
    """SPEC-003-AC3: a "0"-limit approver escalates; any positive amount."""
    z = sub(srv, "u-emp-06", "0.01")  # manager u-mgr-zero, limit 0
    r = act(srv, "u-mgr-zero", z["id"])
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "pending" and j["current_approver_id"] == "u-mgr-eng"
    ev = hist(srv, "u-emp-06", z["id"])
    assert [x["event"] for x in ev] == ["submitted", "escalated"]
    assert ev[1]["actor_id"] == "u-mgr-zero" and ev[1]["assigned_to"] == "u-mgr-eng"
    j = act(srv, "u-mgr-eng", z["id"]).json()
    assert j["status"] == "approved"


def test_SPEC_003_AC3_displayed_equals_limit_but_exact_exceeds(srv):
    """SPEC-003-AC3: exact USD (not amount_usd) is compared against the limit."""
    # 4629.63 EUR -> exact 5000.0004, displayed 5000.00; limit of mgr-eng is 5000.00
    e = sub(srv, "u-emp-01", "4629.63", "EUR")
    assert e["amount_usd"] == "5000.00"
    j = act(srv, "u-mgr-eng", e["id"]).json()
    assert j["status"] == "pending" and j["current_approver_id"] == "u-vp-ops"
    # 4629.62 EUR -> exact 4999.9896, displayed 4999.99, within limit
    f = sub(srv, "u-emp-01", "4629.62", "EUR")
    assert f["amount_usd"] == "4999.99"
    j = act(srv, "u-mgr-eng", f["id"]).json()  # within limit: first of two approvals
    assert j["status"] == "pending" and j["approvals"] == ["u-mgr-eng"]
    assert act(srv, "u-vp-ops", f["id"]).json()["status"] == "approved"


def test_SPEC_003_AC3_no_manager_not_within_limit_refused(srv):
    """SPEC-003-AC3: top approver not within limit -> 403, nothing changes."""
    big = sub(srv, "u-emp-01", "999999999.00")
    for u in ("u-mgr-eng", "u-vp-ops"):
        assert act(srv, u, big["id"]).status_code == 200
    assert get(srv, "u-ceo", big["id"])["current_approver_id"] == "u-ceo"
    before_h, before_e = hist(srv, "u-ceo", big["id"]), get(srv, "u-ceo", big["id"])
    err_of(act(srv, "u-ceo", big["id"]), 403, "forbidden", None)
    assert hist(srv, "u-ceo", big["id"]) == before_h
    assert get(srv, "u-ceo", big["id"]) == before_e
    # but the top approver may reject it
    r = act(srv, "u-ceo", big["id"], "reject", json={"reason": "too big"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_SPEC_003_AC3_reject(srv):
    """SPEC-003-AC3: rejection outcome, reason exactly as sent, invalid reasons."""
    e = sub(srv, "u-emp-01")
    reason = "  not ok é  "
    r = act(srv, "u-mgr-eng", e["id"], "reject", json={"reason": reason, "other": 1})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "rejected" and j["current_approver_id"] is None
    assert j["rejection_reason"] == reason
    ev = hist(srv, "u-emp-01", e["id"])
    assert (ev[1]["event"], ev[1]["actor_id"], ev[1]["from_status"], ev[1]["to_status"],
            ev[1]["assigned_to"], ev[1]["reason"]) == (
        "rejected", "u-mgr-eng", "pending", "rejected", None, reason)
    assert ev[0]["reason"] is None
    # reject regardless of limit: zero-limit approver can reject
    z = sub(srv, "u-emp-06", "5.00")
    assert act(srv, "u-mgr-zero", z["id"], "reject", json={"reason": "no"}).json()["status"] == "rejected"
    # invalid reasons leave the expense pending
    p = sub(srv, "u-emp-01")
    for body in ({}, {"reason": ""}, {"reason": "  \t"}, {"reason": "x" * 501},
                 {"reason": 5}, {"reason": None}):
        err_of(act(srv, "u-mgr-eng", p["id"], "reject", json=body), 422, "validation_error", "reason")
    for raw in ("", "nope", "[]", '"x"'):
        err_of(act(srv, "u-mgr-eng", p["id"], "reject", content=raw), 422, "validation_error", None)
    assert get(srv, "u-emp-01", p["id"])["status"] == "pending"
    assert len(hist(srv, "u-emp-01", p["id"])) == 1
    assert act(srv, "u-mgr-eng", p["id"], "reject", json={"reason": "x" * 500}).status_code == 200


def test_SPEC_003_AC3_single_approval_finalises_below_threshold(srv):
    """SPEC-003-AC3 (updated by SPEC-004): one within-limit approval finalises
    an expense below the 1000.00 USD threshold; at/above it two are required."""
    small = sub(srv, "u-emp-01", "50.00")["id"]
    just = sub(srv, "u-emp-01", "999.99")["id"]
    for eid in (small, just):
        j = act(srv, "u-mgr-eng", eid).json()
        assert j["status"] == "approved" and j["current_approver_id"] is None
        assert j["approvals"] == ["u-mgr-eng"] and j["approvals_required"] == 1
        assert [x["event"] for x in hist(srv, "u-emp-01", eid)] == ["submitted", "approved"]
    # at/above threshold: two approvals; above 5000 USD mgr-eng escalates first
    for amount in ("1000.00", "2000.00", "1000.01", "4999.00"):
        eid = sub(srv, "u-emp-01", amount)["id"]
        j = act(srv, "u-mgr-eng", eid).json()
        assert j["status"] == "pending" and j["current_approver_id"] == "u-vp-ops", amount
        assert act(srv, "u-vp-ops", eid).json()["status"] == "approved"
        assert [x["event"] for x in hist(srv, "u-emp-01", eid)] == [
            "submitted", "first_approval", "approved"]
    huge = sub(srv, "u-emp-01", "6000.00")["id"]
    assert act(srv, "u-mgr-eng", huge).json()["current_approver_id"] == "u-vp-ops"
    assert act(srv, "u-vp-ops", huge).json()["current_approver_id"] == "u-ceo"
    assert act(srv, "u-ceo", huge).json()["status"] == "approved"
    assert [x["event"] for x in hist(srv, "u-emp-01", huge)] == [
        "submitted", "escalated", "first_approval", "approved"]


# ---------------------------------------------------------------- AC4
def _snapshot(srv, who, eid):
    return get(srv, who, eid), hist(srv, who, eid)


def _unchanged(srv, who, eid, snap):
    assert _snapshot(srv, who, eid) == snap


def _both(srv, user, eid):
    return [act(srv, user, eid), act(srv, user, eid, "reject", json={"reason": "r"})]


def test_SPEC_003_AC4_step1_unauthenticated(srv):
    """SPEC-003-AC4 step 1: identity first, even for unknown expenses."""
    e = sub(srv, "u-emp-01")
    snap = _snapshot(srv, "u-emp-01", e["id"])
    for user in (None, "", "nobody"):
        for target in (e["id"], 999999):
            for what, kw in (("approve", {}), ("reject", {"json": {"reason": "r"}}),
                             ("reject", {"content": "junk"})):
                err_of(srv.req("POST", f"/expenses/{target}/{what}", user, **kw),
                       401, "unauthenticated", None)
    _unchanged(srv, "u-emp-01", e["id"], snap)


def test_SPEC_003_AC4_step2_not_found(srv):
    """SPEC-003-AC4 step 2: missing / invisible expense beats every later check."""
    e = sub(srv, "u-emp-01")
    snap = _snapshot(srv, "u-emp-01", e["id"])
    for r in _both(srv, "u-emp-08", e["id"]) + _both(srv, "u-mgr-fin", e["id"]):
        err_of(r, 404, "not_found", None)
    for bad in ("999999", "abc", "07"):
        err_of(srv.req("POST", f"/expenses/{bad}/approve", "u-mgr-eng"), 404, "not_found", None)
        err_of(srv.req("POST", f"/expenses/{bad}/reject", "u-mgr-eng", content="junk"),
               404, "not_found", None)
    _unchanged(srv, "u-emp-01", e["id"], snap)


def test_SPEC_003_AC4_step3_self_action(srv):
    """SPEC-003-AC4 step 3: submitter may not act on own expense, whatever status."""
    e = sub(srv, "u-emp-01")
    snap = _snapshot(srv, "u-emp-01", e["id"])
    for r in _both(srv, "u-emp-01", e["id"]):
        err_of(r, 403, "forbidden", None)
    # reject with a bad body still reports 403, not 422
    err_of(act(srv, "u-emp-01", e["id"], "reject", content="junk"), 403, "forbidden", None)
    _unchanged(srv, "u-emp-01", e["id"], snap)
    # a top user with no manager cannot act on their own pending expense
    t = sub(srv, "u-ceo")
    snap_t = _snapshot(srv, "u-ceo", t["id"])
    for r in _both(srv, "u-ceo", t["id"]):
        err_of(r, 403, "forbidden", None)
    _unchanged(srv, "u-ceo", t["id"], snap_t)
    # self-action on a final expense is 403 (step 3), not 409 (step 4)
    assert act(srv, "u-mgr-eng", e["id"]).status_code == 200
    snap = _snapshot(srv, "u-emp-01", e["id"])
    for r in _both(srv, "u-emp-01", e["id"]):
        err_of(r, 403, "forbidden", None)
    _unchanged(srv, "u-emp-01", e["id"], snap)


def test_SPEC_003_AC4_step4_final_states(srv):
    """SPEC-003-AC4 step 4: approve/reject on approved and rejected -> 409."""
    ap = sub(srv, "u-emp-01")
    assert act(srv, "u-mgr-eng", ap["id"]).status_code == 200
    rj = sub(srv, "u-emp-01")
    assert act(srv, "u-mgr-eng", rj["id"], "reject", json={"reason": "no"}).status_code == 200
    for e in (ap, rj):
        snap = _snapshot(srv, "u-emp-01", e["id"])
        for who in ("u-mgr-eng", "u-vp-ops", "u-ceo"):
            for r in _both(srv, who, e["id"]):
                err_of(r, 409, "invalid_state", None)
        # 409 precedes 422 on reject
        err_of(act(srv, "u-mgr-eng", e["id"], "reject", content="junk"), 409, "invalid_state", None)
        # 409 precedes the not-current-approver check (outsider-of-approval chain member)
        _unchanged(srv, "u-emp-01", e["id"], snap)


def test_SPEC_003_AC4_step5_not_current_approver(srv):
    """SPEC-003-AC4 step 5: chain member that is not the current approver -> 403."""
    e = sub(srv, "u-emp-01")  # current approver u-mgr-eng
    snap = _snapshot(srv, "u-emp-01", e["id"])
    for who in ("u-vp-ops", "u-ceo"):
        for r in _both(srv, who, e["id"]):
            err_of(r, 403, "forbidden", None)
    # 403 precedes 422 on reject
    err_of(act(srv, "u-vp-ops", e["id"], "reject", content="junk"), 403, "forbidden", None)
    _unchanged(srv, "u-emp-01", e["id"], snap)
    # pending with no approver: nobody (not even chain members) may act
    t = sub(srv, "u-ceo")
    snap_t = _snapshot(srv, "u-ceo", t["id"])
    for who in ("u-vp-ops", "u-mgr-eng"):
        # not in the CEO's chain -> 404 (step 2)
        for r in _both(srv, who, t["id"]):
            err_of(r, 404, "not_found", None)
    _unchanged(srv, "u-ceo", t["id"], snap_t)
    # after escalation the earlier approver is no longer current
    z = sub(srv, "u-emp-06", "1.00")
    assert act(srv, "u-mgr-zero", z["id"]).status_code == 200
    snap_z = _snapshot(srv, "u-emp-06", z["id"])
    for r in _both(srv, "u-mgr-zero", z["id"]):
        err_of(r, 403, "forbidden", None)
    _unchanged(srv, "u-emp-06", z["id"], snap_z)


def test_SPEC_003_AC4_step6_reject_validation(srv):
    """SPEC-003-AC4 step 6: reject body errors, only reached by the current approver."""
    e = sub(srv, "u-emp-01")
    snap = _snapshot(srv, "u-emp-01", e["id"])
    err_of(act(srv, "u-mgr-eng", e["id"], "reject", json={}), 422, "validation_error", "reason")
    err_of(act(srv, "u-mgr-eng", e["id"], "reject", json={"reason": " "}), 422,
           "validation_error", "reason")
    err_of(act(srv, "u-mgr-eng", e["id"], "reject", content=""), 422, "validation_error", None)
    err_of(act(srv, "u-mgr-eng", e["id"], "reject", content="[1]"), 422, "validation_error", None)
    _unchanged(srv, "u-emp-01", e["id"], snap)
    # approve ignores the body entirely
    assert act(srv, "u-mgr-eng", e["id"], content="garbage").json()["status"] == "approved"


def test_SPEC_003_AC4_step7_approve_no_manager_not_within_limit(srv):
    """SPEC-003-AC4 step 7: approve by a manager-less approver over limit -> 403."""
    big = sub(srv, "u-emp-01", "999999999.00")
    for u in ("u-mgr-eng", "u-vp-ops"):
        assert act(srv, u, big["id"]).status_code == 200
    snap = _snapshot(srv, "u-ceo", big["id"])
    err_of(act(srv, "u-ceo", big["id"]), 403, "forbidden", None)
    # step 6 precedes step 7 on reject-only, and approve is not affected by bodies
    err_of(act(srv, "u-ceo", big["id"], content="junk"), 403, "forbidden", None)
    _unchanged(srv, "u-ceo", big["id"], snap)
    assert act(srv, "u-ceo", big["id"], "reject", json={"reason": "x"}).json()["status"] == "rejected"
