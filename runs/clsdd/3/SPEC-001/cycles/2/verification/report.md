# Verification report — SPEC-001 (white-box)

## Evidence sources
- `test-results.txt`, **fast** suite: `50 passed in 0.76s`, exit code 0.
- `test-results.txt`, **integration** suite: `87 failed, 8 passed in 324.08s`. Every failure I inspected is `ConnectionRefusedError` because the service never started. Two environment causes, neither a deliverable defect:
  - `seed/org.json` is not in the workspace, and `tests/integration/test_http.py` starts the service with `--seed seed/org.json`.
  - `tests/integration/adversarial/SPEC-001/test_adversarial.py` computes `ROOT` with three `dirname` calls. That gives `tests/integration`, not the repo root, so `python -m app` runs in the wrong cwd.
  - **I did not observe the repository's own integration suite pass. Treat it as not passing.** I did not check every one of the 87 failures.
- My own adversarial suite, `tests/adversarial/test_verifier.py`. It starts the real service (`python -m app`) with a seed I wrote from the contract's rates (USD 1.0000, EUR 1.0800, GBP 1.2700, INR 0.0120), and tests it over HTTP.
  - Final run: `129 passed in 4.03s`.
  - First run: 8 failures, all mistakes in my tests, fixed and re-run:
    - one wrong arithmetic expectation (`999999999.99 × 1.27` is `1269999999.99`);
    - a non-ASCII path that `http.client` cannot send;
    - six `" u-a"` cases. A leading space in a header value is stripped by HTTP framing before the app sees it, so this cannot be tested over HTTP.
- Source review of `app/server.py`, `app/money.py` and `app/store.py` against `contracts/api.md`.

## Per-criterion results
| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | `test_SPEC_001_AC1_examples_and_ids`: `"925.93"` EUR → `"1000.00"`, `"10.05"` INR → `"0.12"`, `"0.04"` INR → `"0.00"`, `"0.04"` GBP → `"0.05"`, `"999999999.99"` GBP → `"1269999999.99"`. It also checks status `pending`, `submitter_id`, a timestamp matching the contract, and a strictly increasing `id`. `..._description_exact_unicode_and_extra_fields`: a 500-code-point description with leading spaces round-trips unchanged, and extra body fields (`id`, `status`) are ignored. `..._non_json_content_type_and_ids_increase`: a `text/plain` Content-Type is accepted. `..._persistence_across_restart`: data and ids survive a restart. Fast suite: 50 passed. | Pass |
| AC2 | `test_SPEC_001_AC2_bad_amount[*]`, 26 cases (the whole §B.3 amount list plus `"1,00"`, `"NaN"`, fullwidth and Arabic-Indic digits, `"1.00\n"`, `true`, `[]`, `{}`). Each returns 422 `validation_error` with `field` `"amount"`, and the caller's `GET /expenses` is unchanged. A missing amount gives 422. Boundaries `0.01`, `0.10` and `999999999.99` give 201. | Pass |
| AC3 | `test_SPEC_001_AC3_field_errors[*]` (24 cases): currency, category and description violations, multi-field ordering, and nothing stored. `..._missing_field[*]`. `..._non_object_body[*]` covers `[]`, `"text"`, invalid JSON, empty, `null`, `5`, `true`, bad UTF-8, a 100000-deep `[` and trailing garbage, all 422 with `field: null`. `..._exactly_500_ok` passes. A lone-surrogate description gives 201 or 422, never 500. | Pass |
| AC4 | `test_SPEC_001_AC4_unauthenticated[*]` (6 endpoints × 6 header variants, with a garbage body on POST): 401 `unauthenticated`, `field` `null`, and no 404 or 422 leaks. `..._health`: 200 `{"status":"ok"}` with or without a bogus header. `..._query_string` also passes. Not testable over HTTP: a leading-space header, because HTTP framing strips it. | Pass |
| AC5 | `test_SPEC_001_AC5_isolation_and_order`: each user sees only their own expenses, ascending, with disjoint id sets. `..._empty_list`: a fresh DB gives `{"items": []}`. | Pass |
| AC6 | `test_SPEC_001_AC6_visibility`: the owner gets 200 and the same object as at submission. Another user gets 404 `not_found`, identical to a non-existent id. `test_SPEC_001_AC6_bad_ids[*]` (15 cases): `abc`, `0`, `07`, `1.0`, `-1`, `+1`, `1e0`, empty, a percent-encoded digit, a 23-digit number, 2^63 and 2^63−1, `1/`, Arabic-Indic digit, `%201`. All give 404 `not_found` with `field` `null`. | Pass |
| AC7 | `test_SPEC_001_AC7_audit`: exactly one event `{seq 1, submitted, actor u-a, from_status null, to_status pending, at}` with a valid timestamp and no extra keys. Reads do not add events. Another user, a non-existent id, and `07` give 404. `..._failed_submission_no_event`: a failed POST leaves the next expense with exactly one event. | Pass |

## Adversarial tests written
All are in `tests/adversarial/test_verifier.py`. Test names carry the `SPEC-001-AC#` id as `SPEC_001_AC#`. They spawn their own server, so there is no base URL to read and none of them skip.
- AC1: 4 tests (exact conversions and rounding, boundary amounts, unicode and extra fields, restart persistence). No defects found.
- AC2: 2 tests (27 inputs). No defects found.
- AC3: 5 tests (about 45 inputs). No defects found.
- AC4: 3 tests (about 40 inputs). No defects found.
- AC5: 2 tests. No defects found.
- AC6: 2 tests (16 inputs). No defects found.
- AC7: 2 tests. No defects found.

## Defects found
- No defects found in the deliverable (`app/`).
- Repository test and environment issues (not the deliverable):
  1. `tests/integration/adversarial/SPEC-001/test_adversarial.py:13` computes `ROOT` one directory level too shallow. Reproduce: run `python -m pytest tests/integration`. The spawned `python -m app` fails and every test gets `ConnectionRefusedError`.
  2. `seed/org.json` is absent from the workspace, so `tests/integration/test_http.py` cannot start the service here.
  3. The repo's integration suite did not pass in the recorded run. It should be fixed and re-run.

## Limitations
- I used a self-made seed. I did not run against the real `seed/org.json`, so its rates and user ids are unverified. Behaviour follows the seed generically (`app/server.py` reads users and `fx_to_usd` from the file).
- The `x-user-id` leading-whitespace case cannot be distinguished at the HTTP layer. Trailing whitespace and wrong case were tested and return 401.

**Verdict:** Pass
