# Acceptance script — SPEC-000 (Health and ping)

## Setup

1. From the service root, start the service on a fresh database:
   `python -m app --port 8080 --db ./fresh.db --seed seed/org.json`
2. Wait until `GET /health` answers (it must do so within 10 seconds of launch). Use `http://127.0.0.1:8080` below. Substitute your port.

## AC1 — `GET /health`

1. Run `curl -i http://127.0.0.1:8080/health`.
   Expected: status `200`, header `Content-Type: application/json`, body exactly `{"status": "ok"}`. Whitespace in the JSON may differ, but the keys and values must match.
2. Run `curl -i -H "X-User-Id: u-emp-01" http://127.0.0.1:8080/health` (use a real seeded id).
   Expected: the same response as step 1.
3. Run `curl -i -H "X-User-Id: nobody" http://127.0.0.1:8080/health`.
   Expected: the same response as step 1. It must not be `401`.
4. Run `curl -i -H "X-User-Id:" http://127.0.0.1:8080/health`, with an empty header value.
   Expected: the same response as step 1.

## AC2 — `GET /ping`

1. Run `curl -i http://127.0.0.1:8080/ping`.
   Expected: status `200`, `Content-Type: application/json`, body `{"pong": true}`. `true` must be a bare JSON boolean, not `"true"` in quotes.
2. Run `curl -i -H "X-User-Id: u-emp-01" http://127.0.0.1:8080/ping`.
   Expected: the same response as step 1.
3. Run `curl -i -H "X-User-Id: nobody" http://127.0.0.1:8080/ping`.
   Expected: the same response as step 1. It must not be `401`.
4. Run `curl -i "http://127.0.0.1:8080/ping?x=1&pong=false"`.
   Expected: the same response as step 1. The query string has no effect.
5. Run `curl -i -H "X-User-Id: nobody" "http://127.0.0.1:8080/ping?pong=false"`.
   Expected: the same response as step 1.

## Automated cross-check

With the service running, set `CL_SDD_BASE_URL=http://127.0.0.1:8080` and run `python -m pytest tests/adversarial -q`.
Expected: all tests pass. If the variable is unset, they are skipped.
