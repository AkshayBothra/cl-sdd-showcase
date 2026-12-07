# Verification report — SPEC-004 (black-box)

Base URL http://127.0.0.1:52403. Adversarial tests: `tests/adversarial/test_spec004_adversarial.py` (16 cases, all passed: `16 passed in 0.40s`). Seed chain observed over HTTP: u-emp-01 -> u-mgr-eng -> u-vp-ops -> u-ceo (no manager); u-emp-05 -> u-mgr-fin (limit 2500) -> u-vp-ops.

`test-results.txt`: fast = 64 passed. integration = `6 failed, 257 passed, 87 skipped`. Failures: 4 in `adversarial/SPEC-003/test_spec003_static.py` (no files under `tests/characterization/`, path errors), and `test_SPEC_002_AC2_approve_within_limit` / `test_SPEC_002_AC3_escalation_chain` (`assert 'pending' == 'approved'`). The SPEC-002 tests still lock the old single-approval behaviour for >= threshold amounts and were not updated.

| Criterion | Evidence | Result |
|---|---|---|
| AC1 | `test_SPEC_004_AC1_threshold_boundaries` (1000.00 USD ->2, 999.99 ->1, 925.93 EUR ->2, 925.92 EUR ->1, 0.01, 999999.99), also re-read through GET /expenses/ID and GET /expenses; `..._exact_threshold_just_below_via_eur_not_rounded`. All passed; `approvals` == [] at submit. | Pass |
| AC2 | `test_SPEC_004_AC2_AC3_full_two_approval_flow`: after u-mgr-eng approves, status pending, approvals [u-mgr-eng], current u-vp-ops; event `first_approval` with correct actor, assigned_to, from/to. | Pass |
| AC3 | Same test: u-vp-ops approves -> approved, current null, approvals [u-mgr-eng, u-vp-ops], events [submitted, first_approval, approved], seq 1..3; further approve/reject -> 409. | Pass |
| AC4 | `test_SPEC_004_AC4_escalation_is_not_approval`: 3000 USD, u-mgr-fin escalates to u-vp-ops, approvals [], event `escalated`; escalator then gets 403; u-vp-ops approve is only the first approval (pending, approvals [u-vp-ops], current u-ceo). | Pass |
| AC5 | `..._AC5_first_approver_blocked_and_reject_keeps_approvals` (403 forbidden on approve and reject by first approver, GET expense and audit identical before/after; current approver rejects -> rejected, approvals [u-mgr-eng]); `..._higher_manager_out_of_turn_forbidden`. | Pass |
| AC6 | `test_SPEC_004_AC6_no_manager_first_approval_forbidden`: u-ceo approve -> 403 forbidden, state and audit unchanged, approvals []; reject still works; `..._failed_request_records_no_event`. | Pass |
| AC7 (first half) | `test_SPEC_004_AC7_single_approval_expense_unchanged`: 999.99 USD approved with approvals [u-mgr-eng], events [submitted, approved]. | Pass |
| AC7 (second half) | The SPEC-003 characterization suite could not be run or inspected: `tests/characterization/` and `CHANGED-BY-SPEC-004.md` are not in the workspace, and test-results.txt shows no characterization run. Integration shows the two SPEC-002 tests above failing because they were not updated to the new behaviour. Nothing establishes the suite passes or that changed tests are listed. | Fail |

## Adversarial tests
All in `tests/adversarial/test_spec004_adversarial.py`, ids in test names. All 16 passed; none found a behavioural defect in the running service.

## Defects
1. Stale tests: `tests/integration/test_spec002_http.py::test_SPEC_002_AC2_approve_within_limit` (4629.62 EUR = 5000 USD; a single approve now gives `pending`) and `::test_SPEC_002_AC3_escalation_chain` still assert single-approval finalisation at or above the threshold. Reproduce: `python -m pytest tests/integration`. FR6/AC7 require such tests to be updated and listed.
2. `tests/characterization/` and `CHANGED-BY-SPEC-004.md` are not evidenced (4 SPEC-003 static tests fail with "no test files under tests/characterization/"). Whether this is a harness issue or a missing deliverable cannot be settled black-box.

Not tested: second approver not within limit (unreachable with the seed, per spec).

**Verdict:** Fail
