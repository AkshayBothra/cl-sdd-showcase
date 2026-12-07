# Verification report — SPEC-004 (black-box, http://127.0.0.1:63332)

Sources: Appendices B/C/D, `contracts/SPEC-004-delta.md`, `SPEC-002-delta.md`, `api.md`, `test-results.txt`, and live HTTP probing.
Org chain discovered over HTTP: `u-emp-01 -> u-mgr-eng (limit 5000) -> u-vp-ops (20000) -> u-ceo (no manager)`.

## Repository suites (test-results.txt)
- fast: `34 passed` (exit 0).
- integration: `75 failed, 393 passed` (exit 1). Observed breakdown: 69 `ConnectionRefusedError` (old SPEC-001 adversarial tests that start their own server; environmental, no evidence about SPEC-004), 3 SPEC-003 path assertions (`tests/characterization` absent in the runner's tree), 1 SPEC-001 audit-shape test (stale pre-SPEC-002 expectation: "Left contains 2 more items: assigned_to, reason").
- **Two failures are relevant:** `test_SPEC_002_AC2_approve_within_limit_including_equal` (`'pending' == 'approved'`, amount 5000.00) and `test_SPEC_002_AC3_escalation_chain_and_limits` (6000.00). These are old tests locking single-approval finalisation at/above the threshold; they were not updated (AC7 requires such tests to be changed and listed). `tests/characterization` was not run and is not in the workspace; `CHANGED-BY-SPEC-004.md` could not be inspected.
- E2E / characterization suites: not run / not available to me.

## Per-criterion results
| Criterion | Evidence | Result |
| :-- | :-- | :-- |
| AC1 | `test_SPEC_004_AC1_threshold[...]` (10 cases): 1000.00 USD, 925.93 EUR, 1000.01, 83333.34 INR (exact 1000.00008), 999999999.99 → `approvals_required` 2; 999.99 USD, 925.92 EUR, 83333.33 INR (exact 999.99996), 0.01, GBP 1.00 → 1; `approvals == []`; same value via GET and list; `..._stable_after_actions`. All passed. | Pass |
| AC2 | `test_SPEC_004_AC2_first_approval`: 200, pending, `approvals==[mgr]`, current approver vp, event `first_approval` (actor mgr, pending→pending, assigned_to vp); appears in vp's `/approvals`. `..._boundary_equal_limit` (5000.00 exactly). Passed. | Pass |
| AC3 | `test_SPEC_004_AC3_second_approval`: approved, `current_approver_id` null, `approvals==[mgr,vp]`, `approved` event assigned_to null; later approve/reject → 409. `..._escalated_then_two_approvals`: events submitted, escalated, first_approval, approved. Passed. | Pass |
| AC4 | `test_SPEC_004_AC4_escalation_not_approval` (5000.01): pending, approvals `[]`, current vp, `escalated` event; escalator then gets 403, no new event. Passed. | Pass |
| AC5 | `..._first_approver_blocked`: first approver approve/reject → 403 `forbidden`, GET and audit identical before/after; ceo out of turn and submitter → 403. `..._reject_after_first`: 200 rejected, `approvals==[mgr]`, reason kept, `rejected` event. Invalid reason → 422, no change. Passed. | Pass |
| AC6 | `..._no_manager_first_approval`: 20000.01 escalated to ceo, ceo approve → 403 `forbidden`, state/audit unchanged. Caveat: the seed is not in the workspace, so whether ceo is *within limit* (the AC6 precondition) versus over limit cannot be told apart over HTTP; both give 403. Not proven. | Unverified |
| AC7 | Single-approval path passes: `..._single_approval` (999.99 USD, 925.92 EUR → approved, `approvals==[mgr]`, `approved` event). The second clause (SPEC-003 characterization suite passes; changed tests listed in `CHANGED-BY-SPEC-004.md`) is unverifiable here, and test-results.txt shows stale SPEC-002 integration tests still failing for exactly the reason AC7 says must be updated. | Unverified |

## Adversarial tests (`tests/adversarial/test_spec004_adv.py`)
Run against the live app: 25 passed, 1 skipped (AC7 file check, impossible over HTTP). Covered: threshold boundaries per currency (INR/EUR/USD/GBP), equal-to-limit boundary, escalation before first approval, out-of-turn/submitter/first-approver actions, reject after first approval and invalid reason, 409 after finalisation, 401/404 precedence, no-manager submitter. No behavioural defect found.

## Defects / concerns
1. Stale tests left red: `tests/integration/test_approvals.py::test_SPEC_002_AC2_approve_within_limit_including_equal` and `::test_SPEC_002_AC3_escalation_chain_and_limits` fail with the new behaviour (they assume one approval finalises ≥1000 USD). Repro: see `test-results.txt` ~lines 4735-4760.
2. AC7 evidence missing (characterization suite and CHANGED-BY-SPEC-004.md not available).

Note: probing created test expenses on the shared database.

**Verdict:** Fail
