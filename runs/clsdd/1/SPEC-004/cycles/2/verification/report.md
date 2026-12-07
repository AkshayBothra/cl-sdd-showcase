# Verification report — SPEC-004 (black-box)

Base URL: http://127.0.0.1:54551. Only the spec material, contracts and `test-results.txt` were available; no source or repo tests.

## Evidence from `test-results.txt`
- fast: `68 passed in 0.11s` (exit 0).
- integration: **did not complete**. Output is mostly `F`/`E`, then `SUITE TIMED OUT after 1800s (process tree killed)`, `integration exit code: -1`. This is not a pass.
- The SPEC-003 characterization suite (`tests/characterization`) and `CHANGED-BY-SPEC-004.md` are not in the workspace and were not run.

## Per-criterion results
Adversarial tests: `tests/adversarial/test_spec004_adversarial.py`, run against the live app: `20 passed in 0.74s`. Chain observed: u-emp-01 → u-mgr-eng → u-vp-ops → u-ceo (ceo has no manager).

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | `test_SPEC_004_AC1_threshold_boundaries` (9 cases): 1000.00 USD→2, 999.99→1, 925.93 EUR→2, 925.92 EUR→1, 1000.01→2, 0.01→1, INR 83333.34→2 / 83333.33→1; `approvals==[]`; same `approvals_required` on GET by id and in GET /expenses | Pass |
| AC2 | `test_SPEC_004_AC2_AC3_full_flow`: 200, pending, `approvals==[u-mgr-eng]`, current approver u-vp-ops; last event `first_approval` (actor, pending→pending, assigned_to u-vp-ops) | Pass |
| AC3 | same test: second approve gives `approved`, `current_approver_id` null, `approvals==[mgr,vp]`, `approved` event with assigned_to null; further approve/reject → 409. Also `..._AC4_escalation_not_approval` (vp, ceo) | Pass |
| AC4 | `test_SPEC_004_AC4_escalation_not_approval`: 6000 USD, mgr approve → pending, current vp, `approvals==[]`, event `escalated`; `..._escalator_cannot_act_again`: 403 on approve and reject, state unchanged | Pass |
| AC5 | `..._AC5_first_approver_and_out_of_turn_403_then_reject`: first approver, higher manager (ceo) and submitter get 403 `forbidden` on approve and reject, state unchanged; current approver reject → 200 `rejected`, `approvals==[mgr]`; invalid reasons → 422 with no change | Pass |
| AC6 | `..._AC6_no_manager_within_limit_403`: expense submitted by u-vp-ops, ceo approve → 403 `forbidden`, field null, state unchanged, ceo can still reject; `..._above_every_limit_cannot_approve` → 403, stays pending | Pass |
| AC7 (single-approval behaviour) | `..._AC7_single_approval_expense`: 999.99 → approved, `approvals==[mgr]`, events `[submitted, approved]`; converted 925.92 EUR likewise | Pass |
| AC7 (SPEC-003 characterization suite passes; changes listed in CHANGED-BY-SPEC-004.md) | Not observable: integration run timed out with many F/E; characterization suite and the changes file are not in the workspace and were not run | **Unverified** |

## Defects
- No behavioural defects found over HTTP.
- Process finding: the integration suite as run by the tool timed out after 1800s with widespread failures/errors (cause not shown in the output). Reproduce: `python -m pytest tests/integration -q`.

## Notes
401/404 and reject-validation checks were spot-checked. User limits were inferred from behaviour, not read from the seed. Not probed: restart persistence and concurrency.

## Verdict
The AC7 characterization-suite clause is Unverified and the integration suite did not complete, so the verdict is Fail.

**Verdict:** Fail
