# SPEC-003 deviations list

## Deviations from the contract documents

None found

## Not characterized

- A pending expense whose `current_approver_id` is `null` (a submitter with no manager, here `u-ceo`):
  the "caller is not the current approver" refusal (D6 step 5) cannot be reached over HTTP for it,
  because every caller other than the submitter is outside the chain and gets `404` (step 2), and the
  submitter gets `403` at step 3. Both outcomes are asserted.
- Behaviour of paths and methods not listed in the contract documents (api §1).
- The seed field `two_level_threshold_usd` is not referenced by the contract documents; the suite
  asserts only that single within-limit approvals finalise expenses of any amount.
