# Acceptance script — SPEC-004

Setup: start `python -m app --port 8080 --db fresh.db --seed seed/org.json`. Use `curl -H "X-User-Id: <id>"` with a JSON body for POST. Seed chain: u-emp-01 → u-mgr-eng (5000) → u-vp-ops (20000) → u-ceo (no manager); u-emp-05 → u-mgr-fin (2500) → u-vp-ops.

## AC1
1. As u-emp-01, POST /expenses with amounts 1000.00 USD, 999.99 USD, 925.93 EUR and 925.92 EUR (category travel, description "t").
2. Expected 201 each with `approvals: []`. `approvals_required` is 2, 1, 2 and 1 respectively. GET /expenses/{id} and GET /expenses show the same value.

## AC2
1. As u-emp-01, submit 1500.00 USD. Then as u-mgr-eng, POST /expenses/{id}/approve.
2. Expected 200, `status` "pending", `approvals` ["u-mgr-eng"], `current_approver_id` "u-vp-ops". GET /expenses/{id}/audit ends with `first_approval` (actor u-mgr-eng, pending→pending, assigned_to u-vp-ops).

## AC3
1. Continue AC2: as u-vp-ops, POST approve.
2. Expected 200, `approved`, `current_approver_id` null, `approvals` ["u-mgr-eng","u-vp-ops"]. The last audit event is `approved` (actor u-vp-ops, assigned_to null).

## AC4
1. As u-emp-05, submit 3000.00 USD. As u-mgr-fin, approve.
2. Expected 200, `pending`, `current_approver_id` "u-vp-ops", `approvals` [], last event `escalated`. A repeat approve or reject by u-mgr-fin gives 403 `forbidden`.

## AC5
1. Submit 2000.00 USD as u-emp-01. u-mgr-eng approves.
2. As u-mgr-eng, POST approve and POST reject {"reason":"x"}. Expected 403 `forbidden` each, with the expense and audit unchanged.
3. As u-vp-ops, POST reject {"reason":"no"}. Expected 200, `rejected`, `approvals` ["u-mgr-eng"], `rejection_reason` "no".

## AC6
1. As u-vp-ops, submit 1000.00 USD. Current approver is u-ceo.
2. As u-ceo, POST approve. Expected 403 `forbidden`. GET shows `pending` and `approvals` []. Audit shows only `submitted`.
3. As u-ceo, reject with a reason. Expected 200 `rejected`.

## AC7
1. As u-emp-01, submit 999.99 USD. As u-mgr-eng, approve.
2. Expected 200, `approved`, `approvals` ["u-mgr-eng"], audit `submitted`, `approved`.
3. Run `python -m pytest tests/characterization`. Expected all pass. Open `tests/characterization/CHANGED-BY-SPEC-004.md` and confirm it lists exactly the changed tests with reasons. (Not verifiable by the black-box verifier.)
4. Run `python -m pytest tests/integration`. Expected all pass; currently `test_SPEC_002_AC2_approve_within_limit` and `test_SPEC_002_AC3_escalation_chain` fail.
