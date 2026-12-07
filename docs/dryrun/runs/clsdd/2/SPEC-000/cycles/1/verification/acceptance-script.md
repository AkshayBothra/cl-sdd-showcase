# Acceptance script — SPEC-000 (Health and ping)

## Setup
1. From the service root, with a fresh database path, start the service:
   `python -m app --port 8080 --db ./fresh.db --seed seed/org.json`
2. Wait until `curl -s http://127.0.0.1:8080/health` answers (must be within 10 seconds of launch).

## AC1 — GET /health
1. Run `curl -i http://127.0.0.1:8080/health`.
   Expected: status `200`, header `Content-Type: application/json`, body exactly `{"status": "ok"}`.
2. Run `curl -i -H "X-User-Id: u-emp-01" http://127.0.0.1:8080/health`.
   Expected: same as step 1.
3. Run `curl -i -H "X-User-Id: nobody" http://127.0.0.1:8080/health` and again with `-H "X-User-Id:"` (empty).
   Expected: same as step 1 (no 401; the header changes nothing).

## AC2 — GET /ping
1. Run `curl -i http://127.0.0.1:8080/ping`.
   Expected: status `200`, header `Content-Type: application/json`, body exactly `{"pong": true}` (`true` is unquoted, a JSON boolean).
2. Run `curl -i -H "X-User-Id: u-emp-01" http://127.0.0.1:8080/ping` and `curl -i -H "X-User-Id: nobody" http://127.0.0.1:8080/ping`.
   Expected: same as step 1.
3. Run `curl -i "http://127.0.0.1:8080/ping?x=1"` and `curl -i "http://127.0.0.1:8080/ping?pong=false"`.
   Expected: same as step 1 (query string ignored).
4. Check the body of any of the above: it must not be `{"pong": "true"}` (string).

## Automated cross-check
With the service running, set `CL_SDD_BASE_URL=http://127.0.0.1:8080` and run `python -m pytest tests/adversarial -v`.
Expected: all tests pass (26 in the verification run).
