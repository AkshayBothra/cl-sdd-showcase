# Verification report — SPEC-004 (black-box)

Base URL: http://127.0.0.1:50418. Observed seed chain: `u-emp-01` → `u-mgr-eng` (limit ≥ 1500, < 6000) → `u-vp-ops` → top user with no manager (inferred from the AC6 test).

## Suite results (`test-results.txt`, run by the tool)
- fast: `34 passed` (exit 0).
- integration: `75 failed, 393 passed` (exit 1). Not clean.
  - 70 failures are in `tests/integration/adversarial/SPEC-001/*`, mostly `ConnectionRefusedError: [WinError 10061]`, plus one `test_SPEC_001_AC7_audit` assertion that does not expect the SPEC-002 `assigned_to`/`reason` fields. These look environmental or stale, and are not SPEC-004 behaviour.
  - 3 failures in `tests/integration/adversarial/SPEC-003/test_adv_spec003.py` (`AC5_suite_at_specified_path`, `AC5_deviations_file_at_specified_path`, `AC4_every_step_has_a_test`). Not analysed further.
  - 2 failures in `tests/integration/test_approvals.py` are directly relevant to SPEC-004: `test_SPEC_002_AC2_approve_within_limit_including_equal` (`assert ... 'pending' == 'approved'`, a 5000.00 expense now needs two approvals) and `test_SPEC_002_AC3_escalation_chain_and_limits` (`'pending' == 'approved'` after the VP's approval). These tests lock the old single-approval behaviour for amounts at or above the threshold and were not updated.
- The characterization suite (`tests/characterization`) is not in `test-results.txt`, and `CHANGED-BY-SPEC-004.md` is not in the workspace. It was not run and not seen.

## Per-criterion results

| AC | Evidence | Result |
| :-- | :-- | :-- |
| AC1 | `test_SPEC_004_AC1_threshold[...]`: 1000.00 USD→2, 999.99→1, 925.93 EUR→2, 925.92 EUR→1, 1000.01→2, 0.01→1. Each has `approvals == []`, and the value is the same on a later GET by the submitter and by the manager. `test_SPEC_004_AC1_exact_amount_not_rounded_display`: 925.92 EUR shows `amount_usd` "999.99" and requires 1. Both passed live. | Pass |
| AC2 | `test_SPEC_004_AC2_AC3_full_flow`: the manager's approve gives 200, `pending`, `approvals ["u-mgr-eng"]`, `current_approver_id` "u-vp-ops", and a `first_approval` event with `actor_id` the manager, `assigned_to` "u-vp-ops", pending→pending. Passed. | Pass |
| AC3 | Same test: the second approve gives 200, `approved`, `current_approver_id` null, `approvals [mgr, vp]`, and an `approved` event with `assigned_to` null. `seq` is 1,2,3. Further approve and reject on the final expense give 409. Passed. | Pass |
| AC4 | `test_SPEC_004_AC4_escalation_not_approval`: a 6000.00 expense escalated by the manager has `approvals []`, the VP as current approver, and an `escalated` event. The VP's later approve is the first approval (`approvals [vp]`). The escalator's further approve gives 403 with no change. Passed. | Pass |
| AC5 | `test_SPEC_004_AC5_first_approver_blocked_and_reject_keeps_approvals`: the first approver's approve and reject both give 403 `forbidden` and the state and audit are unchanged. The current approver's reject gives 200, `rejected`, `approvals [mgr]`. `test_..._higher_user_out_of_turn_403` passed. | Pass |
| AC6 | `test_SPEC_004_AC6_no_manager_first_approver_403`: submitted by `u-vp-ops` for 1500.00, the top user's approve gave 403 `forbidden` with no change, and the reject then gave 200. It was not skipped, so the top user has no manager. Passed. | Pass |
| AC7 | Part 1: `test_SPEC_004_AC7_single_approval_expense` (999.99: 200, `approved`, `approvals [mgr]`, `approved` event) passed. Part 2 is not established. The repo's integration suite is red, including two stale SPEC-002 tests that lock single-approval finalisation at or above the threshold (above). Their failure shows these tests were not updated. The characterization suite and `CHANGED-BY-SPEC-004.md` were neither run nor visible. | Fail (part 1 passes; part 2 failing or unverified) |

## Adversarial tests (`tests/adversarial/test_spec004_adv.py`)
14 tests ran against the live app and passed (`14 passed in 0.38s`). They cover threshold boundaries in USD and EUR, the full two-approval flow with audit checks, escalation before the first approval, the first approver acting again, an out-of-turn higher user, reject after the first approval, no-manager approve refusal, final-state 409s, a single-approval regression, and failed requests changing nothing. None found a behavioural defect in the running service. The second-approver-escalation path of §E4 is not reachable with the seed and was not tested.

## Defects
1. **Stale tests in the repo suite (AC7).** The two tests above fail with `'pending' == 'approved'`. Repro: run `python -m pytest tests/integration/test_approvals.py`. They should have been updated or listed under FR6, or else the suite is not green.
2. The integration suite fails in 70 SPEC-001 adversarial tests (connection refused, stale audit expectation) and 3 SPEC-003 adversarial tests. The causes were not investigated.

The AC7 requirement that the characterization suite passes was not shown by evidence.

**Verdict:** Fail
