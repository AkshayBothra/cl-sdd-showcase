# Verification report — SPEC-001 (white-box)

## Evidence summary
- `test-results.txt` **fast**: `44 passed in 0.06s` (exit 0).
- `test-results.txt` **integration**: `87 failed, 51 passed in 520.30s`. All 87 `FAILED` lines (checked: 87 total, 0 outside) are in `tests/integration/adversarial/SPEC-001/test_adversarial.py`, every one with `ConnectionRefusedError: [WinError 10061]`. Cause: that file computes `ROOT` with three `dirname()` calls from `tests/integration/adversarial/SPEC-001/`, which yields `tests/`, not the service root. The spawned `python -m app` therefore starts in the wrong cwd, dies, and nothing listens. This is a defect in the test file, not in the app. The 51 tests in `tests/integration/test_expenses_api.py` (which uses the correct ROOT) all pass. I did not treat these 87 failures as evidence about the app either way.
- `seed/org.json` is not in the workspace, so I used my own seed (users `u-emp-01`, `u-emp-02`, `u-empty`; EUR 1.0800, GBP 1.2700, INR 0.0120, USD 1.0000) written to a temp dir.
- My adversarial run, started with `python -m app` against a temp SQLite db: `python -m pytest tests/adversarial -q` → `146 passed in 5.45s`. A first run had 1 failure, caused by my own arithmetic error (999999999.99 × 1.27 = 1269999999.9873, so the app's `"1269999999.99"` was right). I fixed the test, not the app.
- Source review: `app/money.py` uses `Decimal` and ROUND_HALF_UP and `re.fullmatch` on the contract regex. `app/server.py` checks identity before routing to resources, using raw header bytes so there is no trimming. `app/store.py` writes the expense and its event in one transaction.

## Per-criterion results
| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | `test_SPEC_001_AC1_rounding_examples` (925.93 EUR→"1000.00", 10.05 INR→"0.12", 0.04 INR→"0.00", half-up cases 0.50 INR→"0.01", 0.25 GBP→"0.32"); `..._boundaries_and_ids_increase` ("0.01", "999999999.99" valid, ids increase); `..._description_exact_and_unicode_500`; `..._timestamp_format`; `..._AC1_AC7_persistence_across_restart`. All passed (146 passed). Existing `test_expenses_api.py` also passed. | Pass |
| AC2 | `test_SPEC_001_AC2_bad_amounts` ×21 (every B.3 amount case, plus `"12.50\n"`, Arabic-digit, `True`, list, dict, `""`). Each checks 422, `validation_error`, `field == "amount"` and an unchanged list. All passed. | Pass |
| AC3 | `test_SPEC_001_AC3_field_rules` ×21 (currency, category, description cases; field-order cases), `..._non_object_body` ×10 (`[]`, `"text"`, non-JSON, empty, `null`, invalid UTF-8, 100000 nested `[`) → `field: null`, `..._extra_fields_ignored`, `..._nan_amount`, `..._zero_width_space_not_whitespace`. All passed. | Pass |
| AC4 | `test_SPEC_001_AC4_401_first` ×60 (10 bad identities — missing, empty, space, wrong case, padded, unknown, tab — across POST with garbage body, GET list, GET id, audit, bad id, id 0) all give 401 `unauthenticated` with `field` null; `..._health` (200 `{"status":"ok"}`, with and without a bogus header). All passed. | Pass |
| AC5 | `test_SPEC_001_AC5_isolation_and_order`, `..._query_string_ignored` (empty user gets `{"items": []}`). Passed. | Pass |
| AC6 | `test_SPEC_001_AC6_roundtrip_and_isolation` (same object; other user 404 with a message identical to a non-existent id); `..._bad_ids` ×18 (abc, 0, 07, 1.0, -1, %-encoded forms, 20-digit, 2^63, 5000 digits; both with and without `/audit`) → 404 `not_found`. All passed. | Pass |
| AC7 | `test_SPEC_001_AC7_audit` (exactly one event with the required fields; other user and unknown id 404; reads add no events), `..._failed_post_no_event`. Passed. | Pass |

## Adversarial tests written
All are in `tests/adversarial/test_spec001_adv.py` (146 cases, all passing against the app). They found no application defects.

## Defects and observations
1. **Test defect (not the deliverable):** `tests/integration/adversarial/SPEC-001/test_adversarial.py` has a wrong `ROOT` path, so it fails with 87 connection-refused errors. Reproduce with `python -m pytest tests/integration/adversarial -q`. It needs a fix, or removal, by its owner; I did not touch it. The `integration` suite therefore reports as failing, for this reason only.
2. **Contract ambiguity (informational):** `amount_usd` can have ten integer digits (999999999.99 GBP → `"1269999999.99"`), which falls outside the §6.1 regex that `amount` itself must satisfy. The app returns the exact rounded value, which matches §6.3; no change is needed.
3. Percent-encoded ids such as `%31` return 404, which fits "exact decimal form" in §6.4.

**Verdict:** Pass
