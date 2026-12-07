# Acceptance script — SPEC-004

Setup: fresh DB, `python -m app --port P --db new.db --seed seed/org.json`. Users: u-emp-01 -> u-mgr-eng (limit 5000) -> u-vp-ops -> u-ceo (no manager); u-emp-05 -> u-mgr-fin (limit 2500). Send header `X-User-Id`.

1. AC1: As u-emp-01 POST /expenses for 1000.00 USD and 925.93 EUR. Expect 201, approvals_required 2, approvals []. Repeat with 999.99 USD and 925.92 EUR; expect approvals_required 1. GET each; values unchanged.
2. AC2: On the 1000.00 USD expense, u-mgr-eng POSTs /approve. Expect 200, status pending, approvals ["u-mgr-eng"], current_approver_id "u-vp-ops". GET /audit: last event first_approval, actor u-mgr-eng, assigned_to u-vp-ops, pending -> pending.
3. AC3: u-vp-ops POSTs /approve. Expect 200, approved, current_approver_id null, approvals ["u-mgr-eng","u-vp-ops"]; audit last event approved, actor u-vp-ops, assigned_to null.
4. AC4: As u-emp-05 submit 3000.00 USD. u-mgr-fin approves: expect pending, current u-vp-ops, approvals [], event escalated. u-mgr-fin approves again: 403.
5. AC5: u-emp-01 submits 1500.00 USD; u-mgr-eng approves. Record GET expense and audit. u-mgr-eng approve and reject: both 403 forbidden, GET results unchanged. u-vp-ops rejects with reason "no": 200, rejected, approvals ["u-mgr-eng"].
6. AC6: As u-vp-ops submit 1500.00 USD (approver u-ceo). u-ceo approves: 403 forbidden; expense still pending, approvals [], audit unchanged.
7. AC7: u-emp-01 submits 999.99 USD; u-mgr-eng approves: 200 approved, approvals ["u-mgr-eng"], event approved. Then run `python -m pytest tests/characterization` and confirm it passes and that `tests/characterization/CHANGED-BY-SPEC-004.md` lists each changed test with a reason. Run `python -m pytest tests/integration` and confirm no failures (currently test_SPEC_002_AC2 and AC3 fail).
