# Appendix C — Acceptance Criteria Checklist (SPEC-002)

## C.1 Quality Bar (Every Criterion Must Pass All 6)
- [x] **Observable:** Describes behaviour someone can see, measure, or query.
- [x] **Pass/fail:** A reviewer can mark pass or fail without guesswork.
- [x] **Single behaviour:** Tests one thing (split compound "and" criteria).
- [x] **No solution language:** States *what* must be true, not *how* to implement it.
- [x] **No vague qualifiers:** No unquantified "fast", "easy", "secure", or "robust".
- [x] **Includes failure case:** Specifies behaviour on invalid input, expiry, or failure.

## C.2 Per-Criterion Record

Criterion IDs are `AC1…`; tests tag them as `SPEC-002-AC1` (e.g. in a test name, docstring or comment). "§D" refers to `contracts/SPEC-002-delta.md`. "Within limit" is defined in §D1: exact USD amount ≤ the user's `approval_limit_usd`. "No change" means a later `GET /expenses/{id}` and `GET /expenses/{id}/audit` return what they returned before the request.

| Criterion ID \* | Criterion Statement (Given / When / Then) \* | Criterion Type \* | Testable? (Y/N) \* | Test(s) Covering It \* | Verified Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `AC1` | Given a submitter whose seed `manager_id` is M, When they submit an expense, Then the `201` Expense has `current_approver_id` M and `rejection_reason` `null`, its `submitted` event has `assigned_to` M and `reason` `null`, and M's `GET /approvals` returns `200` `{"items": [...]}` with exactly the pending expenses whose current approver is M, ascending by `id`; Given a submitter with no manager, Then `current_approver_id` is `null` and `assigned_to` is `null`. | `Deterministic` | `Y` | `See TP-SPEC-002` | `Pending` |
| `AC2` | Given a pending expense whose current approver is within limit (including exact USD amount equal to the limit), When that approver calls `POST /expenses/{id}/approve`, Then the response is `200` with `status` `"approved"` and `current_approver_id` `null`, and an `approved` event is appended (`actor_id` the approver, `from_status` `"pending"`, `to_status` `"approved"`, `assigned_to` `null`). | `Deterministic` | `Y` | `See TP-SPEC-002` | `Pending` |
| `AC3` | Given a pending expense whose current approver is not within limit (including a limit of `"0"`, and an amount whose displayed `amount_usd` equals the limit while the exact amount exceeds it), When that approver calls approve, Then if they have a manager the response is `200` with `status` `"pending"` and `current_approver_id` their manager and an `escalated` event is appended (`actor_id` the approver, `assigned_to` their manager); if they have no manager the response is `403` `forbidden` with no change. | `Deterministic` | `Y` | `See TP-SPEC-002` | `Pending` |
| `AC4` | Given a pending expense, When its current approver calls `POST /expenses/{id}/reject` with a valid `reason`, Then the response is `200` with `status` `"rejected"`, `current_approver_id` `null` and `rejection_reason` equal to the reason sent, and a `rejected` event with that `reason` is appended; When the reason is missing or invalid (§D6), Then the response is `422` `validation_error` with `field` `"reason"` (`null` for a body that is not a JSON object) and no change. | `Deterministic` | `Y` | `See TP-SPEC-002` | `Pending` |
| `AC5` | Given a pending expense, When approve or reject is called by its submitter, or by a user in the submitter's management chain who is not the current approver (e.g. a manager who already escalated it, or a higher manager it has not reached), or by a user who can see it, on an expense whose `current_approver_id` is `null`, Then the response is `403` with `error.code` `"forbidden"` and `field` `null`, with no change. | `Deterministic` | `Y` | `See TP-SPEC-002` | `Pending` |
| `AC6` | Given an expense, When `GET /expenses/{id}` or `GET /expenses/{id}/audit` is called by its submitter or by any user in the submitter's management chain, Then the response is `200`; When any of those two reads, approve or reject is called by any other seeded user, Then the response is `404` `not_found` with no change; and `GET /expenses` still lists only the caller's own submissions. | `Deterministic` | `Y` | `See TP-SPEC-002` | `Pending` |
| `AC7` | Given an expense whose status is `"approved"` or `"rejected"`, When any user who can see it, other than its submitter, calls approve or reject (including the user who finalised it), Then the response is `409` with `error.code` `"invalid_state"`, with no change. | `Deterministic` | `Y` | `See TP-SPEC-002` | `Pending` |
