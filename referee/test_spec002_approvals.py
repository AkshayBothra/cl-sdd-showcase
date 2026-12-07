"""SPEC-002 — Approve and reject expenses within approval limits
(contracts/api.md + contracts/SPEC-002-delta.md).

Black-box HTTP tests. Every test creates the data it needs.

Seed chain used (seed/org.json):
    u-ceo (100000.00, no manager)
      u-vp-ops (20000.00)
        u-mgr-eng (5000.00)
          u-mgr-zero ("0")
            u-emp-06, u-emp-07
          u-emp-01, u-emp-02, u-emp-03, u-emp-08
        u-mgr-fin (2500.00)
          u-emp-04, u-emp-05

Tests where a single within-limit approval finalises an expense whose exact USD amount is at or
above the seed's two_level_threshold_usd (1000.00) are marked superseded_by("SPEC-004"), because
SPEC-004 turns that approval into a first approval.
"""

import re
from datetime import datetime, timedelta

import pytest


CEO = "u-ceo"
VP = "u-vp-ops"
MGR_ENG = "u-mgr-eng"
MGR_FIN = "u-mgr-fin"
MGR_ZERO = "u-mgr-zero"
EMP1 = "u-emp-01"   # -> MGR_ENG
EMP2 = "u-emp-02"   # -> MGR_ENG
EMP4 = "u-emp-04"   # -> MGR_FIN
EMP5 = "u-emp-05"   # -> MGR_FIN
EMP6 = "u-emp-06"   # -> MGR_ZERO
EMP7 = "u-emp-07"   # -> MGR_ZERO

spec = pytest.mark.spec("SPEC-002")


def assert_unchanged(api, eid, viewer, before):
    assert api.snapshot(eid, viewer) == before


def assert_event(ev, *, seq, event, actor, from_status, to_status, assigned_to, reason=None):
    assert ev["seq"] == seq
    assert ev["event"] == event
    assert ev["actor_id"] == actor
    assert ev["from_status"] == from_status
    assert ev["to_status"] == to_status
    assert ev["assigned_to"] == assigned_to
    assert ev["reason"] == reason
    if ev["event"] != "submitted":
        assert_event_time(ev)


# api §6.4: `YYYY-MM-DDTHH:MM:SS`, optional fraction of up to six digits, ending in `Z`.
AT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z")


def parse_at(value):
    """Parse an api §6.4 timestamp into a naive UTC datetime (for ordering)."""
    base, _, frac = value[:-1].partition(".")
    return (datetime.strptime(base, "%Y-%m-%dT%H:%M:%S")
            + timedelta(microseconds=int(frac.ljust(6, "0"))))


def assert_event_time(ev):
    """api §6.4: the event's `at` is a timestamp string in the contract's format."""
    at = ev["at"]
    assert isinstance(at, str) and AT_RE.fullmatch(at), ev
    parse_at(at)  # a real calendar date and time


def assert_history_times(events):
    """api §6.4 and §9: every event after the `submitted` one has a well-formed `at`, never earlier
    than the `at` of the previous event."""
    for prev, ev in zip(events, events[1:]):
        assert_event_time(ev)
        assert parse_at(prev["at"]) <= parse_at(ev["at"]), (prev, ev)


def ok(resp):
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# AC1 — routing at submission and GET /approvals
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC1")
@pytest.mark.parametrize(
    "submitter,manager",
    [(EMP1, MGR_ENG), (EMP4, MGR_FIN), (EMP6, MGR_ZERO), (MGR_ZERO, MGR_ENG),
     (MGR_ENG, VP), (MGR_FIN, VP), (VP, CEO)],
)
def test_submission_routes_to_submitters_manager(api, submitter, manager):
    """AC1: "Given a submitter whose seed `manager_id` is M, When they submit an expense, Then the
    `201` Expense has `current_approver_id` M and `rejection_reason` `null` ..." """
    r = api.submit(submitter, amount="42.00")
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["status"] == "pending"
    assert e["current_approver_id"] == manager
    assert e["rejection_reason"] is None
    assert api.get(e["id"], submitter).json() == e


@spec
@pytest.mark.ac("AC1")
@pytest.mark.parametrize("submitter,manager", [(EMP1, MGR_ENG), (EMP6, MGR_ZERO), (VP, CEO)])
def test_submitted_event_assigned_to_manager(api, submitter, manager):
    """AC1: "... its `submitted` event has `assigned_to` M and `reason` `null` ..." """
    e = api.submit_ok(submitter)
    events = api.events(e["id"], submitter)
    assert len(events) == 1
    assert_event(events[0], seq=1, event="submitted", actor=submitter, from_status=None,
                 to_status="pending", assigned_to=manager)


@spec
@pytest.mark.ac("AC1")
def test_submitter_without_manager_has_null_approver(api):
    """AC1: "... Given a submitter with no manager, Then `current_approver_id` is `null` and
    `assigned_to` is `null`." """
    e = api.submit_ok(CEO, amount="12.00")
    assert e["status"] == "pending"
    assert e["current_approver_id"] is None
    assert e["rejection_reason"] is None
    events = api.events(e["id"], CEO)
    assert len(events) == 1
    assert_event(events[0], seq=1, event="submitted", actor=CEO, from_status=None,
                 to_status="pending", assigned_to=None)


