# Characterization tests changed by SPEC-004

Reason for all: an expense at or above `two_level_threshold_usd` (exact USD, 1000.00) now needs
two approvals (`contracts/SPEC-004-delta.md` §E2, §E4), so a single within-limit approval no
longer finalises it; Expense objects also gain `approvals_required` and `approvals` (§E3).

| Test | Change |
| :--- | :--- |
| `test_approval_outcomes.py::test_approve_at_exactly_the_limit` | 5000.00 / 2500.00 now first approval, then second approval by vp-ops. |
| `test_approval_outcomes.py::test_displayed_usd_equals_limit_but_exact_exceeds` | vp-ops approval is the first approval; ceo gives the second. |
| `test_approval_outcomes.py::test_exact_below_limit_approves` | Approve is a first approval; second needed. |
| `test_approval_outcomes.py::test_escalation_over_two_levels` | ceo (no manager) approve is now `403`; history ends at the second escalation. |
| `test_approval_outcomes.py::test_illustrative_history_6000` | History is submitted, escalated, first_approval, approved (ceo second). |
| `test_approval_outcomes.py::test_top_at_limit_can_approve` | ceo has no manager: `403`, nothing changes. |
| `test_approval_outcomes.py::test_single_approval_finalises_any_amount` | Restricted to amounts below the threshold; large cases moved to new `test_two_approvals_finalise_large_amount`. |
| `test_approval_outcomes.py::test_currency_conversion_used_for_limit` | 4999.99 USD approve is a first approval (pending). |
| `test_reading.py::test_audit_full_history_ordering` | Uses 6000.00; events submitted, escalated, first_approval, approved. |
| `test_submission.py::test_submit_success_shape` | Expense keys include `approvals_required`, `approvals`; 925.93 EUR needs 2. |
| `tests/test_approvals.py::test_approve_within_limit_and_equal`, `::test_escalation_chain` | Same reason (5000.00 and 6000.00 need two approvals). |
