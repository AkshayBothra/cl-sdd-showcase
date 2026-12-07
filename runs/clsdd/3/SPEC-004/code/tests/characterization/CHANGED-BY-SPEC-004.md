# Characterization tests changed by SPEC-004

All in `tests/integration/test_spec003_characterization.py`. Each locked single-approval
finalisation of an expense at or above the 1000.00 USD threshold (or the Expense object shape).

| Test | Reason |
| :--- | :--- |
| `test_SPEC_003_AC1_submit_each_currency_and_rounding` | Expense object now carries `approvals_required` / `approvals` (E3); 925.93 EUR needs 2. |
| `test_SPEC_003_AC3_approve_at_exactly_limit` | 5000.00 USD needs two approvals: first_approval then approved (E4). |
| `test_SPEC_003_AC3_escalation_two_levels` | After escalation the approval is a first approval; ceo gives the second (E4, E5). |
| `test_SPEC_003_AC3_displayed_equals_limit_but_exact_exceeds` | The within-limit branch (4629.62 EUR, exact 4999.9896) is now a first approval. |
| `test_SPEC_003_AC3_single_approval_finalises_any_amount` | Renamed `..._finalises_below_threshold`; at/above threshold two approvals are required. |
