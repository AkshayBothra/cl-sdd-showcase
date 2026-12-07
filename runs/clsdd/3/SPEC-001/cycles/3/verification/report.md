# Verification report — SPEC-001 (white-box)

## Evidence base
- `test-results.txt`: fast suite `50 passed in 0.80s` (exit 0); integration suite `224 passed in 36.77s` (exit 0). E2E suite: not run (not in test-results.txt; `tests/e2e` holds only `.gitkeep`).
- Source read: `app/server.py`, `app/money.py`, `app/store.py`, against `contracts/api.md`.
- Note: `seed/org.json` is not in the workspace, so I ran my adversarial tests against a seed I wrote (users `u-emp-01..03`, rates USD 1.0000, EUR 1.0800, GBP 1.2700, INR 0.0120). The real seed was exercised only by the tool-run suites.
- My run: `python -m pytest tests/adversarial` gave 84 passed in the first run, plus 2 failures from the harness (httpx refuses to send padded header values). I replaced them with raw-socket tests, which pass (3 passed). The final complete file was re-run only in parts (`-k identity`, `-k raw_socket`), not as a single full run after that edit.

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | Integration `test_SPEC_001_AC1_submit_valid` passes (in 224 passed). Mine: `AC1_boundaries_and_rounding` (999999999.99 GBP exact product, 0.01 INR and 0.04 INR → `"0.00"`, ids strictly increasing) and `AC1_description_exact_roundtrip` (500 code points, non-ASCII, leading/trailing U+3000 stored unchanged) pass. | Pass |
| AC2 | 22 invalid amount strings (`"1e2"`, `"12.50\n"`, `"١.00"`, `"1000000000.00"`, `"0.00"`, etc.), 8 wrong types (12.5, null, true, …), missing, and raw JSON `12.50` all gave 422 `validation_error` field `amount`; the list was unchanged each time. | Pass |
| AC3 | 22 parametrised field-rule cases, 3 missing-field cases, the field-order test, and 12 non-object/not-JSON bodies (incl. invalid UTF-8, 100000 nested `[`) gave 422 with the correct field or `null`; nothing stored. Empty body gave 422 `null`; `text/plain` content type was accepted. | Pass |
| AC4 | `bad_identity_all_endpoints`: 6 header variants × 8 requests (invalid body, nonexistent/malformed ids) all gave 401 `unauthenticated` with `field` null. Trailing space or tab in the header gave 401 (raw socket). `/health` gave 200 `{"status":"ok"}` with no header or a bogus one. A leading space is stripped by HTTP header parsing (OWS), so it can't be tested over the wire; not counted as a defect. | Pass |
| AC5 | `AC5_isolation_and_order`: two users' lists are disjoint, ascending, and a user with none gets `{"items": []}`. | Pass |
| AC6 | `AC6_read_and_404s`: owner gets 200 equal to the POST response. Another user's response is identical to a nonexistent id's. 11 malformed ids (`abc`, `0`, `07`-style, `7.0`, `+1`, `%20`, 2^63, huge) all gave 404 `not_found`. | Pass |
| AC7 | `AC7_audit`: exactly one event with the required values and a valid timestamp; 404 for another user, a nonexistent id and a zero-padded id; reads add no events. `failed_submission_no_event_and_ids_increase` passes. | Pass |

## Adversarial tests written
`tests/adversarial/test_adv_spec001.py` (every test name carries `SPEC_001_AC#`). Outcome: no defect found in any case.

## Defects found
None.

## Observations (not defects)
- A lone-surrogate description (`"a\ud800b"`) is rejected with 422 `description` (`server.py` `_has_surrogate`). The contract does not specify this case; I accepted either 201 or 422.
- The service returns 500 `internal_error` on unexpected exceptions; this code is outside the contract's error table, though I never triggered it.
- Not verified: restart persistence with the same `--db`, the 10-second start requirement, and the E2E suite. These are not acceptance criteria AC1–AC7 and I did not test them myself.

**Verdict:** Pass
