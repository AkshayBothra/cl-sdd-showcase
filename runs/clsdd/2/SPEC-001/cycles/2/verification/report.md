# Verification report — SPEC-001 (white-box)

## Evidence base
- `test-results.txt`, **fast** suite: `20 passed in 0.12s` (money unit tests only).
- `test-results.txt`, **integration** suite: `tests/integration/test_api.py` passed (22 dots at the end of the run). The builder's `tests/integration/adversarial/SPEC-001/test_adversarial.py` did NOT run: 77 setup errors and 1 failure, all `Failed: service did not start` / `C:\work-env\Scripts\python.exe: No module named app`. Its `ROOT` path is wrong for its location, so none of its assertions, including its own AC4 leading-space test, were ever executed. This is a test-harness defect, and the suite shows red.
- `e2e`: not configured and not run.
- My adversarial tests, `tests/adversarial/` (run with `python -m pytest tests/adversarial -q`): `75 passed, 2 failed` (2 failures are the same defect, D1, below).

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | `test_SPEC_001_AC1_rounding_and_ids` passed: EUR 925.93 → `1000.00`, INR 10.05 → `0.12`, INR 0.04 → `0.00`, INR 0.50 → `0.01`, GBP 999999999.99 → `1249999999.99`, `0.01`/`999999999.99` accepted, 500 non-ASCII chars stored verbatim, extra field ignored, leading/trailing spaces in description kept, ids increasing, `Content-Type: application/json`. `test_SPEC_001_AC1_persistence_across_restart` passed (data and ids survive restart). | Pass |
| AC2 | `test_SPEC_001_AC2_bad_amount[...]` (22 values incl. `"12.50\n"`, `"1e2"`, `"1000000000.00"`, Arabic-Indic digits, JSON number, `true`, `null`, `[]`, `{}`, `""`) and `..._missing_amount` all passed: 422, `code=validation_error`, `field=amount`, string message, list count unchanged. | Pass |
| AC3 | `test_SPEC_001_AC3_field_rules` (18 cases incl. NBSP/em-space-only description, 501 non-ASCII chars, zero-width space accepted since not `isspace`), `..._missing_fields_and_order`, `..._non_object` (`[]`, `"text"`, not JSON, empty, `null`, `5`, invalid UTF-8, `{`, 100k-deep `[`) → 422 `field:null`, `..._lone_surrogate_description` (no 5xx) all passed; nothing stored in each. | Pass |
| AC4 | `test_SPEC_001_AC4_auth` passed for missing, empty, `U-EMP-01`, `u-emp-01 `, `nobody` on all four endpoints (incl. invalid body, nonexistent id → 401, `field:null`), `/health` 200 with and without header. **FAILED** for header value ` u-emp-01` (leading space): service returned 422 (identity accepted). Raw-socket `test_SPEC_001_AC4_leading_extra_space`: `X-User-Id:  u-emp-01` → `HTTP/1.1 200 OK`. Appendix B.3 requires "surrounding spaces → 401" and §4 says no trimming. | **Fail** |
| AC5 | `test_SPEC_001_AC5_isolation_and_order` passed: user 02's list is exactly its own ids in ascending order; user 03 gets `{"items": []}`. | Pass |
| AC6 | `test_SPEC_001_AC6_bad_ids[...]` (`abc`, `0`, `07`, `7.0`, `-1`, 20-digit, 2^63, `+1`, Arabic digit, `0x1`, `1e0`; both plain and `/audit`) → 404 `not_found`; `test_SPEC_001_AC6_visibility`: owner gets identical object, other user's 404 body equals a nonexistent-id 404 body. | Pass |
| AC7 | `test_SPEC_001_AC7_audit` passed: exactly one event with `seq 1`, `submitted`, `actor_id`, `from_status null`, `to_status pending`, timestamp format ok; repeated reads add nothing; other user 404; failed submission leaves no extra event. | Pass |

## Adversarial tests written
- `tests/adversarial/test_adv.py`: AC1–AC7 boundary, negative and persistence tests (76 parametrised cases). Found D1 via `test_SPEC_001_AC4_auth[ u-emp-01]`. (One of my first expectations, a GBP rounding figure, was my own arithmetic error; corrected, the service was right.)
- `tests/adversarial/test_adv_rawheader.py`: raw-socket header tests. Confirmed D1 (`test_SPEC_001_AC4_leading_extra_space` fails; the trailing-space and single-OWS control pass).

## Defects
- **D1 (AC4, important):** a leading space in `X-User-Id` is accepted as the valid user. Repro: start the service with a seed containing `u-emp-01`; send `GET /expenses` with raw header `X-User-Id:  u-emp-01` (two spaces after the colon, or `" u-emp-01"` via any client); observe `200` instead of `401 unauthenticated`. Cause is in `app/server.py:62`, which relies on `http.server` header parsing that strips leading whitespace and never inspects the raw value. Spec B.3 explicitly lists this case. (Note: standard HTTP treats leading whitespace as optional whitespace, so the spec's example is arguably unattainable via `http.server` without reading the raw header; it is still a stated requirement and unmet.)
- **D2 (test harness, not a product defect):** builder's `tests/integration/adversarial/SPEC-001/test_adversarial.py` cannot start the service (`No module named app`), so the integration suite is red and that file gives no evidence.

**Verdict:** Fail
