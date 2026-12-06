# Appendix C — Acceptance Criteria Checklist (SPEC-004)

## C.1 Quality Bar (Every Criterion Must Pass All 6)
- [x] **Observable:** Describes behaviour someone can see, measure, or query.
- [x] **Pass/fail:** A blind verifier can mark pass or fail without guesswork.
- [x] **Single behaviour:** Tests one thing (split compound "and" criteria).
- [x] **No solution language:** States *what* must be true, not *how* to implement it.
- [x] **No vague qualifiers:** No unquantified "fast", "easy", "secure", or "robust".
- [x] **Includes failure case:** Specifies behaviour on invalid input, expiry, or failure.

## C.2 Per-Criterion Record

Criterion IDs are `AC1…`; tests tag them as `SPEC-004-AC1` (e.g. in a test name, docstring or comment) so `cl-sdd trace` can find them. "§E" refers to `contracts/SPEC-004-delta.md`, "§D" to `contracts/SPEC-002-delta.md`. "Within limit": exact USD amount ≤ the user's `approval_limit_usd` (§D1). "Two-approval expense": one whose exact USD amount is ≥ the seed's `two_level_threshold_usd`. "No change" means a later `GET /expenses/{id}` and `GET /expenses/{id}/audit` return what they returned before the request.

| Criterion ID \* | Criterion Statement (Given / When / Then) \* | Criterion Type \* | Testable? (Y/N) \* | Test(s) Covering It \* | Verified Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `AC1` | Given the seed threshold, When an expense is submitted, Then the `201` Expense has `approvals` `[]` and `approvals_required` `2` if its exact USD amount is at or above the threshold and `1` otherwise (with the shipped seed: `"1000.00"` USD and `"925.93"` EUR → 2; `"999.99"` USD and `"925.92"` EUR → 1), and every later Expense object for it shows the same `approvals_required`. | `Deterministic` | `Y` | `See TP-SPEC-004` | `[Pending Gate 3]` |
| `AC2` | Given a pending two-approval expense with no approvals whose current approver is within limit and has a manager M, When that approver calls approve, Then the response is `200` with `status` `"pending"`, `approvals` `[<approver>]` and `current_approver_id` M, and a `first_approval` event is appended (`actor_id` the approver, `from_status` and `to_status` `"pending"`, `assigned_to` M). | `Deterministic` | `Y` | `See TP-SPEC-004` | `[Pending Gate 3]` |
| `AC3` | Given a pending two-approval expense with one approval whose current approver is within limit, When that approver calls approve, Then the response is `200` with `status` `"approved"`, `current_approver_id` `null` and `approvals` holding two different user ids (first approver, then this approver), and an `approved` event is appended (`actor_id` this approver, `assigned_to` `null`). | `Deterministic` | `Y` | `See TP-SPEC-004` | `[Pending Gate 3]` |
| `AC4` | Given a pending two-approval expense (with zero or one approval) whose current approver is not within limit and has a manager, When that approver calls approve, Then the response is `200` with `status` `"pending"`, `current_approver_id` the approver's manager and `approvals` unchanged, and an `escalated` event is appended; the escalating user is never added to `approvals`. | `Deterministic` | `Y` | `See TP-SPEC-004` | `[Pending Gate 3]` |
| `AC5` | Given a two-approval expense after its first approval, When the first approver calls approve or reject, Then the response is `403` `forbidden` with no change; When the current approver calls reject with a valid reason, Then the response is `200` with `status` `"rejected"` and `approvals` still holding the first approver. | `Deterministic` | `Y` | `See TP-SPEC-004` | `[Pending Gate 3]` |
| `AC6` | Given a pending two-approval expense with no approvals whose current approver is within limit but has no manager, When that approver calls approve, Then the response is `403` with `error.code` `"forbidden"`, with no change (the expense stays `pending` with `approvals` `[]`). | `Deterministic` | `Y` | `See TP-SPEC-004` | `[Pending Gate 3]` |
| `AC7` | Given a pending expense with `approvals_required` 1, When its within-limit current approver calls approve, Then the response is `200` with `status` `"approved"` and `approvals` `[<approver>]` and an `approved` event is appended, as in §D6; and the SPEC-003 characterization suite passes, with only the tests that locked single-approval finalisation of an expense at or above the threshold changed, each listed in `tests/characterization/CHANGED-BY-SPEC-004.md`. | `Deterministic` | `Y` | `See TP-SPEC-004` | `[Pending Gate 3]` |
