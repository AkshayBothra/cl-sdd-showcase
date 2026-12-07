# Verification Report — SPEC-000 (Health and ping)

Mode: black-box, base URL `http://127.0.0.1:53001`. Only HTTP was used; no source was available.

## Suites run by the tool (`test-results.txt`)

- fast: `3 passed in 0.35s`, exit code 0.
- integration: `13 passed in 1.57s`, exit code 0.
- E2E: not listed in `test-results.txt`, so it was not run and I assume nothing about it.

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| AC1 | Manual `curl -i http://127.0.0.1:53001/health` returned `HTTP/1.1 200 OK`, `content-type: application/json`, body `{"status":"ok"}`. With `X-User-Id: bogus` the response was identical. Adversarial tests `test_SPEC_000_AC1_health_any_x_user_id[*]` (8 header variants: none, valid, unknown, empty, padded, wrong case, 5000 characters, non-ASCII), `test_SPEC_000_AC1_health_body_exact_keys_and_type`, `test_SPEC_000_AC1_health_query_string_harmless` all passed. Suite output: `36 passed in 0.58s`. Existing fast and integration suites also passed. | Pass |
| AC2 | Manual `curl -i .../ping` returned `200`, `content-type: application/json`, body `{"pong":true}`. `/ping?x=1&pong=false` gave the same body, and `X-User-Id:` (empty) gave the same body. Adversarial tests `test_SPEC_000_AC2_ping_any_x_user_id[*]` (8 variants), `test_SPEC_000_AC2_pong_is_json_boolean_not_string` (`parsed["pong"] is True`, and the raw body has no `"true"` string), `test_SPEC_000_AC2_ping_query_string_ignored[*]` (11 query strings including empty, duplicate keys, `%00`, invalid UTF-8 `%ff%fe`, a 500-pair query and a bare `%`) and `test_SPEC_000_AC2_ping_query_and_header_combined` all passed. | Pass |

Limitation: the "Given the service started with the contract start command" precondition (`python -m app --port <p> --db <path> --seed seed/org.json`) and the 10-second readiness requirement could not be exercised. In black-box mode the service was already running. I did not observe the launch. I only judged the observable HTTP behaviour that AC1 and AC2 specify. The existing integration suite's passing is the only indirect evidence about launching, and I did not inspect those tests.

## Adversarial tests (`tests/adversarial/test_adversarial_health_ping.py`)

All read the base URL from `CL_SDD_BASE_URL` and call `pytest.skip` when it is unset. I could not run the unset case in this session, because the sandbox refused the command. The skip behaviour is therefore from code reading only, not observed.

| Test | Criterion | Finding |
| :--- | :--- | :--- |
| `..._AC1_health_any_x_user_id` (x8) | AC1 | Pass. Header is ignored. |
| `..._AC1_health_body_exact_keys_and_type` | AC1 | Pass. Exactly one key `status` = `"ok"`. |
| `..._AC1_health_query_string_harmless` | AC1 | Pass. |
| `..._AC2_ping_any_x_user_id` (x8) | AC2 | Pass. |
| `..._AC2_pong_is_json_boolean_not_string` | AC2 | Pass. Negative case from Appendix D (string `"true"` not acceptable). |
| `..._AC2_ping_query_string_ignored` (x11) | AC2 | Pass. |
| `..._AC2_ping_query_and_header_combined` | AC2 | Pass. |
| `..._AC1_AC2_repeatable_and_stateless` | AC1, AC2 | Pass. 50 alternating calls gave identical bodies. |
| `..._AC1_AC2_keepalive_connection_reuse` | AC1, AC2 | Pass. HTTP/1.1 persistent connection works. |
| `..._AC1_AC2_head_does_not_error_5xx` | AC1, AC2 | Pass. HEAD never returned 5xx. Behaviour is unspecified by the contract. |
| `..._AC1_AC2_post_does_not_5xx_and_service_survives` | AC1, AC2 | Pass. POST never returned 5xx and both endpoints stayed healthy. |
| `..._AC1_AC2_endpoints_do_not_cross` | AC1, AC2 | Pass. |

Run output: `python -m pytest tests/adversarial -q` → `36 passed in 0.58s`.

## Defects found

None.

## Verdict rationale

Both acceptance criteria are established by direct HTTP observation and by 36 adversarial tests, with no failures. The start-command precondition was not observable in black-box mode (see Limitation), and this is noted. It is not part of the observable result that AC1 and AC2 assert.

**Verdict:** Pass
