# Verification report — SPEC-001 (white-box)

Evidence sources: `test-results.txt` (tool-run): fast `20 passed in 0.14s` (exit 0); integration `20 passed in 2.31s` (exit 0); the e2e suite was not run (tests/e2e is empty). `seed/org.json` is not in the workspace, so my adversarial tests (`tests/adversarial/test_adversarial.py`) start the real service (`python -m app`) with their own seed (EUR 1.0800, INR 0.0120, GBP 1.25, USD 1). Run: `python -m pytest tests/adversarial -q` -> `3 failed, 99 passed`.

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | Existing fast/integration suites pass. `test_SPEC_001_AC1_boundaries` (0.01, 999999999.99) and `test_SPEC_001_AC1_rounding_and_ids` (925.93 EUR→1000.00, 10.05 INR→0.12, 0.04 INR→0.00, 0.10 GBP→0.13 half-up, ids increasing) pass. | Pass |
| AC2 | `test_SPEC_001_AC2_bad_amount` (18 cases incl. JSON number 12.5, null, `"12.50\n"`, full-width digits, `"1e2"`, ten integer digits) and missing amount: all 422 `field: "amount"`, list unchanged. | Pass |
| AC3 | `test_SPEC_001_AC3_bad_fields`, `_missing`, `_order`, `_non_object` (incl. empty body, invalid UTF-8, 100k nested `[`) and `_500_ok_unicode_and_exact_storage` pass. `test_SPEC_001_AC3_lone_surrogate` FAILS (D1), an input outside the listed B.3 cases. | Pass for the specified cases; D1 is a robustness defect |
| AC4 | `test_SPEC_001_AC4_401` (30 method/path/identity combinations incl. garbage body, wrong case, unknown id), `_trailing_space_header` (401) and `_health` pass. `_leading_space_header` gets 200 (O1). | Pass |
| AC5 | `test_SPEC_001_AC5_isolation_and_order` and `test_SPEC_001_AC5_empty_and_restart` (empty list, persistence across restart, next id is 2) pass. | Pass |
| AC6 | Other-user and nonexistent ids give identical 404 bodies; ids `abc, 0, 07, 7.0, -1, 1e0, %31, +1, "", %20, 1/, 1/audit/x` all give 404. **`GET /expenses/99999999999999999999` FAILS**: `RemoteDisconnected: Remote end closed connection without response`, not 404 (D2). AC6 requires 404 for any id that does not exist. | **Fail** |
| AC7 | `test_SPEC_001_AC7_audit`: exactly one event seq 1 / submitted / actor / null / pending, valid timestamp, reads add no events, other user / unknown id / `07` → 404. | Pass |

## Adversarial tests
All in `tests/adversarial/test_adversarial.py`, each carrying `SPEC_001_AC#` in its name. 102 cases: 99 pass, 3 fail (D1, D2, O1).

## Defects
- **D2 (fails AC6):** `GET /expenses/99999999999999999999` (also `/audit`) with a valid user. `ID_RE` matches, and `int(sid)` exceeds SQLite's 64-bit range. `sqlite3` raises `OverflowError` in `store.get` (app/server.py:469-471, app/store.py:567). Nothing catches it, so the connection drops with no HTTP response. Expected `404 not_found`. Repro: start the service, then `curl -H "X-User-Id: u-emp-01" http://127.0.0.1:PORT/expenses/99999999999999999999`.
- **D1 (robustness):** POST body `{"amount":"1.00","currency":"USD","category":"other","description":"a\ud800"}` (JSON lone surrogate). Validation passes, then `INSERT` raises `UnicodeEncodeError`, which nothing catches. The connection drops with no 201/422. Nothing is stored (rolled back) and the service survives. The contract has no case for it, but a response is expected.
- **O1 (observation, not counted):** `X-User-Id: " u-emp-01"` (leading space) is accepted, because Python's header parser strips leading whitespace before the app sees it. Trailing space is correctly rejected. This is likely HTTP-level handling that the app cannot easily distinguish. B.3 says surrounding spaces → 401, so it is a minor deviation.

## Not established
The E2E suite was not run or configured. `seed/org.json` as shipped was not inspected; my tests used an equivalent seed.

**Verdict:** Fail
