# Verification report — SPEC-000 (Health and ping)

Mode: black-box. Base URL: `http://127.0.0.1:51421` (from `CL_SDD_BASE_URL`). Verifier was blind to source and existing tests.

## Evidence sources
- `test-results.txt` (run by the tool before verification):
  - fast: `python -m pytest tests/fast -q` -> `3 passed in 0.02s`, exit code 0.
  - integration: `python -m pytest tests/integration -q` -> `12 passed in 0.69s`, exit code 0.
  - E2E suite: not listed in `test-results.txt`, so it was NOT run and is not assumed to have passed.
- My own adversarial tests (`tests/adversarial/test_health_ping_adversarial.py`), run over HTTP against the live service:
  `python -m pytest tests/adversarial -v` -> `26 passed in 0.26s`.

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 — `GET /health` -> 200, `application/json`, body exactly `{"status": "ok"}`, with or without `X-User-Id` | `test_SPEC_000_AC1_health_any_identity[h0..h5]` (no header, valid `u-emp-01`, unknown id, empty value, padded/upper-cased id, lower-case header name): all PASSED, each asserting status 200, JSON content type, body == `{"status": "ok"}`. `test_SPEC_000_AC1_health_body_is_exact_object` PASSED (only key `status`, string value, HTTP/1.1). `..._repeated_stable` (25 calls) and `..._query_string_does_not_break` PASSED. fast/integration suites passed per `test-results.txt`. | Pass |
| AC2 — `GET /ping` -> 200, `application/json`, body exactly `{"pong": true}` (JSON boolean), with or without `X-User-Id` or query string | `test_SPEC_000_AC2_ping_any_identity[h0..h5]` PASSED. `test_SPEC_000_AC2_ping_pong_is_boolean_not_string` PASSED (`body["pong"] is True`, only key `pong`, no `"true"` string in raw bytes). `test_SPEC_000_AC2_ping_query_string_ignored` PASSED for `?`, `?x=1`, `?pong=false`, `?a=b&a=c`, `?%00=%ff`, a 4000-char query and `?format=xml`. `..._query_and_header_combined`, `..._repeated_stable`, `..._valid_utf8_json_bytes` PASSED. | Pass |

## Adversarial tests written (`tests/adversarial/test_health_ping_adversarial.py`)
All carry `SPEC-000-AC#` in the name (written `SPEC_000_AC#`) and skip when `CL_SDD_BASE_URL` is unset.
- AC1: `test_SPEC_000_AC1_health_any_identity` (6 header variants), `..._body_is_exact_object`, `..._repeated_stable`, `..._query_string_does_not_break` — no defects found.
- AC2: `test_SPEC_000_AC2_ping_any_identity` (6 header variants), `..._pong_is_boolean_not_string`, `..._query_string_ignored` (7 query variants), `..._query_and_header_combined`, `..._repeated_stable`, `..._valid_utf8_json_bytes` — no defects found.

## Defects found
None.

## Limitations (stated, not hidden)
- In black-box mode the service was already running. I did not launch it myself, so I did not observe the `python -m app --port <p> --db <path> --seed seed/org.json` command, the fresh-database behaviour, or the 10-second readiness bound. The criteria are judged on the observed HTTP behaviour of the running instance. The E2E suite named in TP-SPEC-000 was not run.
- Behaviour of other paths and methods is outside the contract (`contracts/api.md` §1) and was not tested.

**Verdict:** Pass