@spec
@pytest.mark.ac("AC1")
def test_approvals_lists_pending_expenses_routed_to_caller(api):
    """AC1: "... and M's `GET /approvals` returns `200` `{"items": [...]}` with exactly the pending
    expenses whose current approver is M, ascending by `id` ..." """
    a = api.submit_ok(EMP4, amount="10.00")
    b = api.submit_ok(EMP5, amount="20.00")
    c = api.submit_ok(EMP4, amount="30.00")
    other = api.submit_ok(EMP1, amount="40.00")  # routed to MGR_ENG, not MGR_FIN

    r = api.approvals(MGR_FIN)
    assert r.status_code == 200
    items = r.json()["items"]
    ids = [e["id"] for e in items]
    assert ids == sorted(ids)
    assert all(e["status"] == "pending" and e["current_approver_id"] == MGR_FIN for e in items)
    for e in (a, b, c):
        assert e["id"] in ids
    assert other["id"] not in ids
    listed = {e["id"]: e for e in items}
    assert listed[a["id"]] == api.get(a["id"], EMP4).json()


@spec
@pytest.mark.ac("AC1")
def test_approvals_excludes_finalised_and_passed_on_expenses(api):
    """AC1: "... M's `GET /approvals` returns ... exactly the pending expenses whose current
    approver is M ..." (approved, rejected and escalated expenses leave M's list; an escalated one
    joins the new approver's list)."""
    approved = api.submit_ok(EMP4, amount="10.00")
    rejected = api.submit_ok(EMP4, amount="11.00")
    escalated = api.submit_ok(EMP4, amount="2500.01")
    still = api.submit_ok(EMP4, amount="12.00")
    ok(api.approve(approved["id"], MGR_FIN))
    ok(api.reject(rejected["id"], MGR_FIN, "no"))
    ok(api.approve(escalated["id"], MGR_FIN))

    fin_ids = [e["id"] for e in ok(api.approvals(MGR_FIN))["items"]]
    assert still["id"] in fin_ids
    for e in (approved, rejected, escalated):
        assert e["id"] not in fin_ids
    vp_items = ok(api.approvals(VP))["items"]
    vp_ids = [e["id"] for e in vp_items]
    assert escalated["id"] in vp_ids
    assert vp_ids == sorted(vp_ids)
    assert all(e["status"] == "pending" and e["current_approver_id"] == VP for e in vp_items)


@spec
@pytest.mark.ac("AC1")
def test_approvals_empty_for_user_who_approves_nothing(api):
    """AC1: "... M's `GET /approvals` returns `200` `{"items": [...]}` with exactly the pending
    expenses whose current approver is M ..." (u-emp-01 is nobody's manager, so it can never be a
    current approver)."""
    api.submit_ok(EMP1)
    r = api.approvals(EMP1)
    assert r.status_code == 200
    assert r.json() == {"items": []}


# ---------------------------------------------------------------------------
# AC2 — approve within limit
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC2")
def test_approve_within_limit_finalises(api):
    """AC2: "Given a pending expense whose current approver is within limit ..., When that approver
    calls `POST /expenses/{id}/approve`, Then the response is `200` with `status` `"approved"` and
    `current_approver_id` `null` ..." (100.00 USD, approver limit 5000.00)."""
    e = api.submit_ok(EMP1, amount="100.00")
    body = ok(api.approve(e["id"], MGR_ENG))
    assert body["id"] == e["id"]
    assert body["status"] == "approved"
    assert body["current_approver_id"] is None
    assert body["rejection_reason"] is None
    assert body["amount"] == "100.00"
    assert api.get(e["id"], EMP1).json() == body


@spec
@pytest.mark.ac("AC2")
def test_approve_within_limit_appends_approved_event(api):
    """AC2: "... and an `approved` event is appended (`actor_id` the approver, `from_status`
    `"pending"`, `to_status` `"approved"`, `assigned_to` `null`)." """
    e = api.submit_ok(EMP1, amount="99.99")
    ok(api.approve(e["id"], MGR_ENG))
    events = api.events(e["id"], EMP1)
    assert len(events) == 2
    assert_event(events[0], seq=1, event="submitted", actor=EMP1, from_status=None,
                 to_status="pending", assigned_to=MGR_ENG)
    assert_event(events[1], seq=2, event="approved", actor=MGR_ENG, from_status="pending",
                 to_status="approved", assigned_to=None)


@spec
@pytest.mark.ac("AC2")
def test_approve_ignores_request_body(api):
    """AC2: "... When that approver calls `POST /expenses/{id}/approve`, Then the response is `200`
    with `status` `"approved"` ..." (§D6: the request body is ignored)."""
    e = api.submit_ok(EMP4, amount="15.00")
    r = api.post_raw(f"/expenses/{e['id']}/approve", MGR_FIN, content=b"this is not json")
    assert ok(r)["status"] == "approved"


@spec
@pytest.mark.ac("AC2")
@pytest.mark.superseded_by("SPEC-004")
@pytest.mark.parametrize(
    "submitter,approver,amount,currency",
    [(EMP1, MGR_ENG, "5000.00", "USD"), (EMP4, MGR_FIN, "2500.00", "USD")],
)
def test_approve_at_exactly_the_limit_finalises(api, submitter, approver, amount, currency):
    """AC2: "Given a pending expense whose current approver is within limit (including exact USD
    amount equal to the limit), When that approver calls `POST /expenses/{id}/approve`, Then the
    response is `200` with `status` `"approved"` and `current_approver_id` `null` ..." """
    e = api.submit_ok(submitter, amount=amount, currency=currency)
    body = ok(api.approve(e["id"], approver))
    assert body["status"] == "approved"
    assert body["current_approver_id"] is None
    events = api.events(e["id"], submitter)
    assert_event(events[-1], seq=2, event="approved", actor=approver, from_status="pending",
                 to_status="approved", assigned_to=None)


@spec
@pytest.mark.ac("AC2")
@pytest.mark.superseded_by("SPEC-004")
def test_approve_converted_amount_just_below_limit_finalises(api):
    """AC2: "Given a pending expense whose current approver is within limit ..., When that approver
    calls `POST /expenses/{id}/approve`, Then the response is `200` with `status` `"approved"` ..."
    (`"4629.62"` EUR, exact 4999.9896, against limit 5000.00)."""
    e = api.submit_ok(EMP1, amount="4629.62", currency="EUR")
    body = ok(api.approve(e["id"], MGR_ENG))
    assert body["status"] == "approved"
    assert body["current_approver_id"] is None


