"""SPEC-004 — Two approvers for expenses at or above the threshold
(contracts/api.md + contracts/SPEC-002-delta.md + contracts/SPEC-004-delta.md).

Black-box HTTP tests. Every test creates the data it needs.

Seed (seed/org.json): two_level_threshold_usd "1000.00"; EUR 1.0800, GBP 1.2700, INR 0.0120.
    u-ceo (100000.00, no manager)
      u-vp-ops (20000.00)
        u-mgr-eng (5000.00)
          u-mgr-zero ("0")
            u-emp-06, u-emp-07
          u-emp-01, u-emp-02, u-emp-03, u-emp-08
        u-mgr-fin (2500.00)
          u-emp-04, u-emp-05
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
EMP4 = "u-emp-04"   # -> MGR_FIN
EMP6 = "u-emp-06"   # -> MGR_ZERO

spec = pytest.mark.spec("SPEC-004")


def ok(resp):
    assert resp.status_code == 200, resp.text
    return resp.json()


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


def assert_unchanged(api, eid, viewer, before):
    assert api.snapshot(eid, viewer) == before


# ---------------------------------------------------------------------------
# AC1 — approvals_required fixed at submission
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC1")
@pytest.mark.parametrize(
    "amount,currency,required",
    [
        ("1000.00", "USD", 2),
        ("999.99", "USD", 1),
        ("925.93", "EUR", 2),        # exact 1000.0044
        ("925.92", "EUR", 1),        # exact 999.9936
        ("787.41", "GBP", 2),        # exact 1000.0107
        ("787.40", "GBP", 1),        # exact 999.998
        ("83333.34", "INR", 2),      # exact 1000.00008
        ("83333.33", "INR", 1),      # exact 999.99996, shown "1000.00"
        ("0.01", "USD", 1),
        ("1000.01", "USD", 2),
        ("999999999.99", "USD", 2),
    ],
)
def test_approvals_required_from_exact_usd_amount(api, amount, currency, required):
    """AC1: "Given the seed threshold, When an expense is submitted, Then the `201` Expense has
    `approvals` `[]` and `approvals_required` `2` if its exact USD amount is at or above the
    threshold and `1` otherwise (with the shipped seed: `"1000.00"` USD and `"925.93"` EUR → 2;
    `"999.99"` USD and `"925.92"` EUR → 1) ..." """
    r = api.submit(EMP1, amount=amount, currency=currency)
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["approvals"] == []
    assert e["approvals_required"] == required
    assert isinstance(e["approvals_required"], int) and not isinstance(e["approvals_required"], bool)
    assert e["status"] == "pending"


@spec
@pytest.mark.ac("AC1")
def test_threshold_uses_exact_amount_not_display(api):
    """AC1: "... `approvals_required` `2` if its exact USD amount is at or above the threshold and
    `1` otherwise ..." (`"83333.33"` INR is shown as `"1000.00"` but its exact amount 999.99996 is
    below the threshold)."""
    e = api.submit_ok(EMP1, amount="83333.33", currency="INR")
    assert e["amount_usd"] == "1000.00"
    assert e["approvals_required"] == 1


@spec
@pytest.mark.ac("AC1")
def test_approvals_required_unchanged_through_two_level_flow(api):
    """AC1: "... and every later Expense object for it shows the same `approvals_required`." (read,
    list, approvals queue, escalation, first approval and final approval)."""
    e = api.submit_ok(EMP6, amount="1000.00")
    assert e["approvals_required"] == 2
    seen = [api.get(e["id"], EMP6).json()]
    seen += [i for i in ok(api.list(EMP6))["items"] if i["id"] == e["id"]]
    seen += [i for i in ok(api.approvals(MGR_ZERO))["items"] if i["id"] == e["id"]]
    seen.append(ok(api.approve(e["id"], MGR_ZERO)))   # escalation
    seen.append(ok(api.approve(e["id"], MGR_ENG)))    # first approval
    seen += [i for i in ok(api.approvals(VP))["items"] if i["id"] == e["id"]]
    seen.append(ok(api.approve(e["id"], VP)))         # second approval
    seen.append(api.get(e["id"], VP).json())
    assert len(seen) == 8
    assert all(s["approvals_required"] == 2 for s in seen)


