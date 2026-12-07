# Verification report — SPEC-001 (white-box)

Evidence sources: `test-results.txt` (fast: `44 passed in 0.06s`, exit 0; integration: `50 passed in 96.23s`, exit 0; e2e not run, none configured), source review of `app/*.py`, and my adversarial suite `tests/adversarial/test_adversarial.py`, which starts the service with its own temp seed and db. The workspace has no `seed/org.json`, so the adversarial seed uses the contract's rates (EUR 1.0800, INR 0.0120 and others).

Adversarial run: `3 failed, 84 passed`. All three failures are the same defect (D1). Two other failures in my first run were mistakes in my own tests (a wrong expected GBP value and a header-spacing error). I corrected both and re-ran.

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | Existing suites pass. `test_SPEC_001_AC1_conversion` passes for 925.93 EUR→1000.00, 10.05 INR→0.12, 0.04 INR→0.00, 0.50 INR→0.01 (HALF_UP) and 999999999.99 GBP→1269999999.99. `test_SPEC_001_AC1_boundaries` passes for 0.01 and 999999999.99. `test_SPEC_001_AC1_ids_increase_and_exact_fields` passes: ids increase, unicode/whitespace description returned exactly, extra fields ignored, GET returns the same object. | Pass |
| AC2 | `test_SPEC_001_AC2_bad_amounts` passes for 16 bad values (`0.00`, `-1.00`, `1`, `1.5`, `1.505`, `01.00`, ` 1.00`, `1e2`, `1000000000.00`, `12.5`, `null`, `"12.50\n"`, `.50`, `1.00 `, `+1.00`, `0,01`). Each gives 422 with field `amount`, and the list is unchanged. The missing-amount test also passes. | Pass |
| AC3 | `test_SPEC_001_AC3_bad_fields` (15 cases), `_500_valid` (500 ASCII, accented and emoji code points are accepted), `_order`, `_non_object` (`[]`, `"text"`, invalid JSON, empty body, `null`, `5`, invalid UTF-8, 100000 nested `[`) and `_nothing_stored` all pass. | Pass |
| AC4 | `test_SPEC_001_AC4_auth_first` passes: missing, empty, wrong-case and unknown ids give 401 on all four endpoints, even with an invalid body or missing expense, and `field` is null. `_whitespace_identity` (raw socket, trailing and extra leading spaces) passes. `_health_ignores_header` passes. | Pass |
| AC5 | `test_SPEC_001_AC5_isolation_and_order` passes. Empty-list behaviour is covered by the existing integration suite, which I did not re-run. | Pass |
| AC6 | Malformed ids (`1.0`, `-1`, `%31`, fullwidth digit, `%201`, `abc/audit`) all give 404, and cross-user 404 is identical to missing (`test_SPEC_001_AC6_cross_user_404_identical`). **But** `test_SPEC_001_AC6_huge_id_is_404` fails for `/expenses/99999999999999999999` with `http.client.RemoteDisconnected: Remote end closed connection without response`. The spec requires 404 `not_found` for any id that does not exist. | **Fail** |
| AC7 | Audit shape and `test_SPEC_001_AC7_audit_shape` pass (one event, a failed POST adds none, reads add none). **But** `/expenses/9223372036854775808/audit` also drops the connection instead of returning 404 (same defect). | **Fail** |

## Adversarial tests
All are in `tests/adversarial/test_adversarial.py`. Names carry `SPEC-001-AC#`.

- `test_SPEC_001_AC6_huge_id_is_404` — **found D1**.
- `test_SPEC_001_AC6_malformed_ids` — pass.
- `test_SPEC_001_AC4_auth_first`, `_health_ignores_header`, `_whitespace_identity` — pass.
- `test_SPEC_001_AC2_*`, `test_SPEC_001_AC1_*`, `test_SPEC_001_AC3_*`, `test_SPEC_001_AC5_*`, `test_SPEC_001_AC6_cross_user_404_identical`, `test_SPEC_001_AC7_audit_shape` — pass.

## Defects

**D1 (AC6, AC7; SEC-FF-01/02 robustness): a huge numeric id makes the server drop the connection.**
Cause: `app/server.py:102-103` matches `[1-9][0-9]*` and calls `int(sid)`, then `store.get(int)` at `app/store.py:54`. SQLite cannot bind integers of 2^63 or more, so `OverflowError` is raised and nothing catches it. (From reading the code, ids of more than about 4300 digits would also fail in `int()`. My 5000-digit case fails the same way, but I did not isolate which call raised.)
Reproduction:
1. Start the service.
2. Run `curl -H "X-User-Id: <seeded id>" http://127.0.0.1:<p>/expenses/99999999999999999999`.
3. Expected: 404 `{"error":{"code":"not_found",...}}`. Observed: the connection is closed with no response.
The same happens for `/expenses/9223372036854775808/audit`.

AC6 and AC7 are not established as passing, so the verdict is Fail.

**Verdict:** Fail
