# Acceptance script — SPEC-002

Setup: start the service on a fresh DB with the shipped seed. Use curl with header `X-User-Id`. Users: submitter S (e.g. u-emp-01), manager M1 (limit 5000.00), M2 (M1's manager), TOP (no manager), P (peer outside chain, e.g. u-emp-02).

**AC1**
1. POST /expenses as S (`{"amount":"10.00","currency":"USD","category":"travel","description":"x"}`). Expect 201, `current_approver_id`=M1, `rejection_reason` null.
2. GET /expenses/{id}/audit as S: event 1 `submitted`, `assigned_to` M1, `reason` null.
3. GET /approvals as M1: 200, contains it, ids ascending; as M2: not contained.
4. POST /expenses as TOP: `current_approver_id` null, `assigned_to` null.

**AC2**
1. S submits 5000.00 USD. M1 POST /approve. Expect 200, status approved, `current_approver_id` null.
2. Audit: last event `approved`, actor M1, pending→approved, `assigned_to` null.

**AC3**
1. S submits 5000.01 USD; M1 approves → 200, pending, approver M2, event `escalated` (assigned_to M2).
2. S submits 4629.63 EUR (displayed 5000.00); M1 approves → escalates. Submit 4629.62 EUR → approved.
3. S submits 999999999.99 GBP; M1, then M2 approve (escalate); TOP approve → 403 `forbidden`; GET expense/audit unchanged.
4. If an approver with limit "0" exists, approve → escalates.

**AC4**
1. New expense; M1 POST /reject with `{"reason":"too high"}` → 200 rejected, approver null, `rejection_reason` "too high"; audit last event `rejected` with reason.
2. On another expense send `{}`, `{"reason":""}`, `{"reason":"   "}`, `{"reason":null}`, 501-char reason, `{"reason":5}` → each 422 `field` "reason". Send empty body, `junk`, `[]` → 422 `field` null. Expense unchanged.
3. A 500-char reason with surrounding spaces is accepted and returned verbatim.

**AC5**
1. S approves and rejects own expense (pending, approved, rejected) → 403 `forbidden`, field null.
2. After M1 escalates, M1 approve/reject again → 403; TOP (not yet reached) approve/reject → 403.
3. Expense by TOP (no approver): TOP approve/reject → 403.

**AC6**
1. S, M1, M2, TOP GET /expenses/{id} and /audit → 200.
2. P GET, audit, approve, reject → 404 `not_found`; nothing changes.
3. M1 submits an expense; S (subordinate) GET/approve → 404.
4. GET /expenses as M1 lists only M1's own submissions.

**AC7**
1. Take an approved and a rejected expense. As M1, M2, TOP (visible users) approve and reject → 409 `invalid_state`; state unchanged.
2. Submitter → 403; peer P → 404.