@spec
@pytest.mark.ac("AC1")
def test_approvals_required_unchanged_after_rejection(api):
    """AC1: "... and every later Expense object for it shows the same `approvals_required`." (one-
    and two-approval expenses that are rejected)."""
    small = api.submit_ok(EMP1, amount="999.99")
    big = api.submit_ok(EMP1, amount="1000.00")
    assert ok(api.reject(small["id"], MGR_ENG, "no"))["approvals_required"] == 1
    assert ok(api.reject(big["id"], MGR_ENG, "no"))["approvals_required"] == 2
    assert api.get(small["id"], EMP1).json()["approvals_required"] == 1
    assert api.get(big["id"], EMP1).json()["approvals_required"] == 2


# ---------------------------------------------------------------------------
# AC2 — first approval
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC2")
@pytest.mark.parametrize(
    "submitter,approver,second,amount,currency",
    [
        (EMP1, MGR_ENG, VP, "1500.00", "USD"),
        (EMP1, MGR_ENG, VP, "1000.00", "USD"),      # exactly at threshold
        (EMP1, MGR_ENG, VP, "925.93", "EUR"),       # exact 1000.0044
        (EMP1, MGR_ENG, VP, "5000.00", "USD"),      # exactly at approver's limit
        (EMP4, MGR_FIN, VP, "2500.00", "USD"),
        (MGR_ENG, VP, CEO, "20000.00", "USD"),
    ],
)
def test_within_limit_first_approval_passes_to_manager(api, submitter, approver, second,
                                                       amount, currency):
    """AC2: "Given a pending two-approval expense with no approvals whose current approver is within
    limit and has a manager M, When that approver calls approve, Then the response is `200` with
    `status` `"pending"`, `approvals` `[<approver>]` and `current_approver_id` M ..." """
    e = api.submit_ok(submitter, amount=amount, currency=currency)
    assert e["approvals_required"] == 2
    assert e["current_approver_id"] == approver
    body = ok(api.approve(e["id"], approver))
    assert body["status"] == "pending"
    assert body["approvals"] == [approver]
    assert body["current_approver_id"] == second
    assert body["rejection_reason"] is None
    assert api.get(e["id"], submitter).json() == body


@spec
@pytest.mark.ac("AC2")
def test_first_approval_appends_first_approval_event(api):
    """AC2: "... and a `first_approval` event is appended (`actor_id` the approver, `from_status` and
    `to_status` `"pending"`, `assigned_to` M)." """
    e = api.submit_ok(EMP1, amount="1500.00")
    ok(api.approve(e["id"], MGR_ENG))
    events = api.events(e["id"], EMP1)
    assert len(events) == 2
    assert_event(events[0], seq=1, event="submitted", actor=EMP1, from_status=None,
                 to_status="pending", assigned_to=MGR_ENG)
    assert_event(events[1], seq=2, event="first_approval", actor=MGR_ENG, from_status="pending",
                 to_status="pending", assigned_to=VP)


@spec
@pytest.mark.ac("AC2")
def test_expense_awaiting_second_approval_in_second_approvers_queue(api):
    """AC2: "... Then the response is `200` with `status` `"pending"`, `approvals` `[<approver>]` and
    `current_approver_id` M ..." (§E4: `GET /approvals` of M includes it; the first approver's does
    not)."""
    e = api.submit_ok(EMP4, amount="1200.00")
    ok(api.approve(e["id"], MGR_FIN))
    vp_items = {i["id"]: i for i in ok(api.approvals(VP))["items"]}
    assert e["id"] in vp_items
    assert vp_items[e["id"]]["approvals"] == [MGR_FIN]
    assert e["id"] not in [i["id"] for i in ok(api.approvals(MGR_FIN))["items"]]


# ---------------------------------------------------------------------------
# AC3 — second approval
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC3")
def test_second_approval_finalises_with_two_approvers(api):
    """AC3: "Given a pending two-approval expense with one approval whose current approver is within
    limit, When that approver calls approve, Then the response is `200` with `status` `"approved"`,
    `current_approver_id` `null` and `approvals` holding two different user ids (first approver,
    then this approver) ..." """
    e = api.submit_ok(EMP1, amount="1500.00")
    ok(api.approve(e["id"], MGR_ENG))
    body = ok(api.approve(e["id"], VP))
    assert body["status"] == "approved"
    assert body["current_approver_id"] is None
    assert body["approvals"] == [MGR_ENG, VP]
    assert body["approvals_required"] == 2
    assert api.get(e["id"], EMP1).json() == body


