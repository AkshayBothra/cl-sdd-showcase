# Characterization tests changed by SPEC-004

Reason common to all: the default amount and many fixtures are at or above the
`two_level_threshold_usd` (1000.00), so a single within-limit approval no longer finalises the
expense (`contracts/SPEC-004-delta.md` E2, E4).

- `charlib.py` `EXPENSE_KEYS`: adds `approvals_required` and `approvals` (E3).
- `test_char_approvals.py`:
  - `test_approve_exactly_at_limit`, `test_displayed_usd_equals_limit_but_exact_below_is_approved`,
    `test_converted_amount_over_limit_by_rate` (second half): now first approval, then second approval.
  - `test_escalation_over_two_levels_full_history`: history gains `first_approval`; final approval by u-ceo.
  - `test_escalation_over_three_levels`: u-ceo is within limit but has no manager, so 403 and no change (E4).
  - `test_approver_without_manager_at_exact_limit_approves`: now 403, no change (E4).
  - `test_single_within_limit_approval_finalises_small_and_mid_amounts`: parameters of 1000 USD or more
    replaced by 999.99 USD / 925.92 EUR (still single approval).
  - `test_single_within_limit_approval_finalises_amounts_above_5000` and
    `test_single_approval_finalises_over_5000_from_regular_employee_chain`: two approvals required.
- `test_char_refusals.py`:
  - `test_step4_final_expense_current_approver`, `test_step4_final_expense_other_chain_member`,
    `test_step4_before_reason_validation`: fixture uses 100.00 USD so one approval yields `approved`.
  - `test_step7_by_conversion_over_limit`: second half now 403 (no manager for a first approval).
- `tests/test_approvals.py::test_limit_boundary`: within-limit cases at or above 1000 USD are now
  first approvals (`first_approval` event, still pending).
