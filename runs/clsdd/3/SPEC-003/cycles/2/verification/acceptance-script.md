# Acceptance script — SPEC-003

Setup: check out the repo with `seed/org.json` and the pre-SPEC-003 baseline commit. Install pytest and httpx.

1. **AC1–AC4 location.** Run `python -m pytest tests/characterization -q`. Expected: tests are collected and pass. Today: "no tests ran".
2. **AC1.** Read the suite. Confirm tests for every currency with `amount_usd` rounding, one invalid value per §7 rule with `error.field`, two invalid fields at once, a non-object body, each §4 identity failure, and `GET /health`. For each, change one expected status or body and confirm the test fails.
3. **AC2.** Confirm tests for `GET /expenses`, `GET /expenses/{id}` and `GET /expenses/{id}/audit` as the submitter, a chain member and an outsider. Expected: the outsider gets 404, and the list order is as asserted.
4. **AC3.** Confirm tests for routing and `GET /approvals`, approval at exactly the limit, two-level escalation, a `"0"` limit approver, displayed equals limit but exact exceeds it, the no-manager 403, rejection, and single-approval finalisation below 100, between 1000 and 5000, and above 5000 USD.
5. **AC4.** For each of the §D6 steps 1–7, confirm a test asserting the status code and `error.code`, and that the expense and its history are unchanged afterwards.
6. **AC5.** Run the suite three times and run each test file on its own. Expected: all pass. Check that every test asserting non-contract behaviour has a `# DEVIATION:` comment and is listed in `DEVIATIONS.md` (`None found` if none).
7. **AC6.** Start the baseline service and the current service on fresh databases. Send the same request sequence to each. Expected: identical statuses and bodies apart from timestamps. Run `git diff <baseline> -- app`. Expected: empty.
