# SPEC-003 characterization tests changed by SPEC-004

The suite lives in `tests/integration/characterization/` (this file is at the path named by SPEC-004 FR6).
Reason common to all: SPEC-004 makes an expense with exact USD amount >= `two_level_threshold_usd`
(`1000.00`) need two approvals (`contracts/SPEC-004-delta.md` E2, E4), and adds `approvals_required` and
`approvals` to the Expense object (E3).

| Test (file `test_char_approvals.py` unless noted) | Change | Reason |
| :--- | :--- | :--- |
| `char_support.py` `EXPENSE_KEYS` | added `approvals_required`, `approvals` | E3: new Expense fields |
| `test_SPEC_003_AC3_approve_within_and_equal_to_limit[5000.00, 4999.99]` | removed from the parameter list; same amounts now in `..._two_level` (first approval pending, VP second approval) | single approval no longer finalises >= threshold |
| `test_SPEC_003_AC3_escalation_over_two_levels` (5000.01) | VP approval is now a first approval; CEO gives the second; `first_approval` event added | E4 |
| `test_SPEC_003_AC3_escalation_over_three_levels` (20000.01) | CEO approve is now `403` with no change (within limit, no manager) | E4 row "yes / 0 / 2 / no manager" |
| `test_SPEC_003_AC3_converted_amount_exactly_at_limit_is_approved` | the 2499.9948 and 2500.00 cases end `pending` with one approval | exact USD >= threshold |
| `test_SPEC_003_AC3_single_within_limit_approval_finalises_any_amount` | rows >= 1000.00 USD moved to `..._at_or_above_threshold_first_approval_does_not_finalise` | single approval no longer finalises >= threshold |

All other SPEC-003 tests pass unchanged.
