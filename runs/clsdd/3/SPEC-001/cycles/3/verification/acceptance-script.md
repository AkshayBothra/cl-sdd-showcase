# Acceptance script — SPEC-001

Setup (all steps): `python -m app --port 8000 --db fresh.db --seed seed/org.json`; wait for `GET http://127.0.0.1:8000/health` → 200. Let A and B be two seeded user ids. Use curl with `-H "X-User-Id: <id>"`.

1. **AC1** — As A, POST `/expenses` `{"amount":"925.93","currency":"EUR","category":"travel","description":"Train"}`. Expect 201; amount/currency/category/description equal the request; `submitter_id` = A; `status` "pending"; `amount_usd` "1000.00"; integer `id`. Repeat with `"10.05"` INR → `amount_usd` "0.12"; the new `id` is larger than the first.
2. **AC2** — As A, POST each amount: `"0.00"`, `"-1.00"`, `"1"`, `"1.5"`, `"1.505"`, `"01.00"`, `" 1.00"`, `"1e2"`, `"1000000000.00"`, JSON number `12.5`, `null`, and the field omitted. Expect 422 `{"error":{"code":"validation_error","message":...,"field":"amount"}}` each time, and `GET /expenses` unchanged. `"0.01"` and `"999999999.99"` return 201.
3. **AC3** — As A, with otherwise valid bodies, send `currency` `"usd"`, `"JPY"`, `""`, missing; `category` `"Travel"`, `"food"`, missing; `description` `""`, `"   "`, 501 characters, number 5, missing. Expect 422 with `field` naming that field, and nothing stored. A 500-character description (including non-ASCII) returns 201. Set both `currency` and `description` invalid → `field` "currency". Send body `[]`, `"text"` and `not json` → 422 with `field` null.
4. **AC4** — For POST `/expenses`, GET `/expenses`, GET `/expenses/1`, GET `/expenses/1/audit`, send the header missing, empty, `U-EMP-01` (wrong case), and unknown. Expect 401 `unauthenticated` with `field` null, including with an invalid body and a nonexistent id. `GET /health` with no header → 200 `{"status":"ok"}`.
5. **AC5** — A submits two expenses and B submits one. `GET /expenses` as A returns only A's two in ascending id order; as B only B's. A seeded user with none gets `{"items":[]}`.
6. **AC6** — As A, GET `/expenses/{id}` of A's expense → 200, identical to the POST response. As B, the same id → 404 `not_found`. As A, GET `/expenses/99999`, `/abc`, `/0`, `/0<id>` → 404 `not_found`.
7. **AC7** — As A, GET `/expenses/{id}/audit` of a new expense → 200 with exactly one event: `seq` 1, `event` "submitted", `actor_id` A, `from_status` null, `to_status` "pending", `at` like `2026-12-07T10:15:30.123456Z`. Submit an invalid body, then re-check: no new event or expense appears. As B the same URL → 404; a nonexistent id → 404.

Automated equivalent: `python -m pytest tests/adversarial` (needs `httpx`; uses its own seed).