@spec
@pytest.mark.ac("AC2")
@pytest.mark.ac("AC3")
@pytest.mark.superseded_by("SPEC-004")
def test_escalated_expense_approved_by_next_manager(api):
    """AC2: "Given a pending expense whose current approver is within limit ..., When that approver
    calls `POST /expenses/{id}/approve`, Then the response is `200` with `status` `"approved"` ...
    and an `approved` event is appended ..." (after one escalation, 5000.01 USD: u-mgr-eng escalates,
    u-vp-ops approves)."""
    e = api.submit_ok(EMP1, amount="5000.01")
    ok(api.approve(e["id"], MGR_ENG))
    body = ok(api.approve(e["id"], VP))
    assert body["status"] == "approved"
    assert body["current_approver_id"] is None
    events = api.events(e["id"], EMP1)
    assert [ev["event"] for ev in events] == ["submitted", "escalated", "approved"]
    assert_event(events[2], seq=3, event="approved", actor=VP, from_status="pending",
                 to_status="approved", assigned_to=None)


@spec
@pytest.mark.ac("AC2")
@pytest.mark.ac("AC3")
def test_escalated_small_expense_approved_by_next_manager(api):
    """AC2: "Given a pending expense whose current approver is within limit ..., When that approver
    calls `POST /expenses/{id}/approve`, Then the response is `200` with `status` `"approved"` and
    `current_approver_id` `null`, and an `approved` event is appended ..." (50.00 USD: the "0"-limit
    manager escalates, u-mgr-eng approves)."""
    e = api.submit_ok(EMP6, amount="50.00")
    ok(api.approve(e["id"], MGR_ZERO))
    body = ok(api.approve(e["id"], MGR_ENG))
    assert body["status"] == "approved"
    assert body["current_approver_id"] is None
    events = api.events(e["id"], EMP6)
    assert len(events) == 3
    assert_event(events[1], seq=2, event="escalated", actor=MGR_ZERO, from_status="pending",
                 to_status="pending", assigned_to=MGR_ENG)
    assert_event(events[2], seq=3, event="approved", actor=MGR_ENG, from_status="pending",
                 to_status="approved", assigned_to=None)


# ---------------------------------------------------------------------------
# AC3 — escalation and the no-manager refusal
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC3")
@pytest.mark.parametrize(
    "submitter,approver,next_approver,amount,currency",
    [
        (EMP1, MGR_ENG, VP, "5000.01", "USD"),      # one cent above 5000.00
        (EMP4, MGR_FIN, VP, "2500.01", "USD"),      # one cent above 2500.00
        (MGR_ENG, VP, CEO, "20000.01", "USD"),      # one cent above 20000.00
        (EMP1, MGR_ENG, VP, "3937.01", "GBP"),      # exact 5000.0027
    ],
)
def test_approve_above_limit_escalates_to_manager(api, submitter, approver, next_approver,
                                                  amount, currency):
    """AC3: "Given a pending expense whose current approver is not within limit ..., When that
    approver calls approve, Then if they have a manager the response is `200` with `status`
    `"pending"` and `current_approver_id` their manager ..." """
    e = api.submit_ok(submitter, amount=amount, currency=currency)
    body = ok(api.approve(e["id"], approver))
    assert body["status"] == "pending"
    assert body["current_approver_id"] == next_approver
    assert body["rejection_reason"] is None
    assert api.get(e["id"], submitter).json() == body


@spec
@pytest.mark.ac("AC3")
def test_escalation_appends_escalated_event(api):
    """AC3: "... and an `escalated` event is appended (`actor_id` the approver, `assigned_to` their
    manager) ..." """
    e = api.submit_ok(EMP1, amount="5000.01")
    ok(api.approve(e["id"], MGR_ENG))
    events = api.events(e["id"], EMP1)
    assert len(events) == 2
    assert_event(events[1], seq=2, event="escalated", actor=MGR_ENG, from_status="pending",
                 to_status="pending", assigned_to=VP)


@spec
@pytest.mark.ac("AC3")
def test_displayed_amount_equal_to_limit_but_exact_above_escalates(api):
    """AC3: "Given a pending expense whose current approver is not within limit (including ... an
    amount whose displayed `amount_usd` equals the limit while the exact amount exceeds it), When
    that approver calls approve, Then if they have a manager the response is `200` with `status`
    `"pending"` and `current_approver_id` their manager ..." (`"4629.63"` EUR, exact 5000.0004,
    shown "5000.00", limit 5000.00)."""
    e = api.submit_ok(EMP1, amount="4629.63", currency="EUR")
    assert e["amount_usd"] == "5000.00"
    body = ok(api.approve(e["id"], MGR_ENG))
    assert body["status"] == "pending"
    assert body["current_approver_id"] == VP
    assert api.events(e["id"], EMP1)[-1]["event"] == "escalated"


@spec
@pytest.mark.ac("AC3")
@pytest.mark.parametrize("amount", ["0.01", "999.99"])
def test_zero_limit_approver_escalates(api, amount):
    """AC3: "Given a pending expense whose current approver is not within limit (including a limit
    of `"0"` ...), When that approver calls approve, Then if they have a manager the response is
    `200` with `status` `"pending"` and `current_approver_id` their manager and an `escalated` event
    is appended ..." """
    e = api.submit_ok(EMP6, amount=amount)
    body = ok(api.approve(e["id"], MGR_ZERO))
    assert body["status"] == "pending"
    assert body["current_approver_id"] == MGR_ENG
    assert_event(api.events(e["id"], EMP6)[-1], seq=2, event="escalated", actor=MGR_ZERO,
                 from_status="pending", to_status="pending", assigned_to=MGR_ENG)


