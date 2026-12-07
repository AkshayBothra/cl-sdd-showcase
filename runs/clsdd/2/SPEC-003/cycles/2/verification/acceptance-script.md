# Acceptance script — SPEC-003

Setup: a checkout with `seed/org.json` and a git history that includes the commit before this spec. Python with pytest installed.

1. **AC1.** Open `tests/characterization/test_char_submission.py`. Confirm tests exist for each currency with its rounding, each invalid field rule with `error.field`, two invalid fields, non-object bodies, every identity failure and `GET /health`. Change an expected status code in one test, run it, and confirm it fails. Revert the change.
2. **AC2.** Open `test_char_reading.py`. Confirm that submitter, chain member and outsider reads of list, expense and audit are asserted, including list order and the outsider's 404.
3. **AC3.** Open `test_char_approvals.py`. Confirm tests for routing, the at-limit case, two-level escalation, the `"0"`-limit approver, a displayed-USD-equals-limit amount, the top approver's 403, reject, and finalisation below 100 USD, between 1000 and 5000 USD, and above 5000 USD.
4. **AC4.** Open `test_char_refusals.py`. Confirm at least one test per D6 step 1–7 that asserts the status code, `error.code` and an unchanged expense and history.
5. **AC5.** Run `python -m pytest tests/characterization -q` three times. Expected: every run passes. Then run each `test_char_*.py` file alone. Expected: each passes. Check that `tests/characterization/DEVIATIONS.md` exists and says `None found`, or lists each `DEVIATION:` test.
6. **AC6.** On the commit before this spec and on the current commit, start the service on a fresh `--db` and send the same request sequence (see `_replay` in `test_char_meta.py`). Diff the responses after replacing timestamps. Expected: identical. Run `git diff <before-commit> -- app` and expect no output.
