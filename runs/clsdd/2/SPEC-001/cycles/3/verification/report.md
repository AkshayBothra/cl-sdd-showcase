# Verification report — SPEC-001 (white-box)

## Evidence base
- `test-results.txt`: fast suite `20 passed in 0.07s` (exit 0); integration suite `201 passed in 9.96s` (exit 0). e2e: not run (no tests).
- Source review of `app/server.py`, `app/money.py`, `app/store.py`, `app/__main__.py` against `contracts/api.md`.
- My adversarial suite `tests/adversarial/test_ver.py` (own temporary seed with users u-a..u-d, rates USD 1.0000, EUR 1.0800, GBP 1.2700, INR 0.0120; service started as a subprocess with the contract start command): `69 passed in 1.48s`.
- Note: `seed/org.json` is not in the workspace; I used my own seed. The builder's suites ran against the real seed (201 passed).

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | `test_SPEC_001_AC1_spec_examples` ("925.93" EUR → "1000.00", "10.05" INR → "0.12", status pending); `..._rounding_inr_small` ("0.04" INR → "0.00"); `..._half_up_tie` (0.50 GBP → "0.64"); `..._max_amount` ("999999999.99"); `..._ids_increase_description_exact` (description with spaces/tabs/non-ASCII returned unchanged, ids increase across users, 500 code points OK). Code: `amount_usd` uses Decimal + ROUND_HALF_UP. Builder integration suite passed. | Pass |
| AC2 | `test_SPEC_001_AC2_bad_amounts` (18 cases incl. "0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00", 12.5, null, "12.50\n", full-width digits, true, [], missing): each 422, `validation_error`, `field: "amount"`, string message, list unchanged. | Pass |
| AC3 | `test_SPEC_001_AC3_field_validation` (20 cases: bad currency/category/description, whitespace-only incl. U+2003, 501 chars, wrong types, lone surrogate, multi-invalid ordering) all 422 with the correct first field, nothing stored; `test_SPEC_001_AC3_non_object` (`[]`, `"text"`, not JSON, empty, null, 123, `{`, invalid UTF-8, 100000 nested `[`) all 422 `field: null`; extra fields ignored. | Pass |
| AC4 | `test_SPEC_001_AC4_identity` (missing, empty, wrong case, leading/trailing space, unknown, comma list, tab; across all four endpoints, with garbage body and nonexistent/invalid ids) → 401 `unauthenticated`, `field: null`; `test_SPEC_001_AC4_raw_space_header` (raw socket, double-space/trailing space) → 401; `test_SPEC_001_AC4_health` → 200 `{"status": "ok"}` with and without header. | Pass |
| AC5 | `test_SPEC_001_AC5_list_isolation_and_order` (only own items, ascending ids); `test_SPEC_001_AC5_empty` → `{"items": []}`. | Pass |
| AC6 | `test_SPEC_001_AC6_get` (owner gets identical object as POST response; other users 404; `abc`, `0`, `07`, `0N`, `N.0`, `-1`, huge id, `%31`, empty, trailing slash, `+1`, `1%20` → 404 `not_found`). | Pass |
| AC7 | `test_SPEC_001_AC7_audit` (exactly one event with seq 1, submitted, actor, null→pending, valid timestamp; repeat read adds nothing; other user and nonexistent id → 404); `test_SPEC_001_AC7_failed_submission_no_event`. | Pass |

## Adversarial tests written
All in `tests/adversarial/test_ver.py`, all passed; none found a defect. Each is tagged `SPEC_001_AC#` in its name (covering AC1–AC7 as tabulated above).

## Defects
None found.

## Limitations
- Restart persistence (NFR, not an AC) was not tested by me; e2e suite not configured.
- Duplicate `X-User-Id` headers not probed (outside the criteria).

**Verdict:** Pass