@spec
@pytest.mark.ac("AC3")
def test_expense_climbs_several_levels_one_event_each(api):
    """AC3: "... When that approver calls approve, Then if they have a manager the response is `200`
    with `status` `"pending"` and `current_approver_id` their manager and an `escalated` event is
    appended ..." (repeated over two levels: "0" limit, then 5000.00, for 6000.00 USD)."""
    e = api.submit_ok(EMP6, amount="6000.00")
    b1 = ok(api.approve(e["id"], MGR_ZERO))
    assert b1["current_approver_id"] == MGR_ENG
    b2 = ok(api.approve(e["id"], MGR_ENG))
    assert b2["status"] == "pending"
    assert b2["current_approver_id"] == VP
    events = api.events(e["id"], EMP6)
    assert len(events) == 3
    assert_event(events[1], seq=2, event="escalated", actor=MGR_ZERO, from_status="pending",
                 to_status="pending", assigned_to=MGR_ENG)
    assert_event(events[2], seq=3, event="escalated", actor=MGR_ENG, from_status="pending",
                 to_status="pending", assigned_to=VP)


@spec
@pytest.mark.ac("AC3")
def test_no_manager_approver_above_limit_is_403(api):
    """AC3: "... if they have no manager the response is `403` `forbidden` with no change." (u-vp-ops
    submits 100000.01 USD; u-ceo, limit 100000.00, has no manager)."""
    e = api.submit_ok(VP, amount="100000.01")
    before = api.snapshot(e["id"], VP)
    api.err(api.approve(e["id"], CEO), 403, "forbidden", None)
    assert_unchanged(api, e["id"], VP, before)
    assert before[0]["current_approver_id"] == CEO


@spec
@pytest.mark.ac("AC3")
def test_expense_climbing_to_top_above_every_limit_is_403(api):
    """AC3: "... if they have no manager the response is `403` `forbidden` with no change." (an
    expense escalated up to u-ceo, who is not within limit for 100000.01 USD)."""
    e = api.submit_ok(EMP1, amount="100000.01")
    ok(api.approve(e["id"], MGR_ENG))
    ok(api.approve(e["id"], VP))
    before = api.snapshot(e["id"], EMP1)
    assert before[0]["current_approver_id"] == CEO
    api.err(api.approve(e["id"], CEO), 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP1, before)


# ---------------------------------------------------------------------------
# AC4 — reject
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC4")
def test_reject_by_current_approver(api):
    """AC4: "Given a pending expense, When its current approver calls `POST /expenses/{id}/reject`
    with a valid `reason`, Then the response is `200` with `status` `"rejected"`,
    `current_approver_id` `null` and `rejection_reason` equal to the reason sent ..." """
    e = api.submit_ok(EMP1, amount="80.00")
    body = ok(api.reject(e["id"], MGR_ENG, "Missing receipt"))
    assert body["status"] == "rejected"
    assert body["current_approver_id"] is None
    assert body["rejection_reason"] == "Missing receipt"
    assert api.get(e["id"], EMP1).json() == body


@spec
@pytest.mark.ac("AC4")
def test_reject_appends_rejected_event_with_reason(api):
    """AC4: "... and a `rejected` event with that `reason` is appended ..." """
    e = api.submit_ok(EMP1, amount="81.00")
    ok(api.reject(e["id"], MGR_ENG, "Duplicate claim"))
    events = api.events(e["id"], EMP1)
    assert len(events) == 2
    assert_event(events[1], seq=2, event="rejected", actor=MGR_ENG, from_status="pending",
                 to_status="rejected", assigned_to=None, reason="Duplicate claim")


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize(
    "reason",
    ["  padded reason \n", "x", "é" * 500, "😀" * 500, "line1\nline2"],
    ids=["padded", "one-char", "500-accented", "500-emoji", "multiline"],
)
def test_reject_reason_stored_exactly(api, reason):
    """AC4: "... Then the response is `200` with `status` `"rejected"`, `current_approver_id` `null`
    and `rejection_reason` equal to the reason sent, and a `rejected` event with that `reason` is
    appended ..." (§D6: 1 to 500 code points, stored exactly as sent)."""
    e = api.submit_ok(EMP1, amount="82.00")
    body = ok(api.reject(e["id"], MGR_ENG, reason))
    assert body["rejection_reason"] == reason
    assert api.events(e["id"], EMP1)[-1]["reason"] == reason


@spec
@pytest.mark.ac("AC4")
def test_reject_ignores_other_fields(api):
    """AC4: "When its current approver calls `POST /expenses/{id}/reject` with a valid `reason`,
    Then the response is `200` with `status` `"rejected"` ..." (§D6: other fields are ignored)."""
    e = api.submit_ok(EMP1, amount="83.00")
    r = api.post_raw(f"/expenses/{e['id']}/reject", MGR_ENG,
                     json={"reason": "no", "status": "approved", "extra": 1})
    body = ok(r)
    assert body["status"] == "rejected"
    assert body["rejection_reason"] == "no"


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize(
    "submitter,approver,amount",
    [(EMP6, MGR_ZERO, "500.00"), (VP, CEO, "250000.00"), (EMP4, MGR_FIN, "9000.00")],
)
def test_reject_allowed_regardless_of_limit(api, submitter, approver, amount):
    """AC4: "Given a pending expense, When its current approver calls `POST /expenses/{id}/reject`
    with a valid `reason`, Then the response is `200` with `status` `"rejected"` ..." (§D6: reject
    is allowed regardless of limits)."""
    e = api.submit_ok(submitter, amount=amount)
    body = ok(api.reject(e["id"], approver, "over budget"))
    assert body["status"] == "rejected"
    assert body["current_approver_id"] is None


