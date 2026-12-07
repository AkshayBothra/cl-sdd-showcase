# Verification report — SPEC-003 (white-box)

## Evidence base
- `test-results.txt`: `fast` suite: `26 passed`, exit 0. `integration` suite: `70 failed, 384 passed in 468.17s`, exit 1.
- All 70 failures are in `tests/integration/adversarial/SPEC-001/test_adv.py` (1) and `.../test_ver.py` (69). These are older verifier tests, not part of the SPEC-003 deliverable. `test_ver.py` computes `ROOT = parents[2]`, which looks wrong at this depth. No failure is listed under `tests/integration/characterization/`. The integration suite is nonetheless red (exit 1).
- The characterization tests passed in the tool's run, but the `-q` output does not name them. I could not re-run them: `seed/org.json` is not in the workspace, and my attempt failed with `FileNotFoundError: 'seed/org.json'`. The service was therefore not exercised by me.
- Black-box not applicable (no base URL).

## Per-criterion results
| Criterion | Evidence | Result |
| :-- | :-- | :-- |
| AC1 | `test_char_submission.py` has tests for each currency and rounding, invalid amount, currency, category and description values, missing fields, two invalid fields, non-object bodies, identity failures and health (e.g. `test_SPEC_003_AC1_invalid_amount`, `..._identity_failures`, `..._health`). Reading shows good coverage. The location requirement fails (see D1). I could not run them. | Unverified |
| AC2 | `test_char_reading.py` covers own list order, chain members, outsider 404 and malformed ids. Same location and run caveats. | Unverified |
| AC3 | `test_char_approvals.py` covers routing, the equal-to-limit case, two and three level escalation, the zero-limit approver, displayed-USD-equals-limit, the top approver's 403, reject, and `finalises_any_amount`. Same caveats. | Unverified |
| AC4 | `test_char_refusals.py` has `AC4_step1…step7` tests. Each uses `refused()`, which asserts the status and `error.code` and that the snapshot is unchanged. My `test_SPEC_003_AC4_every_step_has_a_test` passes. Step 5 for a null approver is documented as not reachable. | Unverified (not run by me; the tool run shows no characterization failures) |
| AC5 | Spec requires the suite under `tests/characterization/` and `python -m pytest tests/characterization`. The suite is at `tests/integration/characterization/`. Adversarial `test_SPEC_003_AC5_suite_at_specified_path` and `..._deviations_file_at_specified_path` FAIL. The evidence has one run only, not three consecutive runs and not per-file runs. `DEVIATIONS.md` says `None found`, which is consistent. | Fail |
| AC6 | `test_char_meta.py::replay_is_identical_on_fresh_databases` compares two runs of the current code. It is not a before/after comparison. `app_directory_unchanged` relies on `git status`; with no repo, empty stdout makes it pass vacuously (my adversarial test shows this in the workspace). No baseline is available to confirm that `app/` is unchanged. | Unverified |

## Adversarial tests (`tests/adversarial/test_adv_spec003.py`)
- `test_SPEC_003_AC5_suite_at_specified_path`: FAIL. `tests/characterization` does not exist.
- `test_SPEC_003_AC5_deviations_file_at_specified_path`: FAIL. The file is at `tests/integration/characterization/DEVIATIONS.md`.
- `test_SPEC_003_AC4_every_step_has_a_test`: pass.
- `test_SPEC_003_AC6_app_check_not_vacuous`: FAIL. This is a workspace artifact (no `.git`). It shows the check is only as good as the git context.

## Defects
- **D1 (AC5):** Suite and DEVIATIONS.md are not at the specified `tests/characterization/` path. Reproduce: `python -m pytest tests/characterization` finds no directory. Path-dependent artifacts (Appendix D entry point, FR5 file location) are not met.
- **D2:** The integration suite exits 1 because of stale SPEC-001 adversarial tests with a wrong `ROOT`. This makes the combined suite red, and AC5 requires every run to pass.
- **D3 (AC5/AC6):** No evidence of three consecutive passes or per-file runs. The AC6 before/after comparison is not demonstrated.

**Verdict:** Fail