@spec
@pytest.mark.ac("AC3")
def test_second_approval_appends_approved_event(api):
    """AC3: "... and an `approved` event is appended (`actor_id` this approver, `assigned_to`
    `null`)." (full history as in the §E5 illustration)."""
    e = api.submit_ok(EMP1, amount="1500.00")
    ok(api.approve(e["id"], MGR_ENG))
    ok(api.approve(e["id"], VP))
    events = api.events(e["id"], EMP1)
    assert len(events) == 3
    assert_event(events[0], seq=1, event="submitted", actor=EMP1, from_status=None,
                 to_status="pending", assigned_to=MGR_ENG)
    assert_event(events[1], seq=2, event="first_approval", actor=MGR_ENG, from_status="pending",
                 to_status="pending", assigned_to=VP)
    assert_event(events[2], seq=3, event="approved", actor=VP, from_status="pending",
                 to_status="approved", assigned_to=None)


@spec
@pytest.mark.ac("AC3")
def test_second_approval_by_top_of_chain(api):
    """AC3: "Given a pending two-approval expense with one approval whose current approver is within
    limit, When that approver calls approve, Then the response is `200` with `status` `"approved"`,
    `current_approver_id` `null` and `approvals` holding two different user ids (first approver,
    then this approver) ..." (second approver u-ceo, who has no manager)."""
    e = api.submit_ok(MGR_ENG, amount="15000.00")
    ok(api.approve(e["id"], VP))
    body = ok(api.approve(e["id"], CEO))
    assert body["status"] == "approved"
    assert body["current_approver_id"] is None
    assert body["approvals"] == [VP, CEO]


# ---------------------------------------------------------------------------
# AC4 — escalation is not an approval
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize(
    "submitter,approver,manager,amount",
    [(EMP6, MGR_ZERO, MGR_ENG, "1000.00"),   # "0" limit
     (EMP1, MGR_ENG, VP, "5000.01"),         # one cent above 5000.00
     (EMP4, MGR_FIN, VP, "2500.01")],        # one cent above 2500.00
)
def test_not_within_limit_escalates_without_approval(api, submitter, approver, manager, amount):
    """AC4: "Given a pending two-approval expense with no approvals whose current approver is not
    within limit and has a manager, When that approver calls approve, Then the response is `200`
    with `status` `"pending"`, `current_approver_id` the approver's manager and `approvals`
    unchanged ..." """
    e = api.submit_ok(submitter, amount=amount)
    assert e["approvals_required"] == 2
    body = ok(api.approve(e["id"], approver))
    assert body["status"] == "pending"
    assert body["current_approver_id"] == manager
    assert body["approvals"] == []


@spec
@pytest.mark.ac("AC4")
def test_escalation_appends_escalated_event(api):
    """AC4: "... and an `escalated` event is appended ..." """
    e = api.submit_ok(EMP6, amount="1000.00")
    ok(api.approve(e["id"], MGR_ZERO))
    events = api.events(e["id"], EMP6)
    assert len(events) == 2
    assert_event(events[1], seq=2, event="escalated", actor=MGR_ZERO, from_status="pending",
                 to_status="pending", assigned_to=MGR_ENG)


@spec
@pytest.mark.ac("AC4")
def test_escalating_user_never_added_to_approvals(api):
    """AC4: "... the escalating user is never added to `approvals`." (escalated by the "0"-limit
    manager, then first and second approvals)."""
    e = api.submit_ok(EMP6, amount="1000.00")
    ok(api.approve(e["id"], MGR_ZERO))
    b1 = ok(api.approve(e["id"], MGR_ENG))
    assert b1["approvals"] == [MGR_ENG]
    assert b1["current_approver_id"] == VP
    b2 = ok(api.approve(e["id"], VP))
    assert b2["status"] == "approved"
    assert b2["approvals"] == [MGR_ENG, VP]
    assert MGR_ZERO not in b2["approvals"]
    assert [ev["event"] for ev in api.events(e["id"], EMP6)] == [
        "submitted", "escalated", "first_approval", "approved"]


