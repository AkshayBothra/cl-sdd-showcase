# Verification report — SPEC-003 (white-box)

## Evidence base
- `test-results.txt`: `fast` = `61 passed in 0.11s`; `integration` = `638 passed, 3 skipped in 876.98s`, exit code 0. These runs include `tests/integration/test_spec003_ac1..ac4_*.py`.
- `tests/e2e/` was NOT run (no e2e suite in `test-results.txt`). The AC5 and AC6 tests live there.
- The workspace has no `.git` and no `seed/` directory (file listing). I could not start the service, and the sandbox refused my attempt to run pytest. **No adversarial test was executed by me.**
- Reviewed by reading: contracts, `spec003_helpers.py`, `conftest.py`, the test names in AC1–AC4 files, the AC5/AC6 e2e files, `DEVIATIONS.md`.

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | `test_spec003_ac1_*` tests cover each currency and rounding, invalid amount, currency, category and description values, missing fields, two invalid fields, a non-object body, identity failures on every endpoint, and `/health`. They passed in the integration run (638 passed, 0 failed). **However**, the criterion requires the suite to be "under `tests/characterization/`". That directory holds only `DEVIATIONS.md`, and `DEVIATIONS.md` admits the tests live in `tests/integration/`. Appendix D's command `python -m pytest tests/characterization` would collect nothing. | Fail (location) — behaviour appears covered, but not where the spec puts it |
| AC2 | `test_spec003_ac2_*` covers the submitter, chain member and outsider (404), list order, audit, and nonexistent ids. Passed. Same location issue. | Fail (location) |
| AC3 | `test_spec003_ac3_*` covers routing, exactly at limit, 4629.63 EUR (display 5000.00, exact over the limit), two- and three-level escalation, the zero-limit approver, no manager over limit (403), rejection, and `..._single_within_limit_approval_finalises_any_amount` (parametrized by amount). Passed. I did not confirm the three required amount bands; I only saw the test signature. Same location issue. | Fail (location); the amount bands are unverified |
| AC4 | `test_spec003_ac4_step1..step7_*` cover every step of §D6, including self-actions on final expenses, a non-current chain member, and approve/reject on final expenses. Passed. I did not confirm that every test asserts that the expense and history are unchanged. Same location issue. | Fail (location) |
| AC5 | `tests/e2e/test_spec003_ac5_stability.py` is the only check of three runs and each file alone. It was not run (no e2e result in `test-results.txt`). `DEVIATIONS.md` says `None found`. The integration run is a single pass. | Unverified |
| AC6 | `tests/e2e/test_spec003_ac6_equivalence.py` needs `git diff e19a872 -- app` and `git archive`. The workspace is not a git repo and the test was not run. The replay was never observed. | Unverified |

## Adversarial tests (`tests/adversarial/test_spec003_adv.py`)
They are structural, because the service cannot be started here. I wrote them but could not run them, so these are predicted outcomes from the workspace listing, not observations.
- `test_spec003_ac1_suite_lives_in_characterization_dir`: expected to fail, since no `test_*.py` exists in `tests/characterization/`.
- `test_spec003_ac5_deviations_file_says_none_found`: expected to pass.
- `test_spec003_ac6_git_baseline_available`: expected to fail here because there is no `.git`. This is an environment limit, not a defect.
- `test_spec003_ac3_ac4_seed_present_for_service`: expected to fail here because `seed/` is missing. This is an environment limit, not a defect.

## Defects
1. **Suite in the wrong location.** Steps: list `tests/characterization/`, which contains only `DEVIATIONS.md`. Run `python -m pytest tests/characterization`, which collects zero tests. Appendix C AC1–AC4 and Appendix D name that directory. `DEVIATIONS.md` cites an instruction in "Appendix H.1", which is not in the approved spec material I was given, so I cannot accept it as authority.
2. AC5 and AC6 are unexecuted, so they are unestablished.

The characterization behaviour itself looked sound and passed in the integration run. Under the rules, though, a criterion that is not established means Fail.

**Verdict:** Fail
