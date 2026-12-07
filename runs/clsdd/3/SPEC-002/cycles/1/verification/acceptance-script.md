# Acceptance script — SPEC-002

Setup: start the service on a fresh DB with the shipped seed. Use curl with `X-User-Id`. Org (from seed): u-emp-01 → u-mgr-eng (5000.00) → u-vp-ops (20000.00) → u-ceo (100000.00, no manager); u-emp-04 → u-mgr-fin (2500.00) → u-vp-ops; u-emp-06 → u-mgr-zero (limit 0) → u-mgr-eng; u-emp-02 is a peer of u-emp-01.
Submit with `POST /expenses` body `{"amount":"A","currency":"C","category":"other","description":"d"}`.

## AC1
1. As u-emp-01 submit 10.00 USD. Expect 201, `current_approver_id` "u-mgr-eng", `rejection_reason` null.
2. `GET /expenses/{id}/audit` as u-emp-01: event 1 `submitted`, `assigned_to` "u-mgr-eng", `reason` null.
3. `GET /approvals` as u-mgr-eng: 200, contains the expense, ids ascending, only pending ones assigned to them.
4. As u-ceo submit: `current_approver_id` null and event `assigned_to` null.

## AC2
1. u-emp-01 submits 5000.00 USD; u-mgr-eng POSTs `/approve`. Expect 200, `status` approved, `current_approver_id` null.
2. Audit shows `approved` (actor u-mgr-eng, pending→approved, `assigned_to` null).
3. Repeat with 5000.01: expect `pending`, approver u-vp-ops.

## AC3
1. u-emp-01 submits 4629.63 EUR (amount_usd "5000.00"); u-mgr-eng approves → pending, approver u-vp-ops, `escalated` event with `assigned_to` u-vp-ops.
2. Submit 4629.62 EUR; u-mgr-eng approves → approved.
3. u-emp-06 submits 0.01 USD; u-mgr-zero approves → escalated to u-mgr-eng.
4. u-vp-ops submits 100000.01 USD; u-ceo approves → 403 `forbidden`; GET and audit unchanged.

## AC4
1. u-emp-01 submits; u-mgr-eng POSTs `/reject` `{"reason":" too much "}` → 200, rejected, approver null, `rejection_reason` " too much " exactly; audit has `rejected` with that reason.
2. On a new pending expense send reasons `{}`, `""`, `"   "`, null, 5, a 501-char string → each 422 `validation_error`, field "reason". Send an empty body, `not json`, `[]` → 422, field null. Confirm GET and audit unchanged. A 500-char reason succeeds.

## AC5
1. Pending expense of u-emp-01: u-emp-01 approve and reject → 403 `forbidden`, field null (also on approved and rejected ones).
2. u-vp-ops and u-ceo approve/reject before it reaches them → 403.
3. After u-mgr-eng escalates, u-mgr-eng approve/reject again → 403. No change each time.

## AC6
1. u-emp-01, u-mgr-eng, u-vp-ops, u-ceo GET `/expenses/{id}` and `/audit` of u-emp-01's expense → 200.
2. u-emp-02, u-mgr-fin, u-emp-04 on read, audit, approve, reject → 404 `not_found`; nothing changes.
3. u-emp-01 GETs a u-mgr-eng expense → 404. `GET /expenses` as u-mgr-eng lists only their own submissions.

## AC7
1. Approve an expense, then u-mgr-eng and u-vp-ops approve and reject it → 409 `invalid_state`; same for a rejected one. Nothing changes.
2. The submitter acting on a final expense → 403 (not 409).