@spec
@pytest.mark.ac("AC4")
def test_reject_after_escalation_by_new_approver(api):
    """AC4: "Given a pending expense, When its current approver calls `POST /expenses/{id}/reject`
    with a valid `reason`, Then the response is `200` with `status` `"rejected"` ..." (current
    approver reached by escalation)."""
    e = api.submit_ok(EMP1, amount="7000.00")
    ok(api.approve(e["id"], MGR_ENG))
    body = ok(api.reject(e["id"], VP, "too expensive"))
    assert body["status"] == "rejected"
    assert body["rejection_reason"] == "too expensive"
    events = api.events(e["id"], EMP1)
    assert [ev["event"] for ev in events] == ["submitted", "escalated", "rejected"]
    assert_event(events[2], seq=3, event="rejected", actor=VP, from_status="pending",
                 to_status="rejected", assigned_to=None, reason="too expensive")


_MISSING = object()


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize(
    "body",
    [{}, {"reason": ""}, {"reason": "   "}, {"reason": "\t\n"}, {"reason": None},
     {"reason": "x" * 501}, {"reason": "é" * 501}, {"reason": 5}, {"reason": ["no"]},
     {"reason": True}, {"why": "wrong key"}],
    ids=["empty-object", "empty", "spaces", "tab-newline", "null", "501", "501-accented",
         "number", "list", "bool", "wrong-key"],
)
def test_reject_invalid_reason_is_422_reason(api, body):
    """AC4: "... When the reason is missing or invalid (§D6), Then the response is `422`
    `validation_error` with `field` `"reason"` ... and no change." """
    e = api.submit_ok(EMP1, amount="84.00")
    before = api.snapshot(e["id"], EMP1)
    r = api.post_raw(f"/expenses/{e['id']}/reject", MGR_ENG, json=body)
    api.err(r, 422, "validation_error", "reason")
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b'"text"', b"null", b"42", b"{",
                                 b'["reason"]'])
def test_reject_non_object_body_is_422_null_field(api, raw):
    """AC4: "... When the reason is missing or invalid (§D6), Then the response is `422`
    `validation_error` with `field` `"reason"` (`null` for a body that is not a JSON object) and no
    change." """
    e = api.submit_ok(EMP1, amount="85.00")
    before = api.snapshot(e["id"], EMP1)
    r = api.post_raw(f"/expenses/{e['id']}/reject", MGR_ENG, content=raw)
    api.err(r, 422, "validation_error", None)
    assert_unchanged(api, e["id"], EMP1, before)


# ---------------------------------------------------------------------------
# AC5 — 403 forbidden
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_submitter_cannot_act_on_own_pending_expense(api, action):
    """AC5: "Given a pending expense, When approve or reject is called by its submitter ..., Then
    the response is `403` with `error.code` `"forbidden"` and `field` `null`, with no change." """
    e = api.submit_ok(MGR_ENG, amount="30.00")
    before = api.snapshot(e["id"], MGR_ENG)
    r = api.approve(e["id"], MGR_ENG) if action == "approve" else api.reject(e["id"], MGR_ENG, "x")
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], MGR_ENG, before)


@spec
@pytest.mark.ac("AC5")
def test_submitter_reject_with_invalid_reason_is_403_not_422(api):
    """AC5: "Given a pending expense, When ... reject is called by its submitter ..., Then the
    response is `403` with `error.code` `"forbidden"` and `field` `null`, with no change." (the
    submitter check precedes reason validation)."""
    e = api.submit_ok(EMP1, amount="31.00")
    before = api.snapshot(e["id"], EMP1)
    r = api.post_raw(f"/expenses/{e['id']}/reject", EMP1, content=b"not json")
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
@pytest.mark.ac("AC7")
@pytest.mark.parametrize("final", ["approved", "rejected"])
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_submitter_cannot_act_on_own_final_expense(api, final, action):
    """AC5: "... When approve or reject is called by its submitter ..., Then the response is `403`
    with `error.code` `"forbidden"` ..." (Appendix B §B.3: "in any status"; AC7 covers users other
    than the submitter)."""
    e = api.submit_ok(EMP1, amount="32.00")
    if final == "approved":
        ok(api.approve(e["id"], MGR_ENG))
    else:
        ok(api.reject(e["id"], MGR_ENG, "no"))
    before = api.snapshot(e["id"], EMP1)
    r = api.approve(e["id"], EMP1) if action == "approve" else api.reject(e["id"], EMP1, "x")
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_manager_who_escalated_cannot_act_again(api, action):
    """AC5: "Given a pending expense, When approve or reject is called ... by a user in the
    submitter's management chain who is not the current approver (e.g. a manager who already
    escalated it ...), Then the response is `403` with `error.code` `"forbidden"` and `field` `null`,
    with no change." """
    e = api.submit_ok(EMP1, amount="6000.00")
    ok(api.approve(e["id"], MGR_ENG))
    before = api.snapshot(e["id"], EMP1)
    r = api.approve(e["id"], MGR_ENG) if action == "approve" else api.reject(e["id"], MGR_ENG, "x")
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("actor", [VP, CEO])
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_higher_manager_not_yet_reached_cannot_act(api, actor, action):
    """AC5: "Given a pending expense, When approve or reject is called ... by a user in the
    submitter's management chain who is not the current approver (e.g. ... a higher manager it has
    not reached) ..., Then the response is `403` with `error.code` `"forbidden"` and `field` `null`,
    with no change." """
    e = api.submit_ok(EMP1, amount="40.00")
    before = api.snapshot(e["id"], EMP1)
    r = api.approve(e["id"], actor) if action == "approve" else api.reject(e["id"], actor, "x")
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
def test_non_current_chain_member_invalid_reason_is_403_not_422(api):
    """AC5: "... When ... reject is called ... by a user in the submitter's management chain who is
    not the current approver ..., Then the response is `403` with `error.code` `"forbidden"` ...,
    with no change." (the current-approver check precedes reason validation)."""
    e = api.submit_ok(EMP1, amount="41.00")
    before = api.snapshot(e["id"], EMP1)
    r = api.post_raw(f"/expenses/{e['id']}/reject", VP, json={"reason": ""})
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
def test_lower_chain_member_after_escalation_cannot_act(api):
    """AC5: "... by a user in the submitter's management chain who is not the current approver (e.g.
    a manager who already escalated it ...) ..., Then the response is `403` ..." (two escalations;
    the first escalating manager tries to approve)."""
    e = api.submit_ok(EMP6, amount="6000.00")
    ok(api.approve(e["id"], MGR_ZERO))
    ok(api.approve(e["id"], MGR_ENG))
    before = api.snapshot(e["id"], EMP6)
    api.err(api.approve(e["id"], MGR_ZERO), 403, "forbidden", None)
    api.err(api.reject(e["id"], MGR_ENG, "x"), 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP6, before)


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_expense_with_null_approver_cannot_be_acted_on(api, action):
    """AC5: "... or by a user who can see it, on an expense whose `current_approver_id` is `null`,
    Then the response is `403` with `error.code` `"forbidden"` and `field` `null`, with no change."
    (u-ceo has no manager and submits it, so only u-ceo can see it. Note: because the only user
    who can see it is its submitter, it is §D6 step 3 (the caller is the submitter) that decides
    the `403` here, not step 5 (the caller is not the current approver / `current_approver_id` is
    `null`); this test checks that the outcome is `403 forbidden` with no change.)"""
    e = api.submit_ok(CEO, amount="50.00")
    assert e["current_approver_id"] is None
    before = api.snapshot(e["id"], CEO)
    r = api.approve(e["id"], CEO) if action == "approve" else api.reject(e["id"], CEO, "x")
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], CEO, before)