@spec
@pytest.mark.ac("AC4")
def test_escalation_before_first_approval_moves_second_approver_up(api):
    """AC4: "... When that approver calls approve, Then the response is `200` with `status`
    `"pending"`, `current_approver_id` the approver's manager and `approvals` unchanged ...; the
    escalating user is never added to `approvals`." (6000.00 USD: u-mgr-eng escalates, u-vp-ops gives
    the first approval, u-ceo the second)."""
    e = api.submit_ok(EMP1, amount="6000.00")
    esc = ok(api.approve(e["id"], MGR_ENG))
    assert esc["approvals"] == [] and esc["current_approver_id"] == VP
    first = ok(api.approve(e["id"], VP))
    assert first["status"] == "pending"
    assert first["approvals"] == [VP]
    assert first["current_approver_id"] == CEO
    final = ok(api.approve(e["id"], CEO))
    assert final["status"] == "approved"
    assert final["approvals"] == [VP, CEO]
    events = api.events(e["id"], EMP1)
    assert_event(events[1], seq=2, event="escalated", actor=MGR_ENG, from_status="pending",
                 to_status="pending", assigned_to=VP)
    assert_event(events[2], seq=3, event="first_approval", actor=VP, from_status="pending",
                 to_status="pending", assigned_to=CEO)
    assert_event(events[3], seq=4, event="approved", actor=CEO, from_status="pending",
                 to_status="approved", assigned_to=None)


# ---------------------------------------------------------------------------
# AC5 — after the first approval
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_first_approver_cannot_act_again(api, action):
    """AC5: "Given a two-approval expense after its first approval, When the first approver calls
    approve or reject, Then the response is `403` `forbidden` with no change ..." """
    e = api.submit_ok(EMP1, amount="1500.00")
    ok(api.approve(e["id"], MGR_ENG))
    before = api.snapshot(e["id"], EMP1)
    r = api.approve(e["id"], MGR_ENG) if action == "approve" else api.reject(e["id"], MGR_ENG, "x")
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_higher_manager_cannot_act_before_second_approver(api, action):
    """AC5: "Given a two-approval expense after its first approval, When ... approve or reject ...
    Then the response is `403` `forbidden` with no change ..." (Appendix B §B.3: a user higher in
    the chain than the current second approver)."""
    e = api.submit_ok(EMP1, amount="1500.00")
    ok(api.approve(e["id"], MGR_ENG))
    before = api.snapshot(e["id"], EMP1)
    r = api.approve(e["id"], CEO) if action == "approve" else api.reject(e["id"], CEO, "x")
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC5")
def test_reject_after_first_approval_keeps_approvals(api):
    """AC5: "... When the current approver calls reject with a valid reason, Then the response is
    `200` with `status` `"rejected"` and `approvals` still holding the first approver." """
    e = api.submit_ok(EMP1, amount="1500.00")
    ok(api.approve(e["id"], MGR_ENG))
    body = ok(api.reject(e["id"], VP, "Over budget"))
    assert body["status"] == "rejected"
    assert body["approvals"] == [MGR_ENG]
    assert body["current_approver_id"] is None
    assert body["rejection_reason"] == "Over budget"
    assert api.get(e["id"], EMP1).json() == body
    events = api.events(e["id"], EMP1)
    assert_event(events[-1], seq=3, event="rejected", actor=VP, from_status="pending",
                 to_status="rejected", assigned_to=None, reason="Over budget")


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("actor", [MGR_ENG, VP, CEO])
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_act_on_approved_two_approval_expense_is_409(api, actor, action):
    """AC5: "Given a two-approval expense after its first approval, When the first approver calls
    approve or reject ..." (Appendix B §B.3 / TP-SPEC-004 negative cases: approve or reject an
    `approved` two-approval expense → `409`, with no change)."""
    e = api.submit_ok(EMP1, amount="1500.00")
    ok(api.approve(e["id"], MGR_ENG))
    ok(api.approve(e["id"], VP))
    before = api.snapshot(e["id"], EMP1)
    r = api.approve(e["id"], actor) if action == "approve" else api.reject(e["id"], actor, "x")
    api.err(r, 409, "invalid_state", None)
    assert_unchanged(api, e["id"], EMP1, before)


