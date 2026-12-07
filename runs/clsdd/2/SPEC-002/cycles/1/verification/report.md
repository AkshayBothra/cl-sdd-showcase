# Verification Report — SPEC-002 (black-box)

Target: http://127.0.0.1:64649. Org discovered over HTTP: `u-emp-01`, `u-emp-02` → `u-mgr-eng` → `u-vp-ops` → `u-ceo` (no manager). The seed file is not in the workspace; the manager's limit was found by bisection through the API.

## Repository suites (`test-results.txt`)
- fast: `26 passed` (exit 0).
- integration: `70 failed, 207 passed`. 69 of the failures are `ConnectionRefusedError: [WinError 10061]` in `tests/integration/adversarial/SPEC-001/test_ver.py`. That is an environment problem: the service was not reachable during those tests. The 70th is `test_SPEC_001_AC7_audit`. It asserts exact equality of an event and does not expect the new `assigned_to` and `reason` fields that the SPEC-002 delta (§D7) requires. That is a stale SPEC-001 test, not an app defect. No SPEC-002 tests appear in these results, so the repository suites give no evidence for SPEC-002. The evidence below comes from my own live HTTP tests.
- E2E suite: not mentioned in the results, so not run.

## Adversarial tests
`tests/adversarial/test_spec002_adv.py` ran as `33 passed in 2.03s` against the live app. Nothing was skipped, so the boundary tests really ran.

## Per-criterion results
| Criterion | Evidence | Result |
|---|---|---|
| AC1 | `test_SPEC_002_AC1_routing_and_approvals_list`: the 201 has `current_approver_id` u-mgr-eng and `rejection_reason` null. The `submitted` event has `assigned_to` u-mgr-eng and `reason` null. `GET /approvals` returns 200 with only pending items for the caller, ascending by id, and 401 without identity. `..._top_user_no_manager_submission`: submitter u-ceo gets `current_approver_id` null and `assigned_to` null. | Pass |
| AC2 | `..._AC2_approve_within_limit_and_events`: 200, `approved`, approver null. The event has actor u-mgr-eng, pending→approved, `assigned_to` null. A garbage body is ignored. `..._AC2_AC3_boundary_exact`: an exact-limit amount is approved. | Pass |
| AC3 | `..._AC2_AC3_boundary_exact`: limit+1 cent escalates to u-vp-ops with an `escalated` event. `..._eur_rounding_boundary`: the EUR amount whose exact USD is just over the limit escalates, and the one just under is approved. `..._no_manager_over_limit_forbidden_no_change`: u-ceo gets 403 `forbidden`, `field` null, and the snapshots are unchanged. `..._limit_zero_user_or_chain_walk_seq_gapless`: seq is [1,2,3] and `assigned_to` is [M,V,C]. A limit-"0" approver is not testable because no such user was found. | Pass (limit "0" not directly exercised) |
| AC4 | `..._reject_valid_and_exact_reason`: the reason is kept exactly, including whitespace and é. 500 characters is accepted and 501 gives 422. The 9 invalid-reason cases (`{}`, "", whitespace, NBSP, null, int, list, bool, 501) all give 422 with field "reason" and no change. The 8 non-object bodies (empty, not JSON, `[]`, `"s"`, null, 5, `{`, invalid bytes) all give 422 with field null and no change. | Pass |
| AC5 | `..._forbidden_cases_no_change`: the submitter, the already-escalated manager and the higher manager who has not been reached all get 403 on approve and reject, `field` null, no change. `..._submitter_forbidden_even_with_bad_reason_and_final`: 403 precedes 422 and 409. `..._check_order_not_current_before_422`: 403 precedes 422. An expense with a null approver gives 403 to its submitter. | Pass |
| AC6 | `..._AC6_visibility`: the submitter and every chain member get 200 on read and audit. A peer gets 404 `not_found` on read, audit, approve and reject, with no change. A subordinate cannot see their manager's expense. `GET /expenses` lists own items only. Odd ids ("07", "1.0", "abc", "-1") give 404. 401 precedes everything. | Pass |
| AC7 | `..._final_states_409_no_change`: on approved and rejected expenses, M, V and C get 409 `invalid_state`, `field` null, on approve and reject, with no change. The finaliser also gets 409. `..._rejected_stays_rejected_in_list`: passed. | Pass |

## Defects
None found in the deliverable. Observation: the repo's integration suite has a stale SPEC-001 audit assertion, and connection-refused failures that are environmental.

## Limitations
No seed file was available, so I tested only the users I discovered. The limit-"0" case and multi-submitter org shapes were not exercised.

**Verdict:** Pass
