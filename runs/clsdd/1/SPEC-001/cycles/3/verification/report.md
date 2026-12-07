# Verification report — SPEC-001 (white-box)

## Evidence base
- `test-results.txt`: `fast` suite: "44 passed in 0.09s" (exit 0). `integration` suite: "284 passed in 116.07s" (exit 0). `e2e` was not run.
- My adversarial suite `tests/adversarial/test_adv.py`: "90 passed, 3 skipped in 174.25s". The 3 skips are `test_SPEC_001_AC4_unauth` cases where the httpx client refused to send a header value. The raw-socket test `test_SPEC_001_AC4_raw_header_whitespace` covers those whitespace values and passed.
- Note: `seed/org.json` is not in the workspace. My tests start the service with the documented start command (`python -m app --port --db --seed`) and a temporary seed that has the contract's rates (EUR 1.0800, INR 0.0120). The existing integration tests passed in the tool's run, so the real seed exists there.
- One of my tests first failed because my own expected value was wrong (999999999.99 GBP at 1.27 is 1269999999.99). I corrected the test. This was not a service defect.

## Per-criterion results
| Criterion | Evidence | Result |
| :-- | :-- | :-- |
| AC1 | `test_SPEC_001_AC1_boundaries_and_rounding` covers 0.01, 999999999.99, 925.93 EUR to 1000.00, 10.05 INR to 0.12, 0.04 INR to 0.00, and half-up edges 0.41/0.42/0.50 INR. `..._ids_increase_and_extra_fields_ignored`: id strictly increasing; client-supplied id/status/submitter_id ignored. `..._no_content_type_needed`. All passed, plus the existing integration suite. | Pass |
| AC2 | `test_SPEC_001_AC2_bad_amount` (22 cases: "0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", trailing space, "12.50\n", "1e2", ten digits, Arabic-Indic digits, "+1.00", ".50", "", null, 12.5, 5, true, [], {}) and `..._missing_amount`: each returned 422 `validation_error` with field "amount"; the list was unchanged. | Pass |
| AC3 | `test_SPEC_001_AC3_bad_field` (18 cases, including non-ASCII whitespace, 501 code points, wrong types), `..._missing_fields`, `..._order`, `..._non_object` (12 cases: [], "text", null, 5, empty, truncated, invalid UTF-8, NaN, deeply nested, BOM; all gave field null), `..._description_boundaries_exact` (500 chars ASCII/é/emoji, lone surrogate, padding preserved), `..._nothing_stored`. All passed. | Pass |
| AC4 | `test_SPEC_001_AC4_unauth` (missing, empty, wrong case, leading/trailing space, tab, unknown id) over all 4 endpoints with garbage body and nonexistent/invalid ids: always 401 `unauthenticated`, field null. `..._raw_header_whitespace` (raw socket) passed. `..._health`: 200 `{"status":"ok"}` with or without header. | Pass |
| AC5 | `test_SPEC_001_AC5_isolation_and_order`: only own items, ascending ids, no overlap. `..._empty_and_restart`: `{"items": []}` for a user with none; data and id sequence survive restart. | Pass |
| AC6 | `test_SPEC_001_AC6_get_same_and_cross_user`: owner gets an identical object; the other user's response is identical to the nonexistent-id 404, and the description doesn't leak. `..._bad_ids` (abc, 0, 07, 00, 7.0, -1, +1, 1e0, %31, 2^63, 23-digit, 0x1, 1_0, ...) gave 404 `not_found` on both the expense and audit paths. `..._query_string` passed. | Pass |
| AC7 | `test_SPEC_001_AC7_audit`: exactly one event with seq 1, "submitted", actor, null to "pending", valid timestamp format; reads add no events; failed submissions add none. `..._failed_submission_no_event_for_next_id`, `..._concurrent_submissions` (40 parallel POSTs, unique ids, one event each). Cross-user and nonexistent audit give 404 (AC6 tests). | Pass |

## Adversarial tests and findings
All are in `tests/adversarial/test_adv.py`, and every test name carries `SPEC_001_ACn`. None found a defect in the deliverable.

## Defects
None found. Observation (outside the acceptance criteria): an unknown path such as `/foo` returns 404 without checking identity. The contract says unlisted paths are unspecified, so I did not count this as a defect.

**Verdict:** Pass