# ---------------------------------------------------------------------------
# AC6 — within-limit first approver with no manager
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC6")
@pytest.mark.parametrize("amount", ["1000.00", "925.93 EUR", "20000.00", "100000.00"])
def test_first_approval_by_user_without_manager_is_403(api, amount):
    """AC6: "Given a pending two-approval expense with no approvals whose current approver is within
    limit but has no manager, When that approver calls approve, Then the response is `403` with
    `error.code` `"forbidden"`, with no change (the expense stays `pending` with `approvals` `[]`)."
    (u-vp-ops submits; u-ceo is the current approver)."""
    value, _, currency = amount.partition(" ")
    e = api.submit_ok(VP, amount=value, currency=currency or "USD")
    assert e["approvals_required"] == 2
    assert e["current_approver_id"] == CEO
    before = api.snapshot(e["id"], VP)
    api.err(api.approve(e["id"], CEO), 403, "forbidden", None)
    assert_unchanged(api, e["id"], VP, before)
    after = api.get(e["id"], VP).json()
    assert after["status"] == "pending"
    assert after["approvals"] == []


@spec
@pytest.mark.ac("AC6")
def test_no_manager_approver_may_still_reject_two_approval_expense(api):
    """AC6: "Given a pending two-approval expense with no approvals whose current approver is within
    limit but has no manager, When that approver calls approve, Then the response is `403` ..."
    (Appendix B §B.3: the manager may still reject it)."""
    e = api.submit_ok(VP, amount="3000.00")
    api.err(api.approve(e["id"], CEO), 403, "forbidden", None)
    body = ok(api.reject(e["id"], CEO, "cannot be approved"))
    assert body["status"] == "rejected"
    assert body["approvals"] == []


# ---------------------------------------------------------------------------
# AC7 — single-approval expenses unchanged
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC7")
@pytest.mark.parametrize(
    "submitter,approver,amount,currency",
    [
        (EMP1, MGR_ENG, "999.99", "USD"),
        (EMP1, MGR_ENG, "925.92", "EUR"),      # exact 999.9936
        (EMP1, MGR_ENG, "83333.33", "INR"),    # exact 999.99996
        (EMP4, MGR_FIN, "10.00", "USD"),
        (VP, CEO, "999.99", "USD"),            # approver without a manager
    ],
)
def test_single_approval_expense_approved_by_one_approver(api, submitter, approver, amount,
                                                          currency):
    """AC7: "Given a pending expense with `approvals_required` 1, When its within-limit current
    approver calls approve, Then the response is `200` with `status` `"approved"` and `approvals`
    `[<approver>]` ..." """
    e = api.submit_ok(submitter, amount=amount, currency=currency)
    assert e["approvals_required"] == 1
    assert e["approvals"] == []
    body = ok(api.approve(e["id"], approver))
    assert body["status"] == "approved"
    assert body["approvals"] == [approver]
    assert body["current_approver_id"] is None
    assert body["approvals_required"] == 1


@spec
@pytest.mark.ac("AC7")
def test_single_approval_appends_approved_event(api):
    """AC7: "... When its within-limit current approver calls approve, Then the response is `200`
    ... and an `approved` event is appended, as in §D6 ..." """
    e = api.submit_ok(EMP1, amount="999.99")
    ok(api.approve(e["id"], MGR_ENG))
    events = api.events(e["id"], EMP1)
    assert [ev["event"] for ev in events] == ["submitted", "approved"]
    assert_event(events[1], seq=2, event="approved", actor=MGR_ENG, from_status="pending",
                 to_status="approved", assigned_to=None)


@spec
@pytest.mark.ac("AC7")
def test_single_approval_after_escalation_lists_only_approver(api):
    """AC7: "Given a pending expense with `approvals_required` 1, When its within-limit current
    approver calls approve, Then the response is `200` with `status` `"approved"` and `approvals`
    `[<approver>]` and an `approved` event is appended, as in §D6 ..." (after an escalation by the
    "0"-limit manager)."""
    e = api.submit_ok(EMP6, amount="500.00")
    esc = ok(api.approve(e["id"], MGR_ZERO))
    assert esc["approvals"] == []
    body = ok(api.approve(e["id"], MGR_ENG))
    assert body["status"] == "approved"
    assert body["approvals"] == [MGR_ENG]
    assert [ev["event"] for ev in api.events(e["id"], EMP6)] == [
        "submitted", "escalated", "approved"]


