# Acceptance script — SPEC-003

Setup: a git checkout of the service with `seed/org.json` and history including commit `e19a872`. Python and pytest installed.

## AC1 (submission and validation locked)
1. Run `python -m pytest tests/characterization -q`.
2. Expected: tests are collected and pass. They include a successful POST for each currency with `amount_usd` rounding, every invalid field case with its `error.field`, two invalid fields, a non-object body, each identity failure, and `GET /health`.
3. Mutation check: in a scratch copy, change one validation message or status in `app/`. Expected: at least one test fails. Revert the change.

## AC2 (reading locked)
1. Run the suite as in AC1 and look at the `ac2` tests.
2. Expected: the submitter, a management-chain member and an outsider each get the documented results from `GET /expenses`, `/expenses/{id}` and `/audit`. The outsider gets 404 and the list is in ascending order.

## AC3 (approval outcomes locked)
1. Run the `ac3` tests.
2. Expected: tests assert the full Expense object and history for the following cases. Routing and `GET /approvals`. Approval at exactly the limit. Two-level escalation. A `"0"`-limit approver. A 4629.63 EUR expense (displays 5000.00 but is exactly over the limit). The 403 for a no-manager approver who is not within limit. Rejection. Single-approval finalisation for amounts below 100, between 1000 and 5000, and above 5000 USD.

## AC4 (refusals locked)
1. Run the `ac4` tests.
2. Expected: each §D6 step 1–7 has a test that asserts status and `error.code`, and that the expense and history are unchanged afterwards. Cases include self-approve, self-reject, a non-current chain member, and approve or reject on approved and rejected expenses.

## AC5 (stability)
1. Run the full suite three times in a row. Expected: all pass each time.
2. Run each test file on its own. Expected: all pass.
3. Open `tests/characterization/DEVIATIONS.md`. Expected: each test with a `DEVIATION:` comment is listed, or the file says `None found`.

## AC6 (no behaviour change)
1. Run `git diff e19a872 -- app`. Expected: empty output.
2. Start the pre-spec service (`git archive e19a872 app seed`) and the current service, each on a fresh database. Send the same request sequence to both. Expected: identical status codes and bodies apart from timestamps.
