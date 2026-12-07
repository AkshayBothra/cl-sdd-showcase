# Verification report — SPEC-002 (black-box)

Base URL: http://127.0.0.1:49199. Seed file not in workspace; org discovered over HTTP:
`u-emp-01 → u-mgr-eng (limit found by binary search = 5000.00) → u-vp-ops → u-ceo (no manager)`; `u-emp-02` is a peer outside that chain.

## Suites run by the tool (`test-results.txt`)
- fast: `61 passed in 0.27s`, exit 0.
- integration: `400 passed, 3 skipped in 553.42s`, exit 0. (3 skips not explained; not relied on.)
- E2E: not listed in test-results.txt; not run.

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | `test_ac1_routing_and_approvals_list`: 201 has `current_approver_id`=u-mgr-eng, `rejection_reason` null; submitted event `assigned_to` u-mgr-eng, `reason` null; `/approvals` 200, ascending ids, only pending items for caller, absent from u-vp-ops. `test_ac1_no_manager_submitter` (u-ceo): approver null, `assigned_to` null, not in own approvals. `test_ac1_approvals_requires_auth`: 401. | Pass |
| AC2 | `test_ac2_ac3_boundary`: expense of exactly the limit (5000.00) → 200 approved, approver null; event approved/actor/from/to/assigned_to null as specified. | Pass |
| AC3 | Boundary +0.01 → escalated to u-vp-ops with `escalated` event. `test_ac3_fx_rounding_trick`: EUR 4629.63 (displayed 5000.00, exact 5000.0004) escalates; 4629.62 approves. `test_ac2_ac3_ac5_climb_and_top_forbidden`: top user not within limit, no manager → 403 `forbidden`, state/history unchanged. Limit `"0"` case not testable (no user with limit 0 identified without the seed): not exercised. | Pass (limit-"0" sub-case unexercised) |
| AC4 | `test_ac4_reject_validation_and_exact_reason`: `{}`, `""`, whitespace, null, 501 chars, int, list, bool, ideographic space → 422 `field:"reason"`; empty/non-JSON/array/string/number/null body → 422 `field:null`; no change; 500-char reason with leading/trailing spaces stored exactly in expense and `rejected` event. `test_ac4_one_char_reason_and_astral`: 500 vs 501 code points (astral) boundary correct. | Pass |
| AC5 | `test_ac5_submitter_any_status` (pending/approved/rejected → 403, field null, no change); `test_ac2_ac3_ac5_climb_and_top_forbidden` (escalating manager again, higher manager early → 403, no change); no-approver expense → 403; `test_ac5_forbidden_precedes_validation`. | Pass |
| AC6 | `test_ac6_visibility`: submitter and whole chain get 200 on GET and audit; peer gets 404 `not_found` on read, audit, approve, reject with no change; subordinate gets 404 on manager's expense; `GET /expenses` own only; malformed ids (`07`, `7.0`, `abc`) 404; 401 before 404. | Pass |
| AC7 | `test_ac7_final_states`: approved and rejected expenses; finaliser and other chain users approve/reject (incl. invalid body) → 409 `invalid_state`, no change; peer 404, submitter 403. `test_ac7_top_unreachable_final_vs_forbidden_order`: 409 precedes 403/422. | Pass |

## Adversarial tests (`tests/adversarial/test_adversarial.py`)
13 tests, all passed: `13 passed in 1.17s`. They cover the criteria listed above (ids `SPEC-002-AC#` in docstrings). No defects found.

## Defects
None found.

## Gaps
Limit-`"0"` approver and a seed-independent multi-peer matrix were not exercised (seed unavailable); the E2E suite was not run. Atomicity of failed requests was checked only via GET snapshots.

**Verdict:** Pass