# ---------------------------------------------------------------------------
# History timestamps of the events after submission (api §6.4, §9)
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC2")
@pytest.mark.ac("AC3")
@pytest.mark.ac("AC4")
def test_two_level_history_has_ordered_timestamps(api):
    """AC4: "... and an `escalated` event is appended ..."; AC2: "... and a `first_approval` event
    is appended ..."; AC3: "... and an `approved` event is appended ..." (api §6.4: each `at` is a
    UTC timestamp in the contract format; api §9: never earlier than the `at` of the previous
    event). 1000.00 USD: u-mgr-zero escalates, u-mgr-eng gives the first approval, u-vp-ops the
    second."""
    e = api.submit_ok(EMP6, amount="1000.00")
    ok(api.approve(e["id"], MGR_ZERO))
    ok(api.approve(e["id"], MGR_ENG))
    ok(api.approve(e["id"], VP))
    events = api.events(e["id"], EMP6)
    assert [ev["event"] for ev in events] == [
        "submitted", "escalated", "first_approval", "approved"]
    assert_history_times(events)


@spec
@pytest.mark.ac("AC5")
def test_reject_after_first_approval_has_ordered_timestamps(api):
    """AC5: "... When the current approver calls reject with a valid reason, Then the response is
    `200` with `status` `"rejected"` ..." (api §6.4: each `at` after submission is a UTC timestamp
    in the contract format; api §9: never earlier than the `at` of the previous event)."""
    e = api.submit_ok(EMP1, amount="1500.00")
    ok(api.approve(e["id"], MGR_ENG))
    ok(api.reject(e["id"], VP, "Over budget"))
    events = api.events(e["id"], EMP1)
    assert [ev["event"] for ev in events] == ["submitted", "first_approval", "rejected"]
    assert_history_times(events)


# ---------------------------------------------------------------------------
# Further reject and boundary cases
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC5")
def test_reject_two_approval_expense_before_any_approval_keeps_empty_approvals(api):
    """AC5: "... When the current approver calls reject with a valid reason, Then the response is
    `200` with `status` `"rejected"` and `approvals` still holding the first approver." Applied
    before any approval (§E4: "the current approver may reject at any point, before or after the
    first approval"; §E3: `approvals` is `[]` until the first approval and kept unchanged when the
    expense is rejected), so `approvals` stays `[]`."""
    e = api.submit_ok(EMP1, amount="1500.00")
    assert e["approvals_required"] == 2
    body = ok(api.reject(e["id"], MGR_ENG, "Not justified"))
    assert body["status"] == "rejected"
    assert body["approvals"] == []
    assert body["current_approver_id"] is None
    assert body["rejection_reason"] == "Not justified"
    assert api.get(e["id"], EMP1).json() == body


@spec
@pytest.mark.ac("AC5")
@pytest.mark.parametrize("raw,json_body", [(None, {"reason": ""}), (b"not json", None)],
                         ids=["empty-reason", "not-json"])
def test_first_approver_reject_with_invalid_reason_is_403_not_422(api, raw, json_body):
    """AC5: "Given a two-approval expense after its first approval, When the first approver calls
    approve or reject, Then the response is `403` `forbidden` with no change ..." (§D6 check order:
    step 5, the caller is not the current approver, precedes step 6, reason validation)."""
    e = api.submit_ok(EMP1, amount="1500.00")
    ok(api.approve(e["id"], MGR_ENG))
    before = api.snapshot(e["id"], EMP1)
    r = api.post_raw(f"/expenses/{e['id']}/reject", MGR_ENG, content=raw, json=json_body)
    api.err(r, 403, "forbidden", None)
    assert_unchanged(api, e["id"], EMP1, before)


@spec
@pytest.mark.ac("AC2")
def test_first_approval_at_converted_limit_boundary(api):
    """AC2: "Given a pending two-approval expense with no approvals whose current approver is within
    limit and has a manager M, When that approver calls approve, Then the response is `200` with
    `status` `"pending"`, `approvals` `[<approver>]` and `current_approver_id` M, and a
    `first_approval` event is appended ..." (`"4629.62"` EUR, exact 4999.9896: at or above the
    1000.00 threshold and within u-mgr-eng's 5000.00 limit)."""
    e = api.submit_ok(EMP1, amount="4629.62", currency="EUR")
    assert e["approvals_required"] == 2
    body = ok(api.approve(e["id"], MGR_ENG))
    assert body["status"] == "pending"
    assert body["approvals"] == [MGR_ENG]
    assert body["current_approver_id"] == VP
    events = api.events(e["id"], EMP1)
    assert len(events) == 2
    assert_event(events[1], seq=2, event="first_approval", actor=MGR_ENG, from_status="pending",
                 to_status="pending", assigned_to=VP)
