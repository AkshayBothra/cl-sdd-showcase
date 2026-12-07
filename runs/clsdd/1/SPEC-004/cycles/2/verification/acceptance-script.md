# Acceptance script — SPEC-004

Setup: start the service with a fresh `--db` and `--seed seed/org.json`. Users: u-emp-01 (manager chain u-mgr-eng → u-vp-ops → u-ceo). Send `X-User-Id` on every call. Submit with POST /expenses (category travel, description "t").

1. AC1: As u-emp-01 submit 1000.00 USD. Expect 201, `approvals_required` 2, `approvals` []. Repeat with 999.99 USD (1), 925.93 EUR (2), 925.92 EUR (1). GET /expenses/{id} shows the same value.
2. AC2: Submit 1500.00 USD. As u-mgr-eng POST /expenses/{id}/approve. Expect 200, pending, `approvals` ["u-mgr-eng"], current approver u-vp-ops; /audit last event `first_approval` with assigned_to u-vp-ops.
3. AC3: Continue: as u-vp-ops approve. Expect `approved`, current approver null, `approvals` ["u-mgr-eng","u-vp-ops"], last event `approved` with assigned_to null.
4. AC4: Submit 6000.00 USD. As u-mgr-eng approve. Expect pending, current approver u-vp-ops, `approvals` [], event `escalated`. u-mgr-eng approving again gets 403.
5. AC5: Submit 1500.00; u-mgr-eng approves (first approval). Then u-mgr-eng approve and reject → 403 `forbidden`, GET unchanged. As u-vp-ops reject with {"reason":"no"} → 200 `rejected`, `approvals` ["u-mgr-eng"].
6. AC6: As u-vp-ops submit 1500.00 USD (approver u-ceo, no manager). As u-ceo approve → 403 `forbidden`; GET shows pending, `approvals` [].
7. AC7: Submit 999.99 USD; as u-mgr-eng approve → 200 `approved`, `approvals` ["u-mgr-eng"], events submitted, approved. Then run `python -m pytest tests/characterization` and `tests/integration`: all must pass, and `tests/characterization/CHANGED-BY-SPEC-004.md` must list each changed test with its reason.
