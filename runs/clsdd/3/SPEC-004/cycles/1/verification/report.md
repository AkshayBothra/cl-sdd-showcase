# Verification report — SPEC-004 (black-box)

Base URL: http://127.0.0.1:58779. Seed observed over HTTP: u-emp-01 → u-mgr-eng (limit 5000) → u-vp-ops (20000) → u-ceo (no manager); u-emp-05 → u-mgr-fin (2500) → u-vp-ops.

## Suites run by the tool (`test-results.txt`)
- fast: `64 passed in 1.02s`.
- integration: `6 failed, 257 passed, 87 skipped` (exit code 1).
  - `test_SPEC_002_AC2_approve_within_limit` and `test_SPEC_002_AC3_escalation_chain` fail with `assert 'pending' == 'approved'`. Both use 4629.62 / 4629.63 EUR, which is at or above the threshold, so they lock the old single-approval behaviour. They are not in `tests/characterization`. They were not updated.
  - 4 failures in `tests/integration/adversarial/SPEC-003/test_spec003_static.py`: `no test files under tests/characterization/`, and a `FileNotFoundError` on a path under `tests\integration\tests\integration\...`. These look like path or layout issues, but they are failing in the suite.
- E2E and `pytest tests/characterization`: not shown in `test-results.txt`. They were NOT run, and I assume nothing about them. Black-box mode gives me no source, `tests/characterization/` or `CHANGED-BY-SPEC-004.md`.

## Per-criterion results
| Criterion | Evidence | Result |
|---|---|---|
| AC1 | `test_SPEC_004_AC1_threshold_boundaries[...]` (1000.00 USD→2, 999.99→1, 925.93 EUR→2, 925.92 EUR→1, 1000.01→2, 0.01→1, 999999999.99→2) passed. Each case also checked on GET by id and in the list, always with `approvals == []`. `AC1_other_currencies_exact` (INR 83333.33→1, 83333.34→2, both crossing the threshold only in exact math) passed. `AC1_required_stable_after_actions` passed. | Pass |
| AC2 | `test_SPEC_004_AC2_first_approval_and_event` passed: 200, `pending`, `approvals ['u-mgr-eng']`, current approver `u-vp-ops`. Event `first_approval` with actor `u-mgr-eng`, pending→pending, `assigned_to u-vp-ops`. `/approvals` lists it for `u-vp-ops` only. | Pass |
| AC3 | `test_SPEC_004_AC3_second_approval` passed: `approved`, current approver null, approvals `[u-mgr-eng, u-vp-ops]`, `approved` event with `assigned_to` null. Later approve and reject return 409 with no change. `AC3_higher_user_out_of_turn_403` passed. | Pass |
| AC4 | `test_SPEC_004_AC4_escalation_before_first_approval` passed. `u-mgr-fin` with a 3000 USD expense gives 200, pending, current approver `u-vp-ops`, `approvals []`, `escalated` event. The escalator then gets 403 on approve and reject with no change. `AC4_not_approved_by_escalations_alone` passed. | Pass |
| AC5 | `test_SPEC_004_AC5_first_approver_blocked_then_reject` passed: first approver gets 403 `forbidden` on approve and reject with no change. The current approver's reject gives 200, `rejected`, `approvals ['u-mgr-eng']`, and later approve gives 409. `AC5_reject_invalid_reason_changes_nothing` passed. | Pass |
| AC6 | `test_SPEC_004_AC6_ceo_no_manager_within_limit_forbidden_no_change` passed. `u-ceo` (no manager) approving a two-approval expense gets 403 `forbidden` ("no manager to give the second approval"). State and audit are unchanged, and reject still works. Boundary `AC6_one_approval_expense_by_no_manager_approver_ok` passed. | Pass |
| AC7 | Behavioural half: `test_SPEC_004_AC7_single_approval_path` and `..._escalation_then_approve` passed (`approved`, `approvals [approver]`, events `submitted`, `approved`). Second half (SPEC-003 characterization suite passes, changes listed in `CHANGED-BY-SPEC-004.md`) could NOT be established. The suite and the file are not visible. `test-results.txt` has no characterization run. The integration suite has 6 failures, 2 of them stale SPEC-002 tests still asserting single-approval finalisation at or above the threshold. | Unverified |

## Adversarial tests (`tests/adversarial/test_spec004_adversarial.py`)
Run: `20 passed, 2 skipped`. One skip is a conditional skip in `AC6_no_manager_within_limit_forbidden`: the path through `u-vp-ops` isn't reachable, and AC6 is covered by the `u-ceo` test. The other is the AC7 skip for the file check, which is not testable over HTTP. No behavioural defect was found.

## Defects
1. (Process/test hygiene, AC7) The integration suite fails 2 SPEC-002 tests (`tests/integration/test_spec002_http.py::test_SPEC_002_AC2_approve_within_limit`, `::test_SPEC_002_AC3_escalation_chain`) that assert single-approval finalisation of an expense at or above the threshold. Repro: run `python -m pytest tests/integration`. They were neither updated nor listed as changed, which conflicts with FR6/AC7 ("only the listed tests changed").
2. (AC7) Evidence that the characterization suite passes is absent. 4 SPEC-003 static tests report that no `tests/characterization/` files exist.

The service behaviour for AC1–AC6 is correct. AC7's second clause is not established and the integration suite is red, so the verdict is Fail.

**Verdict:** Fail
