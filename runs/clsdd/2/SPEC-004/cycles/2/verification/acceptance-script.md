# Acceptance script — SPEC-004

Setup: start the service on a fresh DB (`python -m app --port <p> --db <new.db> --seed seed/org.json`). Users: E = `u-emp-01`, M1 = `u-mgr-eng` (limit 5000.00), M2 = `u-vp-ops` (limit 20000.00), T = M2's manager (no manager). Send `X-User-Id` on every call.

**AC1**
1. As E, POST /expenses with `1000.00` USD. Expect 201, `approvals_required` 2 and `approvals` `[]`.
2. Repeat with `925.93` EUR. Expect 2.
3. Repeat with `999.99` USD and with `925.92` EUR. Expect 1.
4. GET /expenses/{id} as E and as M1. Expect the same `approvals_required`.

**AC2**
1. As E, submit 1000.00 USD. As M1, POST /expenses/{id}/approve.
2. Expect 200, `pending`, `approvals` `["u-mgr-eng"]`, `current_approver_id` "u-vp-ops".
3. GET /expenses/{id}/audit. Expect a last event `first_approval`, actor M1, assigned_to M2, pending→pending.

**AC3**
1. Continue from AC2. As M2, approve.
2. Expect 200, `approved`, `current_approver_id` null, `approvals` `[M1, M2]`.
3. Audit: last event `approved`, actor M2, assigned_to null.
4. Approve or reject again as M2. Expect 409.

**AC4**
1. As E, submit 6000.00 USD. As M1, approve.
2. Expect 200, `pending`, `approvals` `[]`, current approver M2, and an `escalated` event.
3. As M2, approve. Expect `approvals` `[M2]` and a `first_approval` event.

**AC5**
1. As E, submit 1500.00 USD. M1 approves (first approval).
2. As M1, approve, then reject with `{"reason":"x"}`. Expect 403 `forbidden` each time, and GET and audit unchanged.
3. As M2, reject with `{"reason":"no"}`. Expect 200, `rejected`, `approvals` `[M1]`.

**AC6**
1. As M2, submit 1500.00 USD. The current approver is T.
2. As T, approve. Expect 403 `forbidden`; the expense stays `pending`, `approvals` `[]`, no new audit event.
3. As T, reject with a reason. Expect 200 and `rejected`.

**AC7**
1. As E, submit 999.99 USD. As M1, approve.
2. Expect 200, `approved`, `approvals` `["u-mgr-eng"]`, and an `approved` event.
3. Run `python -m pytest tests/characterization tests/integration`. Expect all green, and `tests/characterization/CHANGED-BY-SPEC-004.md` listing each changed test with its reason. (Currently `tests/integration/test_approvals.py::test_SPEC_002_AC2_approve_within_limit_including_equal` and `::test_SPEC_002_AC3_escalation_chain_and_limits` fail.)
