# Characterization tests changed by SPEC-004

Reason for all behaviour changes: since SPEC-004 an expense whose exact USD amount is at or above
`two_level_threshold_usd` (1000.00) needs two approvals; a single within-limit approval no longer
finalises it, and a first approval by a user with no manager is refused (`403`).

`tests/characterization/test_char_approvals.py`
- `test_approve_exactly_at_limit` — 5000.00 USD / 4629.62 EUR now need a first approval (MGR) and a second (VP).
- `test_escalation_one_level_then_approve` — 6000.00: VP's approval is now a first approval; CEO gives the second; history gains `first_approval`.
- `test_escalation_multiple_levels` — 30000.00: CEO's approval would be a first approval with no manager → `403`; history ends at the escalation.
- `test_top_of_chain_exactly_at_limit_approves` — 100000.00: CEO's approval is refused (`403`, no manager).
- `test_single_approval_finalises_amount_range` — now only amounts below the threshold (50.00, 99.99, 999.99); amounts at or above moved to the new `test_two_approvals_needed_at_or_above_threshold`.
- `test_single_approval_finalises_above_5000` — 12000.00 and 2500.01 need a further CEO approval after VP.
- `test_chain_visibility_after_approval` — 6000.00 ends after four events (CEO's second approval added).
- `test_approve_within_limit` — expected Expense now includes `approvals: [MGR]` (E3).

Added fields (contract E3, not a behaviour change of single-approval flows):
- `helpers.py` `EXPENSE_KEYS` — now includes `approvals_required` and `approvals`.
- `test_char_submission.py::test_success_each_currency` — expected Expense includes the two new fields.

`tests/test_approvals.py` (non-characterization): `test_approve_within_limit` amounts lowered below the threshold; `test_exact_amount_over_limit_escalates_chain` now ends with a first approval by VP and the second by CEO.
