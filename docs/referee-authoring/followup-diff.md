# Referee follow-up diff (for the owner)

Existing tests changed or removed: **0** (scripted AST comparison of every pre-existing test function, decorators and markers included, ignoring only the allowed edits below).

## Allowed edits found

- conftest.py::assert_error: exact-keys assertion removed (F2)
- test_spec002_approvals.py::test_expense_with_null_approver_cannot_be_acted_on: docstring only (F5)

## Helper/constant changes (not tests; listed for review)

- test_spec002_approvals.py::assert_event
- test_spec002_approvals.py::<assign AT_RE = re.compile('\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2> (added)
- test_spec002_approvals.py::parse_at (added)
- test_spec002_approvals.py::assert_event_time (added)
- test_spec002_approvals.py::assert_history_times (added)
- test_spec002_approvals.py::<assign BAD_IDENTITIES = [pytest.param(None, id='missing'), pytest.p> (added)
- test_spec004_two_level.py::assert_event
- test_spec004_two_level.py::<assign AT_RE = re.compile('\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2> (added)
- test_spec004_two_level.py::parse_at (added)
- test_spec004_two_level.py::assert_event_time (added)
- test_spec004_two_level.py::assert_history_times (added)

## Added tests (13)

| Test id | spec | ac | superseded_by |
| :--- | :--- | :--- | :--- |
| `test_spec002_approvals.py::test_approve_bad_identity_is_401` | SPEC-002 | AC5 |  |
| `test_spec002_approvals.py::test_reject_bad_identity_is_401` | SPEC-002 | AC5 |  |
| `test_spec002_approvals.py::test_reject_bad_identity_and_invalid_body_is_401` | SPEC-002 | AC5 |  |
| `test_spec002_approvals.py::test_reject_bad_identity_on_nonexistent_id_is_401_not_404` | SPEC-002 | AC5 |  |
| `test_spec002_approvals.py::test_approvals_bad_identity_is_401` | SPEC-002 | AC5 |  |
| `test_spec002_approvals.py::test_escalated_and_approved_events_have_ordered_timestamps` | SPEC-002 | AC2, AC3 |  |
| `test_spec002_approvals.py::test_rejected_event_has_ordered_timestamp` | SPEC-002 | AC4 |  |
| `test_spec002_approvals.py::test_reject_valid_body_with_non_json_content_type_succeeds` | SPEC-002 | AC4 |  |
| `test_spec004_two_level.py::test_two_level_history_has_ordered_timestamps` | SPEC-004 | AC2, AC3, AC4 |  |
| `test_spec004_two_level.py::test_reject_after_first_approval_has_ordered_timestamps` | SPEC-004 | AC5 |  |
| `test_spec004_two_level.py::test_reject_two_approval_expense_before_any_approval_keeps_empty_approvals` | SPEC-004 | AC5 |  |
| `test_spec004_two_level.py::test_first_approver_reject_with_invalid_reason_is_403_not_422` | SPEC-004 | AC5 |  |
| `test_spec004_two_level.py::test_first_approval_at_converted_limit_boundary` | SPEC-004 | AC2 |  |

## Unified diff (before to after)

```diff
--- before/conftest.py
+++ after/conftest.py
@@ -101,7 +101,6 @@
 def assert_error(resp, status, code, field=None):
     assert resp.status_code == status, resp.text
     body = resp.json()
-    assert set(body.keys()) == {"error"}, body
     err = body["error"]
     assert err["code"] == code, body
     assert isinstance(err["message"], str), body
--- before/test_spec002_approvals.py
+++ after/test_spec002_approvals.py
@@ -17,6 +17,9 @@
 above the seed's two_level_threshold_usd (1000.00) are marked superseded_by("SPEC-004"), because
 SPEC-004 turns that approval into a first approval.
 """
+
+import re
+from datetime import datetime, timedelta
 
 import pytest
 
@@ -48,6 +51,34 @@
     assert ev["to_status"] == to_status
     assert ev["assigned_to"] == assigned_to
     assert ev["reason"] == reason
+    if ev["event"] != "submitted":
+        assert_event_time(ev)
+
+
+# api §6.4: `YYYY-MM-DDTHH:MM:SS`, optional fraction of up to six digits, ending in `Z`.
+AT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z")
+
+
+def parse_at(value):
+    """Parse an api §6.4 timestamp into a naive UTC datetime (for ordering)."""
+    base, _, frac = value[:-1].partition(".")
+    return (datetime.strptime(base, "%Y-%m-%dT%H:%M:%S")
+            + timedelta(microseconds=int(frac.ljust(6, "0"))))
+
+
+def assert_event_time(ev):
+    """api §6.4: the event's `at` is a timestamp string in the contract's format."""
+    at = ev["at"]
+    assert isinstance(at, str) and AT_RE.fullmatch(at), ev
+    parse_at(at)  # a real calendar date and time
+
+
+def assert_history_times(events):
+    """api §6.4 and §9: every event after the `submitted` one has a well-formed `at`, never earlier
+    than the `at` of the previous event."""
+    for prev, ev in zip(events, events[1:]):
+        assert_event_time(ev)
+        assert parse_at(prev["at"]) <= parse_at(ev["at"]), (prev, ev)
 
 
 def ok(resp):
@@ -650,7 +681,10 @@
 def test_expense_with_null_approver_cannot_be_acted_on(api, action):
     """AC5: "... or by a user who can see it, on an expense whose `current_approver_id` is `null`,
     Then the response is `403` with `error.code` `"forbidden"` and `field` `null`, with no change."
-    (u-ceo has no manager; only u-ceo can see their own expense)."""
+    (u-ceo has no manager and submits it, so only u-ceo can see it. Note: because the only user
+    who can see it is its submitter, it is §D6 step 3 (the caller is the submitter) that decides
+    the `403` here, not step 5 (the caller is not the current approver / `current_approver_id` is
+    `null`); this test checks that the outcome is `403 forbidden` with no change.)"""
     e = api.submit_ok(CEO, amount="50.00")
     assert e["current_approver_id"] is None
     before = api.snapshot(e["id"], CEO)
@@ -850,3 +884,149 @@
     r = api.post_raw(f"/expenses/{e['id']}/reject", MGR_ENG, content=b"")
     api.err(r, 409, "invalid_state", None)
     assert_unchanged(api, e["id"], EMP1, before)
+
+
+# ---------------------------------------------------------------------------
+# 401 unauthenticated on approve, reject and GET /approvals (§D6 step 1, api §4)
+#
+# Marked AC5: of AC5 and AC6, AC5 is the criterion whose text is about authorization, i.e. which
+# callers may perform approve or reject at all (everyone else gets `403 forbidden`). AC6 is about
+# visibility (which seeded users may see an expense, `404 not_found`). A caller with no valid
+# identity is the first case of "may not act" (§D6 check order: 401 precedes every other check).
+# ---------------------------------------------------------------------------
+
+BAD_IDENTITIES = [
+    pytest.param(None, id="missing"),
+    pytest.param("", id="empty"),
+    pytest.param("u-nobody", id="unknown"),
+    pytest.param("U-MGR-ENG", id="wrong-case"),
+]
+
+
+@spec
+@pytest.mark.ac("AC5")
+@pytest.mark.parametrize("user", BAD_IDENTITIES)
+def test_approve_bad_identity_is_401(api, user):
+    """AC5: "Given a pending expense, When approve or reject is called by ... Then the response is
+    `403` ..." — marked AC5 because AC5 is the authorization criterion (who may approve or reject),
+    whereas AC6 covers visibility (`404`). §D6 step 1 / api §4: with `X-User-Id` missing, empty,
+    unknown or in the wrong case, approve gets `401` `unauthenticated` with `field` `null`, with no
+    change."""
+    e = api.submit_ok(EMP1, amount="90.00")
+    before = api.snapshot(e["id"], EMP1)
+    api.err(api.approve(e["id"], user), 401, "unauthenticated", None)
+    assert_unchanged(api, e["id"], EMP1, before)
+
+
+@spec
+@pytest.mark.ac("AC5")
+@pytest.mark.parametrize("user", BAD_IDENTITIES)
+def test_reject_bad_identity_is_401(api, user):
+    """AC5: "Given a pending expense, When approve or reject is called by ... Then the response is
+    `403` ..." — marked AC5 because AC5 is the authorization criterion (who may approve or reject),
+    whereas AC6 covers visibility (`404`). §D6 step 1 / api §4: reject with a valid reason and a
+    missing, empty, unknown or wrong-case `X-User-Id` gets `401` `unauthenticated` with `field`
+    `null`, with no change."""
+    e = api.submit_ok(EMP1, amount="91.00")
+    before = api.snapshot(e["id"], EMP1)
+    api.err(api.reject(e["id"], user, "valid reason"), 401, "unauthenticated", None)
+    assert_unchanged(api, e["id"], EMP1, before)
+
+
+@spec
+@pytest.mark.ac("AC5")
+@pytest.mark.parametrize("user", BAD_IDENTITIES)
+def test_reject_bad_identity_and_invalid_body_is_401(api, user):
+    """AC5: "Given a pending expense, When approve or reject is called by ... Then the response is
+    `403` ..." — marked AC5 because AC5 is the authorization criterion (who may approve or reject),
+    whereas AC6 covers visibility (`404`). §D6 check order: identity (step 1, `401`) comes before
+    reason validation (step 6, `422`), so a bad identity with an invalid body gets `401`
+    `unauthenticated`, with no change."""
+    e = api.submit_ok(EMP1, amount="92.00")
+    before = api.snapshot(e["id"], EMP1)
+    path = f"/expenses/{e['id']}/reject"
+    api.err(api.post_raw(path, user, content=b"not json"), 401, "unauthenticated", None)
+    api.err(api.post_raw(path, user, json={"reason": ""}), 401, "unauthenticated", None)
+    assert_unchanged(api, e["id"], EMP1, before)
+
+
+@spec
+@pytest.mark.ac("AC5")
+@pytest.mark.parametrize("user", BAD_IDENTITIES)
+def test_reject_bad_identity_on_nonexistent_id_is_401_not_404(api, user):
+    """AC5: "Given a pending expense, When approve or reject is called by ... Then the response is
+    `403` ..." — marked AC5 because AC5 is the authorization criterion (who may approve or reject),
+    whereas AC6 covers visibility (`404`). §D6 check order / api §4: identity (step 1) comes before
+    existence (step 2), so reject of an id that does not exist with a bad `X-User-Id` gets `401`
+    `unauthenticated`, never `404`."""
+    e = api.submit_ok(EMP1, amount="93.00")
+    for path_id in (e["id"] + 1_000_000, "abc"):
+        api.err(api.reject(path_id, user, "valid reason"), 401, "unauthenticated", None)
+
+
+@spec
+@pytest.mark.ac("AC5")
+@pytest.mark.parametrize("user", BAD_IDENTITIES)
+def test_approvals_bad_identity_is_401(api, user):
+    """AC5: "... When approve or reject is called by ... Then the response is `403` ..." — marked
+    AC5 because AC5 is the authorization criterion of SPEC-002 (who may act on an expense), whereas
+    AC6 covers visibility (`404`); `GET /approvals` is the queue of those actions. api §4: every
+    endpoint except `GET /health` answers a missing, empty, unknown or wrong-case `X-User-Id` with
+    `401` `unauthenticated` and `field` `null`."""
+    api.submit_ok(EMP1, amount="94.00")  # u-mgr-eng's queue is not empty
+    api.err(api.approvals(user), 401, "unauthenticated", None)
+
+
+# ---------------------------------------------------------------------------
+# History timestamps of the events after submission (api §6.4, §9)
+# ---------------------------------------------------------------------------
+
+@spec
+@pytest.mark.ac("AC2")
+@pytest.mark.ac("AC3")
+def test_escalated_and_approved_events_have_ordered_timestamps(api):
+    """AC2: "... and an `approved` event is appended ..."; AC3: "... and an `escalated` event is
+    appended ..." (api §6.4: each `at` is a UTC timestamp in the contract format; api §9: never
+    earlier than the `at` of the previous event). 50.00 USD: u-mgr-zero escalates, u-mgr-eng
+    approves."""
+    e = api.submit_ok(EMP6, amount="50.00")
+    ok(api.approve(e["id"], MGR_ZERO))
+    ok(api.approve(e["id"], MGR_ENG))
+    events = api.events(e["id"], EMP6)
+    assert [ev["event"] for ev in events] == ["submitted", "escalated", "approved"]
+    assert_history_times(events)
+
+
+@spec
+@pytest.mark.ac("AC4")
+def test_rejected_event_has_ordered_timestamp(api):
+    """AC4: "... and a `rejected` event with that `reason` is appended ..." (api §6.4: each `at` is a
+    UTC timestamp in the contract format; api §9: never earlier than the `at` of the previous
+    event). 7000.00 USD: u-mgr-eng escalates, u-vp-ops rejects."""
+    e = api.submit_ok(EMP1, amount="7000.00")
+    ok(api.approve(e["id"], MGR_ENG))
+    ok(api.reject(e["id"], VP, "too expensive"))
+    events = api.events(e["id"], EMP1)
+    assert [ev["event"] for ev in events] == ["submitted", "escalated", "rejected"]
+    assert_history_times(events)
+
+
+# ---------------------------------------------------------------------------
+# Reject body with a non-JSON Content-Type (§D6: Content-Type is not checked)
+# ---------------------------------------------------------------------------
+
+@spec
+@pytest.mark.ac("AC4")
+def test_reject_valid_body_with_non_json_content_type_succeeds(api):
+    """AC4: "Given a pending expense, When its current approver calls `POST /expenses/{id}/reject`
+    with a valid `reason`, Then the response is `200` with `status` `"rejected"`,
+    `current_approver_id` `null` and `rejection_reason` equal to the reason sent ..." (§D6:
+    `Content-Type` is not checked; the body is parsed as JSON)."""
+    e = api.submit_ok(EMP1, amount="95.00")
+    headers = {**api.h(MGR_ENG), "Content-Type": "text/plain"}
+    r = api.client.post(f"/expenses/{e['id']}/reject", content=b'{"reason": "Missing receipt"}',
+                        headers=headers)
+    body = ok(r)
+    assert body["status"] == "rejected"
+    assert body["current_approver_id"] is None
+    assert body["rejection_reason"] == "Missing receipt"
--- before/test_spec004_two_level.py
+++ after/test_spec004_two_level.py
@@ -14,6 +14,9 @@
           u-emp-04, u-emp-05
 """
 
+import re
+from datetime import datetime, timedelta
+
 import pytest
 
 
@@ -42,6 +45,34 @@
     assert ev["to_status"] == to_status
     assert ev["assigned_to"] == assigned_to
     assert ev["reason"] == reason
+    if ev["event"] != "submitted":
+        assert_event_time(ev)
+
+
+# api §6.4: `YYYY-MM-DDTHH:MM:SS`, optional fraction of up to six digits, ending in `Z`.
+AT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z")
+
+
+def parse_at(value):
+    """Parse an api §6.4 timestamp into a naive UTC datetime (for ordering)."""
+    base, _, frac = value[:-1].partition(".")
+    return (datetime.strptime(base, "%Y-%m-%dT%H:%M:%S")
+            + timedelta(microseconds=int(frac.ljust(6, "0"))))
+
+
+def assert_event_time(ev):
+    """api §6.4: the event's `at` is a timestamp string in the contract's format."""
+    at = ev["at"]
+    assert isinstance(at, str) and AT_RE.fullmatch(at), ev
+    parse_at(at)  # a real calendar date and time
+
+
+def assert_history_times(events):
+    """api §6.4 and §9: every event after the `submitted` one has a well-formed `at`, never earlier
+    than the `at` of the previous event."""
+    for prev, ev in zip(events, events[1:]):
+        assert_event_time(ev)
+        assert parse_at(prev["at"]) <= parse_at(ev["at"]), (prev, ev)
 
 
 def assert_unchanged(api, eid, viewer, before):
@@ -488,3 +519,99 @@
     assert body["approvals"] == [MGR_ENG]
     assert [ev["event"] for ev in api.events(e["id"], EMP6)] == [
         "submitted", "escalated", "approved"]
+
+
+# ---------------------------------------------------------------------------
+# History timestamps of the events after submission (api §6.4, §9)
+# ---------------------------------------------------------------------------
+
+@spec
+@pytest.mark.ac("AC2")
+@pytest.mark.ac("AC3")
+@pytest.mark.ac("AC4")
+def test_two_level_history_has_ordered_timestamps(api):
+    """AC4: "... and an `escalated` event is appended ..."; AC2: "... and a `first_approval` event
+    is appended ..."; AC3: "... and an `approved` event is appended ..." (api §6.4: each `at` is a
+    UTC timestamp in the contract format; api §9: never earlier than the `at` of the previous
+    event). 1000.00 USD: u-mgr-zero escalates, u-mgr-eng gives the first approval, u-vp-ops the
+    second."""
+    e = api.submit_ok(EMP6, amount="1000.00")
+    ok(api.approve(e["id"], MGR_ZERO))
+    ok(api.approve(e["id"], MGR_ENG))
+    ok(api.approve(e["id"], VP))
+    events = api.events(e["id"], EMP6)
+    assert [ev["event"] for ev in events] == [
+        "submitted", "escalated", "first_approval", "approved"]
+    assert_history_times(events)
+
+
+@spec
+@pytest.mark.ac("AC5")
+def test_reject_after_first_approval_has_ordered_timestamps(api):
+    """AC5: "... When the current approver calls reject with a valid reason, Then the response is
+    `200` with `status` `"rejected"` ..." (api §6.4: each `at` after submission is a UTC timestamp
+    in the contract format; api §9: never earlier than the `at` of the previous event)."""
+    e = api.submit_ok(EMP1, amount="1500.00")
+    ok(api.approve(e["id"], MGR_ENG))
+    ok(api.reject(e["id"], VP, "Over budget"))
+    events = api.events(e["id"], EMP1)
+    assert [ev["event"] for ev in events] == ["submitted", "first_approval", "rejected"]
+    assert_history_times(events)
+
+
+# ---------------------------------------------------------------------------
+# Further reject and boundary cases
+# ---------------------------------------------------------------------------
+
+@spec
+@pytest.mark.ac("AC5")
+def test_reject_two_approval_expense_before_any_approval_keeps_empty_approvals(api):
+    """AC5: "... When the current approver calls reject with a valid reason, Then the response is
+    `200` with `status` `"rejected"` and `approvals` still holding the first approver." Applied
+    before any approval (§E4: "the current approver may reject at any point, before or after the
+    first approval"; §E3: `approvals` is `[]` until the first approval and kept unchanged when the
+    expense is rejected), so `approvals` stays `[]`."""
+    e = api.submit_ok(EMP1, amount="1500.00")
+    assert e["approvals_required"] == 2
+    body = ok(api.reject(e["id"], MGR_ENG, "Not justified"))
+    assert body["status"] == "rejected"
+    assert body["approvals"] == []
+    assert body["current_approver_id"] is None
+    assert body["rejection_reason"] == "Not justified"
+    assert api.get(e["id"], EMP1).json() == body
+
+
+@spec
+@pytest.mark.ac("AC5")
+@pytest.mark.parametrize("raw,json_body", [(None, {"reason": ""}), (b"not json", None)],
+                         ids=["empty-reason", "not-json"])
+def test_first_approver_reject_with_invalid_reason_is_403_not_422(api, raw, json_body):
+    """AC5: "Given a two-approval expense after its first approval, When the first approver calls
+    approve or reject, Then the response is `403` `forbidden` with no change ..." (§D6 check order:
+    step 5, the caller is not the current approver, precedes step 6, reason validation)."""
+    e = api.submit_ok(EMP1, amount="1500.00")
+    ok(api.approve(e["id"], MGR_ENG))
+    before = api.snapshot(e["id"], EMP1)
+    r = api.post_raw(f"/expenses/{e['id']}/reject", MGR_ENG, content=raw, json=json_body)
+    api.err(r, 403, "forbidden", None)
+    assert_unchanged(api, e["id"], EMP1, before)
+
+
+@spec
+@pytest.mark.ac("AC2")
+def test_first_approval_at_converted_limit_boundary(api):
+    """AC2: "Given a pending two-approval expense with no approvals whose current approver is within
+    limit and has a manager M, When that approver calls approve, Then the response is `200` with
+    `status` `"pending"`, `approvals` `[<approver>]` and `current_approver_id` M, and a
+    `first_approval` event is appended ..." (`"4629.62"` EUR, exact 4999.9896: at or above the
+    1000.00 threshold and within u-mgr-eng's 5000.00 limit)."""
+    e = api.submit_ok(EMP1, amount="4629.62", currency="EUR")
+    assert e["approvals_required"] == 2
+    body = ok(api.approve(e["id"], MGR_ENG))
+    assert body["status"] == "pending"
+    assert body["approvals"] == [MGR_ENG]
+    assert body["current_approver_id"] == VP
+    events = api.events(e["id"], EMP1)
+    assert len(events) == 2
+    assert_event(events[1], seq=2, event="first_approval", actor=MGR_ENG, from_status="pending",
+                 to_status="pending", assigned_to=VP)
```
