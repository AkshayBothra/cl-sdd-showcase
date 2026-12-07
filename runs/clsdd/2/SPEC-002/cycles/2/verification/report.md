# Verification report — SPEC-002 (black-box)

Base URL: http://127.0.0.1:49302. Observed org (probed over HTTP): u-emp-01 → u-mgr-eng (limit 5000.00, found by bisection: 5000.00 approved, 5001.00 escalated) → u-vp-ops → u-ceo (no manager). u-emp-02 also reports to u-mgr-eng.

## Suite results supplied (`test-results.txt`)
- fast: `26 passed in 0.10s`, exit 0.
- integration: `70 failed, 207 passed`, exit code 1. Every failure I could see is in `tests/integration/adversarial/SPEC-001/` (e.g. `test_SPEC_001_AC7_audit`, which asserts the old exact event shape and now sees extra `assigned_to`/`reason`; `test_SPEC_001_AC1_rounding_inr_small` and others fail with connection errors in `http.client.connect`). No test names containing SPEC-002 appear in the output. The integration suite is therefore red, and no SPEC-002-specific repo test evidence exists in it. I judge SPEC-002 on my own black-box tests; the red SPEC-001 tests are a repo hygiene concern (stale tests, mostly connection errors), not shown to be a SPEC-002 behaviour defect.

## Per-criterion results
Command: `python -m pytest tests/adversarial -q` → `46 passed in 1.07s`.

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | `test_SPEC_002_AC1_routing_and_events`, `..._approvals_list_exact_and_ordered`, `..._approvals_requires_identity`, `..._no_manager_submitter` (CEO submission → `current_approver_id` null, `assigned_to` null; all approve/reject attempts 403/404, no change). All passed. | Pass |
| AC2 | `test_SPEC_002_AC2_approve_at_limit_exact` (5000.00 USD → approved, event fields checked), `..._converted_below_limit_with_rounding_up_display` (4629.62 EUR exact 4999.9896 approved). Passed. | Pass |
| AC3 | `..._one_cent_over_escalates` (5000.01), `..._display_equals_limit_but_exact_exceeds` (4629.63 EUR, amount_usd "5000.00", exact 5000.0004 → escalated), `..._top_of_chain_over_limit_forbidden_no_change`, `..._full_climb_history`. Passed. Limit `"0"` approver: not exercised (no such user identified by me over HTTP) — see note. | Pass for observed cases; limit-"0" sub-case Unverified |
| AC4 | `..._reject_ok_and_reason_exact` (whitespace/Unicode preserved), `..._reason_length_boundaries` (1, 500 ok; 501 → 422), `..._invalid_reason_field` ×10 (missing, "", whitespace, NBSP, null, int, list, bool → 422 field "reason"), `..._non_object_body_field_null` ×7 (empty, garbage, `[]`, `"x"`, `null`, `5` → 422 field null); no change verified. Passed. | Pass |
| AC5 | `..._submitter_self_actions_any_status` (403 pending and final), `..._non_current_chain_members` (higher manager, escalated manager → 403), `..._forbidden_precedes_validation`, `..._self_action_even_with_invalid_body`, `..._validation_precedes_limit_check`. Passed. | Pass |
| AC6 | `..._visibility` (submitter and entire chain 200 on GET and audit; outsiders 404 on GET/audit/approve/reject, no change), `..._peer_not_visible_and_list_own_only`, `..._bad_ids_404` ×7, `..._unauthenticated_before_404`. Passed. | Pass |
| AC7 | `..._final_expenses_409` (approved and rejected; finaliser, higher users; 409 even with garbage body; no change), `..._no_double_event_on_repeat_approve`. Passed. | Pass |

## Adversarial tests written
`tests/adversarial/test_adv_spec002.py` (46 cases, all tagged `SPEC_002_AC#`, skip if `CL_SDD_BASE_URL` unset). All passed; none found a defect.

## Defects found
None in SPEC-002 behaviour. Observations:
1. Integration suite exits 1 (70 failures in SPEC-001 tests; one is an outdated event-shape assertion, others are connection errors). Not attributable to SPEC-002 from the output, but the repository's own suite is not green.
2. AC3's "limit `"0"`" sub-case could not be exercised: the seed is not in the workspace and I did not find a limit-0 user via guessing (I probed only some user ids; u-emp-03/04/05 and u-mgr-fin exist but their limits/managers were not established).

## Verdict reasoning
The AC3 limit-"0" sub-case is not established by evidence, and the repository's integration suite is failing (70 failures) with no SPEC-002 coverage visible. Per the rules, an unverified criterion part means Fail.

**Verdict:** Fail
