# Verification report — SPEC-001 (white-box)

## Evidence base
- `test-results.txt`: fast suite `48 passed`, exit 0; integration suite `8 passed`, exit 0. e2e not run (none configured).
- Source read: `app/server.py`, `app/store.py`, `app/money.py`.
- `seed/org.json` is NOT in the workspace. The adversarial tests use their own seed (u-a, u-b; USD 1.0000, EUR 1.0800, GBP 1.2700, INR 0.0120) and spawn the real service via `python -m app`.
- Adversarial run: `python -m pytest tests/adversarial -q` -> `2 failed, 85 passed`.

## Per-criterion results
| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | `test_SPEC_001_AC1_rounding` (925.93 EUR->1000.00, 10.05 INR->0.12, 0.04 INR->0.00, 0.50 INR->0.01, 0.50 EUR->0.54, 999999999.99 GBP), `..._boundary_amount` (0.01, 999999999.99) and `..._ids_increase_and_exact_echo` all passed; existing fast/integration suites pass | Pass |
| AC2 | `test_SPEC_001_AC2_bad_amount` x18 ("0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", 10 digits, trailing newline, Arabic digit, JSON number, null, bool, list, "+1.00", ".50") passed: 422, field `amount`, list unchanged | Pass |
| AC3 | Field-rule and ordering tests (`_bad_fields` x15, `_missing` x4, `_valid_500_and_extra`, `_non_object` x8) passed. **FAIL:** `test_SPEC_001_AC3_deep_nesting` (body of 100000 `[`, not a JSON object) -> `RemoteDisconnected: Remote end closed connection without response`; expected 422 with `field: null`. Also `test_SPEC_001_AC3_lone_surrogate_description` (valid JSON `"\ud800"`) -> connection dropped, no response | Fail |
| AC4 | `test_SPEC_001_AC4_unauth` (missing, empty, `U-A`, `u-a ` with trailing space, unknown id, across all 4 endpoints incl. bad body / nonexistent ids) passed; `test_SPEC_001_AC4_health` passed. A leading-space header cannot be tested because HTTP framing strips it (not a service defect) | Pass |
| AC5 | `test_SPEC_001_AC5_isolation_and_order` passed; empty list covered by existing integration tests | Pass |
| AC6 | `test_SPEC_001_AC6_not_found_variants` passed (other user, `abc`, `0`, `07`, `0<id>`, `<id>.0`, `-1`, `+1`, huge id, percent-encoded Arabic digit, `1%20`, empty), for detail and audit | Pass |
| AC7 | `test_SPEC_001_AC7_audit` and `test_SPEC_001_AC7_failed_submit_records_nothing` passed; other user / bad ids covered in the AC6 test | Pass |

## Adversarial tests (`tests/adversarial/test_adversarial.py`)
Every test name carries `SPEC_001_ACn`. All pass except:
- `test_SPEC_001_AC3_deep_nesting` found defect D1.
- `test_SPEC_001_AC3_lone_surrogate_description` found defect D2.

## Defects
**D1 (AC3, Fail).** `app/server.py` `handle()` catches only `(ValueError, UnicodeDecodeError)` around `json.loads`. Deeply nested JSON raises `RecursionError`, which is not caught. The handler thread dies and the client gets no response, not the required 422 with `field: null`.
Repro: start the service, then `POST /expenses` with a valid `X-User-Id` and a body of `[` repeated 100000 times. The connection closes without a response.

**D2 (robustness, AC3-adjacent).** `{"amount":"1.00","currency":"USD","category":"other","description":"\ud800"}` is valid JSON and passes validation. `sqlite3` then raises `UnicodeEncodeError` on insert, which is re-raised, and the connection drops with no HTTP response. A defined response (201 or 422) was expected. Nothing is stored (rollback). `_run` has no catch-all, so any unexpected exception drops the connection instead of returning an error.

## Notes
- `seed/org.json` is absent from the workspace. The repository's integration tests rely on it and passed per `test-results.txt`.

**Verdict:** Fail
