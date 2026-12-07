# Verification report — SPEC-003 (white-box)

## Evidence base
- `test-results.txt`: fast = `59 passed`; integration = `252 passed, 87 skipped in 407.29s`. The e2e suite (which holds the AC5 repeatability and AC6 parity tests) was NOT run by the tool, and I could not run it: the workspace has no `seed/org.json` and no git history. Running `tests/integration/test_spec003_characterization.py` here gives `21 errors ... RuntimeError: service did not start` (`FileNotFoundError: 'seed/org.json'`). That is a workspace limitation, not a service defect.
- `python -m pytest tests/characterization` → `no tests ran in 0.01s`. The directory holds only `DEVIATIONS.md`.
- The suite is in `tests/integration/test_spec003_characterization.py`. `DEVIATIONS.md` admits "Appendix B names `tests/characterization/`".

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | Source review: `test_SPEC_003_AC1_submit_each_currency_and_rounding`, `..._validation_each_field`, `..._two_invalid_fields_and_bad_bodies`, `..._identity_and_health` cover the rules asserted. They passed in the integration run (252 passed), but I can't tell which of the 87 skips belong to them. The criterion and Appendix B scope require the suite to be "under `tests/characterization/`". Adversarial `SPEC-003-AC1_suite_lives_under_tests_characterization` FAILS: `no test files under tests/characterization/`. | Fail |
| AC2 | `test_SPEC_003_AC2_list_own_and_order`, `..._read_as_submitter_chain_outsider` exist. Same location defect. | Fail (location) |
| AC3 | Tests exist for routing, exact limit, two-level escalation, zero limit, displayed-equals-limit, no-manager 403, reject, and finalising amounts across the range. Same location defect. | Fail (location) |
| AC4 | `..._AC4_step1` to `step7` all exist (adversarial `each_d6_step_has_test_in_suite` PASS). Each calls `_unchanged()` to check expense and history (adversarial `unchanged_after_refusal_asserted` PASS). Same location defect. | Fail (location) |
| AC5 | Tests in `tests/e2e/test_spec003_repeatability_and_parity.py` were not run, so three runs and per-file runs are unobserved. `pytest tests/characterization` collects nothing (adversarial `AC5_pytest_tests_characterization_collects_tests` FAILS). `DEVIATIONS.md` says `None found` and the source has no `DEVIATION:` comment (grep matched only a docstring mention). | Unverified / Fail |
| AC6 | The parity test needs a git baseline (`b249e9c`) and a seed. Neither is available here, and the tool did not run e2e. | Unverified |

## Adversarial tests (`tests/adversarial/test_spec003_static.py`)
- `SPEC-003-AC1` location: FAIL, which found defect 1.
- `SPEC-003-AC5` collects under `tests/characterization`: FAIL, which found defect 1.
- `SPEC-003-AC4` steps 1-7 present: PASS.
- `SPEC-003-AC4` unchanged-state checks: PASS.

## Defects
1. The characterization suite is not at `tests/characterization/`. Appendix C says "The suite is the test suite under `tests/characterization/`", and Appendix D says to run `python -m pytest tests/characterization`. Reproduce: run `python -m pytest tests/characterization`. It collects 0 tests and exits with "no tests ran", so a later change that follows the documented command is not guarded.
2. AC5/AC6 results are not established: the e2e checks were not part of the recorded suites and rely on a git baseline.

**Verdict:** Fail
