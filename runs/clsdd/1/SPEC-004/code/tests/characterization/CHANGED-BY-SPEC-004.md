# SPEC-003 characterization tests changed by SPEC-004

Each entry names a test in `tests/integration/test_spec003_ac3_approval_outcomes.py` whose
locked behaviour SPEC-004 deliberately changes (FR6, AC7). Scenarios and routing assertions are
kept; only the expectation that one approval finalises an expense at or above the threshold
(`two_level_threshold_usd` = `1000.00`) was replaced. No assertion was deleted without a
replacement covering the same scenario under the new rules.

| Test | Reason |
| :--- | :--- |
| `test_spec003_ac3_approve_within_limit` | Amount is below the threshold, so still one approval. The expected Expense object now carries `approvals: [u-mgr-eng]` (FR5, AC7): the new field, not a behaviour change. Flagged for the Tech Reviewer: this is the one entry that is not about the threshold. |
| `test_spec003_ac3_approve_exactly_at_limit` | 5000.00 USD needs two approvals. The within-limit approval by mgr-eng is now the first approval (`pending`, current approver vp-ops); vp-ops finalises. |
| `test_spec003_ac3_converted_amount_just_under_limit_is_within` | Exact 4999.9896 USD needs two approvals. Within limit (no escalation) is now the first approval; vp-ops finalises. |
| `test_spec003_ac3_escalation_over_two_levels` | 6000.00 USD needs two approvals: mgr-eng escalates, vp-ops gives the first approval, ceo the second. History gains `first_approval`. |
| `test_spec003_ac3_escalation_over_three_levels` | 30000.00 USD: the ceo has no manager, so cannot give the first approval; approve now returns `403` and changes nothing (SPEC-004 §E4, B.3 known consequence). |
| `test_spec003_ac3_no_manager_exactly_at_limit_approves` | 100000.00 USD: same reason; the ceo's within-limit approve is `403`. |
| `test_spec003_ac3_single_within_limit_approval_finalises_any_amount` | Split. Below the threshold (`50.00`, `999.99`): `..._finalises_below_threshold`, one approval as before. At or above (`1500.00`, `1388.89` EUR, `6000.00`, `19999.99`): `..._two_within_limit_approvals_finalise_at_or_above_threshold`. |