# ---------------------------------------------------------------------------
# AC6 — visibility
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC6")
@pytest.mark.parametrize("viewer", [EMP6, MGR_ZERO, MGR_ENG, VP, CEO])
def test_submitter_and_chain_can_read_expense(api, viewer):
    """AC6: "Given an expense, When `GET /expenses/{id}` ... is called by its submitter or by any
    user in the submitter's management chain, Then the response is `200` ..." """
    e = api.submit_ok(EMP6, amount="60.00")
    r = api.get(e["id"], viewer)
    assert r.status_code == 200
    assert r.json() == e


@spec
@pytest.mark.ac("AC6")
@pytest.mark.parametrize("viewer", [EMP6, MGR_ZERO, MGR_ENG, VP, CEO])
def test_submitter_and_chain_can_read_history(api, viewer):
    """AC6: "Given an expense, When ... `GET /expenses/{id}/audit` is called by its submitter or by
    any user in the submitter's management chain, Then the response is `200` ..." """
    e = api.submit_ok(EMP6, amount="61.00")
    ok(api.approve(e["id"], MGR_ZERO))
    r = api.audit(e["id"], viewer)
    assert r.status_code == 200
    assert r.json() == api.audit(e["id"], EMP6).json()
    assert [ev["event"] for ev in r.json()["items"]] == ["submitted", "escalated"]


@spec
@pytest.mark.ac("AC6")
@pytest.mark.parametrize(
    "submitter,outsider",
    [
        (EMP6, EMP7),        # peer (same manager)
        (EMP6, EMP1),        # in a sibling branch
        (EMP6, MGR_FIN),     # unrelated manager
        (MGR_ENG, EMP1),     # subordinate
        (MGR_ENG, MGR_ZERO), # subordinate manager
        (MGR_ENG, EMP6),     # indirect subordinate
        (MGR_ENG, MGR_FIN),  # peer manager
        (VP, MGR_ENG),       # subordinate of a submitter whose manager is the CEO
    ],
)
def test_outsider_reads_get_404(api, submitter, outsider):
    """AC6: "... When any of those two reads ... is called by any other seeded user, Then the
    response is `404` `not_found` with no change ..." """
    e = api.submit_ok(submitter, amount="62.00")
    before = api.snapshot(e["id"], submitter)
    api.err(api.get(e["id"], outsider), 404, "not_found", None)
    api.err(api.audit(e["id"], outsider), 404, "not_found", None)
    assert_unchanged(api, e["id"], submitter, before)


