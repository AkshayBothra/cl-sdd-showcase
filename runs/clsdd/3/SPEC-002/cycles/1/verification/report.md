# Verification Report (Appendix E) — SPEC-002

Mode: black-box, base URL http://127.0.0.1:63842. Source and existing tests not visible. `seed/org.json` is
not in the workspace, so the org and limits were discovered over HTTP (emp-01..03 → u-mgr-eng 5000.00 →
u-vp-ops 20000.00 → u-ceo 100000.00, no manager; emp-04/05 → u-mgr-fin 2500.00 → u-vp-ops; emp-06 → u-mgr-zero
(limit 0) → u-mgr-eng). Limits were found by bisecting approve outcomes.

## Repository suites (test-results.txt, run by the tool)
- fast: `59 passed in 1.07s`, exit 0.
- integration: `231 passed, 87 skipped in 239.64s`, exit 0. The 87 skipped tests were NOT run; I do not rely on them.
- E2E suite: not listed in test-results.txt, so not run.

## Adversarial run
`python -m pytest tests/adversarial/test_spec002_adversarial.py -q` → `36 passed in 0.97s` (CL_SDD_BASE_URL set).

## Per-criterion results
| AC | Evidence | Result |
| :-- | :-- | :-- |
| AC1 | `test_SPEC_002_AC1_routing_and_approvals_list` (approver M, `rejection_reason` null, `submitted` event `assigned_to`/`reason`, `/approvals` ascending and only own pending, 401 cases); `..._no_manager_submitter` (u-ceo: `current_approver_id` null, `assigned_to` null); `..._approvals_drops_non_pending` — all passed | Pass |
| AC2 | `..._AC2_equal_to_limit_approved_with_event` (5000.00 vs limit 5000.00 → approved, null approver, event fields exact); `..._one_cent_above_escalates` (5000.01) — passed | Pass |
| AC3 | `..._fx_rounding_boundary` (4629.63 EUR shown "5000.00" escalates; 4629.62 EUR approved); `..._escalation_event_and_two_levels` (submitted/escalated/escalated/approved with `assigned_to`); `..._top_of_chain_over_limit_forbidden_no_change` (u-ceo, 100000.01 → 403, state identical; 100000.00 approved); `..._limit_zero_approver_always_escalates` (u-mgr-zero, 0.01 escalates) — passed | Pass |
| AC4 | `..._reject_valid_and_exact_reason` (whitespace/unicode reason stored exactly, event reason); `..._reject_over_limit_still_allowed_and_len_bounds` (500 ok, 501 → 422, also in emoji code points); parametrised invalid reasons ({}, "", whitespace, unicode spaces, null, number, list, bool, object → 422 field "reason", no change); parametrised non-object bodies (empty, non-JSON, [], string, number, null → 422 field null, no change); content-type ignored — passed | Pass |
| AC5 | `..._submitter_any_status_403` (pending/approved/rejected; 403 precedes 422 and 409); `..._escalated_manager_and_early_higher_manager_403` (already-escalated manager, higher manager early, 403 precedes 422, no change) — passed. The "pending, null approver, visible to a non-submitter" case cannot be built with the seed as observed (the only no-manager user has no chain) | Pass |
| AC6 | `..._visibility_matrix` (submitter and chain 200; peer, other-branch manager/employee 404 on read, audit, approve, reject, no change); `..._subordinate_cannot_see_managers_expense`; `..._nonexistent_and_malformed_ids_404_same_shape` (0, -1, 07, 1.0, abc; 401 precedes 404); `..._list_expenses_only_own` — passed | Pass |
| AC7 | `..._final_expense_409_even_by_finaliser` (approved and rejected; finaliser, vp, ceo; 409 precedes 422; non-visible still 404; state and reason unchanged); `..._double_approve_race_free_sequential` (2 events only) — passed | Pass |

## Adversarial tests
All in `tests/adversarial/test_spec002_adversarial.py`, each named with its `SPEC_002_AC#` id (36 test cases incl. parametrised). None found a defect. Helper scripts `probe.py`, `disc.py`, `lim.py` were used for org/limit discovery only.

## Defects
None found.

## Caveats
- Org and limits were inferred over HTTP, not read from the seed; tests are tied to that inferred seed.
- Concurrent (simultaneous) approvals were not tested.
- The shared database held earlier probe expenses; tests do not depend on a clean DB.

**Verdict:** Pass
