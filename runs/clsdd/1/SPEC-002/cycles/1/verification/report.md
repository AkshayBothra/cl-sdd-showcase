# Verification report — SPEC-002 (black-box)

Target: http://127.0.0.1:63937. The seed file was not in the workspace, so the org was discovered over HTTP:
u-emp-06 -> u-mgr-zero (limit 0) -> u-mgr-eng -> u-vp-ops -> u-ceo (no manager); u-emp-01/02/03/08 -> u-mgr-eng; u-emp-04/05 -> u-mgr-fin -> u-vp-ops. The limit of u-mgr-eng was found by binary search over approve outcomes.

## Repository suites (test-results.txt)
- fast: `61 passed in 0.09s` (exit 0).
- integration: NOT completed. Output was `FFFF...` then `EEEE...`, then passes, and ended `SUITE TIMED OUT after 1800s (process tree killed)`, exit code -1. I could not see the cause (black-box mode: no tests or source), so I did not use this suite as evidence for any criterion. It is an unexplained red result the builder should investigate.
- E2E: not run / not configured.

## Per-criterion results
Evidence: `python -I -m pytest tests/adversarial -q` -> `27 passed in 1.78s`, run against the live app.

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | test_SPEC_002_AC1_routing_and_approvals_list (current_approver_id u-mgr-eng, rejection_reason null, submitted event assigned_to/reason, /approvals ascending and only own pending, 401 without identity); test_SPEC_002_AC1_no_manager (u-ceo: null/null, not in own approvals) | Pass |
| AC2 | test_SPEC_002_AC2_AC3_boundaries_exact_usd (approve at exact limit -> approved, approver null, approved event fields); test_SPEC_002_AC3_eur_rounding_trick (EUR amounts with exact USD <= limit approved) | Pass |
| AC3 | same boundary test (limit + 1 cent -> pending, approver u-vp-ops, escalated event); EUR rounding test (exact > limit but displayed == limit escalates); test_SPEC_002_AC3_zero_limit_escalates_and_top_refuses (limit 0 escalates; u-ceo, not within limit and no manager -> 403 forbidden, field null, no change; one event per hop) | Pass |
| AC4 | test_SPEC_002_AC4_reject_valid_and_exact_reason (reason verbatim incl. whitespace/nbsp, event reason, 500 chars ok); 15 parametrized invalid cases (`{}`, "", "   ", tabs/ideographic space, null, 501 chars, 5, list, true -> 422 field "reason"; empty body, junk, `[]`, `"s"`, `null`, `5` -> 422 field null) with state unchanged; astral code points 500 ok / 501 -> 422 | Pass |
| AC5 | test_SPEC_002_AC5_forbidden_cases (submitter, higher managers not yet reached, the escalating manager again: 403 forbidden, field null, no change); test_..._AC5_no_approver_expense; test_..._AC5_self_in_every_status | Pass |
| AC6 | test_SPEC_002_AC6_visibility (submitter and every chain member 200 on read and audit; peers/other chains 404 not_found on read, audit, approve, reject, no change; ids `07` and `7.0` -> 404; GET /expenses own only; 401 precedes 404) | Pass |
| AC7 | test_SPEC_002_AC7_final_states_409 (approve/reject, incl. invalid body and the finaliser, on approved and rejected -> 409 invalid_state, no change; outsider -> 404) | Pass |

## Adversarial tests written
All in `tests/adversarial/test_adversarial.py` (helper: `helpers.py`); they read `CL_SDD_BASE_URL` and skip when unset. None found a defect.

## Defects
No behavioural defects found. Caveat: the repository's integration suite failed and timed out (cause unknown to me); unresolved but not a spec criterion.

Note: the adversarial tests create expenses in the shared database.

**Verdict:** Pass