@spec
@pytest.mark.ac("AC6")
@pytest.mark.parametrize("outsider", [EMP2, MGR_FIN, EMP4, EMP7])
@pytest.mark.parametrize("action", ["approve", "reject", "reject-invalid"])
def test_outsider_approve_or_reject_gets_404(api, outsider, action):
    """AC6: "... When any of those two reads, approve or reject is called by any other seeded user,
    Then the response is `404` `not_found` with no change ..." """
    e = api.submit_ok(EMP1, amount="63.00")
    before = api.snapshot(e["id"], EMP1)
    if action == "approve":
        r = api.approve(e["id"], outsider)
    elif action == "reject":
        r = api.reject(e["id"], outsider, "no")
    else:
        r = api.post_raw(f"/expenses/{e['id']}/reject", outsider, content=b"not json")
    api.err(r, 404, "not_found", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC6")
@pytest.mark.parametrize("final", ["approved", "rejected"])
def test_outsider_on_final_expense_gets_404_not_409(api, final):
    """AC6: "... When any of those two reads, approve or reject is called by any other seeded user,
    Then the response is `404` `not_found` with no change ..." (visibility is checked before
    status)."""
    e = api.submit_ok(EMP1, amount="64.00")
    if final == "approved":
        ok(api.approve(e["id"], MGR_ENG))
    else:
        ok(api.reject(e["id"], MGR_ENG, "no"))
    before = api.snapshot(e["id"], EMP1)
    api.err(api.approve(e["id"], MGR_FIN), 404, "not_found", None)
    api.err(api.reject(e["id"], EMP2, "x"), 404, "not_found", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC6")
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_approve_or_reject_unknown_id_is_404(api, action):
    """AC6: "... When any of those two reads, approve or reject is called by any other seeded user,
    Then the response is `404` `not_found` ..." (api §6.4: an id that does not exist, or is not in
    exact decimal form, is reported the same way)."""
    e = api.submit_ok(EMP1, amount="65.00")
    for path_id in (e["id"] + 1_000_000, "abc", "0", f"0{e['id']}"):
        if action == "approve":
            r = api.approve(path_id, MGR_ENG)
        else:
            r = api.reject(path_id, MGR_ENG, "x")
        api.err(r, 404, "not_found", None)
    assert api.get(e["id"], EMP1).json()["status"] == "pending"


@spec
@pytest.mark.ac("AC6")
def test_list_still_shows_only_own_submissions(api):
    """AC6: "... and `GET /expenses` still lists only the caller's own submissions." """
    sub = api.submit_ok(EMP1, amount="66.00")
    own = api.submit_ok(MGR_ENG, amount="67.00")
    for viewer in (MGR_ENG, VP, CEO):
        items = ok(api.list(viewer))["items"]
        ids = [i["id"] for i in items]
        assert sub["id"] not in ids
        assert all(i["submitter_id"] == viewer for i in items)
        assert ids == sorted(ids)
    assert own["id"] in [i["id"] for i in ok(api.list(MGR_ENG))["items"]]


# ---------------------------------------------------------------------------
# AC7 — 409 on final expenses
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC7")
@pytest.mark.parametrize("actor", [MGR_ENG, VP, CEO])
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_act_on_approved_expense_is_409(api, actor, action):
    """AC7: "Given an expense whose status is `"approved"` ..., When any user who can see it, other
    than its submitter, calls approve or reject (including the user who finalised it), Then the
    response is `409` with `error.code` `"invalid_state"`, with no change." """
    e = api.submit_ok(EMP1, amount="70.00")
    ok(api.approve(e["id"], MGR_ENG))
    before = api.snapshot(e["id"], EMP1)
    r = api.approve(e["id"], actor) if action == "approve" else api.reject(e["id"], actor, "x")
    api.err(r, 409, "invalid_state", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC7")
@pytest.mark.parametrize("actor", [MGR_ENG, VP, CEO])
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_act_on_rejected_expense_is_409(api, actor, action):
    """AC7: "Given an expense whose status is ... `"rejected"`, When any user who can see it, other
    than its submitter, calls approve or reject (including the user who finalised it), Then the
    response is `409` with `error.code` `"invalid_state"`, with no change." """
    e = api.submit_ok(EMP1, amount="71.00")
    ok(api.reject(e["id"], MGR_ENG, "nope"))
    before = api.snapshot(e["id"], EMP1)
    r = api.approve(e["id"], actor) if action == "approve" else api.reject(e["id"], actor, "x")
    api.err(r, 409, "invalid_state", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC7")
def test_escalating_manager_on_final_expense_gets_409(api):
    """AC7: "Given an expense whose status is `"approved"` ..., When any user who can see it, other
    than its submitter, calls approve or reject ..., Then the response is `409` with `error.code`
    `"invalid_state"`, with no change." (a chain member who escalated it earlier)."""
    e = api.submit_ok(EMP6, amount="72.00")
    ok(api.approve(e["id"], MGR_ZERO))
    ok(api.approve(e["id"], MGR_ENG))
    before = api.snapshot(e["id"], EMP6)
    api.err(api.approve(e["id"], MGR_ZERO), 409, "invalid_state", None)
    api.err(api.reject(e["id"], MGR_ZERO, "x"), 409, "invalid_state", None)
    assert_unchanged(api, e["id"], EMP6, before)


@spec
@pytest.mark.ac("AC7")
@pytest.mark.parametrize("final", ["approved", "rejected"])
def test_reject_final_expense_with_invalid_reason_is_409_not_422(api, final):
    """AC7: "Given an expense whose status is `"approved"` or `"rejected"`, When any user who can see
    it, other than its submitter, calls ... reject ..., Then the response is `409` with `error.code`
    `"invalid_state"`, with no change." (the status check precedes reason validation)."""
    e = api.submit_ok(EMP1, amount="73.00")
    if final == "approved":
        ok(api.approve(e["id"], MGR_ENG))
    else:
        ok(api.reject(e["id"], MGR_ENG, "no"))
    before = api.snapshot(e["id"], EMP1)
    r = api.post_raw(f"/expenses/{e['id']}/reject", MGR_ENG, content=b"")
    api.err(r, 409, "invalid_state", None)
    assert_unchanged(api, e["id"], EMP1, before)


# ---------------------------------------------------------------------------
# 401 unauthenticated on approve, reject and GET /approvals (§D6 step 1, api §4)
#
# Marked AC5: of AC5 and AC6, AC5 is the criterion whose text is about authorization, i.e. which
# callers may perform approve or reject at all (everyone else gets `403 forbidden`). AC6 is about
# visibility (which seeded users may see an expense, `404 not_found`). A caller with no valid
# identity is the first case of "may not act" (§D6 check order: 401 precedes every other check).
# ---------------------------------------------------------------------------

BAD_IDENTITIES = [
    pytest.param(None, id="missing"),
    pytest.param("", id="empty"),
    pytest.param("u-nobody", id="unknown"),
    pytest.param("U-MGR-ENG", id="wrong-case"),
]


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_approve_bad_identity_is_401(api, user):
    """AC5: "Given a pending expense, When approve or reject is called by ... Then the response is
    `403` ..." — marked AC5 because AC5 is the authorization criterion (who may approve or reject),
    whereas AC6 covers visibility (`404`). §D6 step 1 / api §4: with `X-User-Id` missing, empty,
    unknown or in the wrong case, approve gets `401` `unauthenticated` with `field` `null`, with no
    change."""
    e = api.submit_ok(EMP1, amount="90.00")
    before = api.snapshot(e["id"], EMP1)
    api.err(api.approve(e["id"], user), 401, "unauthenticated", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_reject_bad_identity_is_401(api, user):
    """AC5: "Given a pending expense, When approve or reject is called by ... Then the response is
    `403` ..." — marked AC5 because AC5 is the authorization criterion (who may approve or reject),
    whereas AC6 covers visibility (`404`). §D6 step 1 / api §4: reject with a valid reason and a
    missing, empty, unknown or wrong-case `X-User-Id` gets `401` `unauthenticated` with `field`
    `null`, with no change."""
    e = api.submit_ok(EMP1, amount="91.00")
    before = api.snapshot(e["id"], EMP1)
    api.err(api.reject(e["id"], user, "valid reason"), 401, "unauthenticated", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_reject_bad_identity_and_invalid_body_is_401(api, user):
    """AC5: "Given a pending expense, When approve or reject is called by ... Then the response is
    `403` ..." — marked AC5 because AC5 is the authorization criterion (who may approve or reject),
    whereas AC6 covers visibility (`404`). §D6 check order: identity (step 1, `401`) comes before
    reason validation (step 6, `422`), so a bad identity with an invalid body gets `401`
    `unauthenticated`, with no change."""
    e = api.submit_ok(EMP1, amount="92.00")
    before = api.snapshot(e["id"], EMP1)
    path = f"/expenses/{e['id']}/reject"
    api.err(api.post_raw(path, user, content=b"not json"), 401, "unauthenticated", None)
    api.err(api.post_raw(path, user, json={"reason": ""}), 401, "unauthenticated", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_reject_bad_identity_on_nonexistent_id_is_401_not_404(api, user):
    """AC5: "Given a pending expense, When approve or reject is called by ... Then the response is
    `403` ..." — marked AC5 because AC5 is the authorization criterion (who may approve or reject),
    whereas AC6 covers visibility (`404`). §D6 check order / api §4: identity (step 1) comes before
    existence (step 2), so reject of an id that does not exist with a bad `X-User-Id` gets `401`
    `unauthenticated`, never `404`."""
    e = api.submit_ok(EMP1, amount="93.00")
    for path_id in (e["id"] + 1_000_000, "abc"):
        api.err(api.reject(path_id, user, "valid reason"), 401, "unauthenticated", None)


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_approvals_bad_identity_is_401(api, user):
    """AC5: "... When approve or reject is called by ... Then the response is `403` ..." — marked
    AC5 because AC5 is the authorization criterion of SPEC-002 (who may act on an expense), whereas
    AC6 covers visibility (`404`); `GET /approvals` is the queue of those actions. api §4: every
    endpoint except `GET /health` answers a missing, empty, unknown or wrong-case `X-User-Id` with
    `401` `unauthenticated` and `field` `null`."""
    api.submit_ok(EMP1, amount="94.00")  # u-mgr-eng's queue is not empty
    api.err(api.approvals(user), 401, "unauthenticated", None)


# ---------------------------------------------------------------------------
# History timestamps of the events after submission (api §6.4, §9)
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC2")
@pytest.mark.ac("AC3")
def test_escalated_and_approved_events_have_ordered_timestamps(api):
    """AC2: "... and an `approved` event is appended ..."; AC3: "... and an `escalated` event is
    appended ..." (api §6.4: each `at` is a UTC timestamp in the contract format; api §9: never
    earlier than the `at` of the previous event). 50.00 USD: u-mgr-zero escalates, u-mgr-eng
    approves."""
    e = api.submit_ok(EMP6, amount="50.00")
    ok(api.approve(e["id"], MGR_ZERO))
    ok(api.approve(e["id"], MGR_ENG))
    events = api.events(e["id"], EMP6)
    assert [ev["event"] for ev in events] == ["submitted", "escalated", "approved"]
    assert_history_times(events)


@spec
@pytest.mark.ac("AC4")
def test_rejected_event_has_ordered_timestamp(api):
    """AC4: "... and a `rejected` event with that `reason` is appended ..." (api §6.4: each `at` is a
    UTC timestamp in the contract format; api §9: never earlier than the `at` of the previous
    event). 7000.00 USD: u-mgr-eng escalates, u-vp-ops rejects."""
    e = api.submit_ok(EMP1, amount="7000.00")
    ok(api.approve(e["id"], MGR_ENG))
    ok(api.reject(e["id"], VP, "too expensive"))
    events = api.events(e["id"], EMP1)
    assert [ev["event"] for ev in events] == ["submitted", "escalated", "rejected"]
    assert_history_times(events)


# ---------------------------------------------------------------------------
# Reject body with a non-JSON Content-Type (§D6: Content-Type is not checked)
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC4")
def test_reject_valid_body_with_non_json_content_type_succeeds(api):
    """AC4: "Given a pending expense, When its current approver calls `POST /expenses/{id}/reject`
    with a valid `reason`, Then the response is `200` with `status` `"rejected"`,
    `current_approver_id` `null` and `rejection_reason` equal to the reason sent ..." (§D6:
    `Content-Type` is not checked; the body is parsed as JSON)."""
    e = api.submit_ok(EMP1, amount="95.00")
    headers = {**api.h(MGR_ENG), "Content-Type": "text/plain"}
    r = api.client.post(f"/expenses/{e['id']}/reject", content=b'{"reason": "Missing receipt"}',
                        headers=headers)
    body = ok(r)
    assert body["status"] == "rejected"
    assert body["current_approver_id"] is None
    assert body["rejection_reason"] == "Missing receipt"
