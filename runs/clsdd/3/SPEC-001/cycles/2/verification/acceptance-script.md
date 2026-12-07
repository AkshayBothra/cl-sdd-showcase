# Acceptance script — SPEC-001

## Setup
1. Make sure `seed/org.json` has at least users `u-emp-01` and `u-emp-02`, and `fx_to_usd` with `USD`, `EUR` = `1.0800`, `GBP`, `INR` = `0.0120`.
2. Start the service from the repo root: `python -m app --port 8080 --db /tmp/t.db --seed seed/org.json`.
3. Check `curl -i localhost:8080/health`. Expected: `200` and `{"status": "ok"}` within 10 seconds of launch.

Shorthand: `A` = `-H "X-User-Id: u-emp-01"`, `B` = `-H "X-User-Id: u-emp-02"`.

## AC1 — valid submission
1. Run `curl -i -X POST localhost:8080/expenses A -d '{"amount":"925.93","currency":"EUR","category":"travel","description":"Train to Lyon"}'`. Expected: `201`. The body has `amount_usd` `"1000.00"`, `status` `"pending"`, `submitter_id` `"u-emp-01"`, and an integer `id`.
2. Run the same call with `"amount":"10.05","currency":"INR"`. Expected: `amount_usd` `"0.12"`, and an `id` greater than the one from step 1.
3. Stop and restart the service with the same `--db`, then run `GET /expenses/<id>`. Expected: the same object comes back.

## AC2 — bad amount
1. For each amount in `"0.00"`, `"-1.00"`, `"1"`, `"1.5"`, `"1.505"`, `"01.00"`, `" 1.00"`, `"1e2"`, `"1000000000.00"`, `12.5`, `null`, and one with the field omitted, POST an otherwise valid body. Expected: `422`, with `error.code` `validation_error`, a string `message`, and `field` `"amount"`.
2. Run `GET /expenses` as A before and after. Expected: the list is identical.

## AC3 — other field errors
1. Use an otherwise valid body and change one field per request: `currency` `"usd"` / `"JPY"` / `""` / omitted; `category` `"Travel"` / `"food"` / omitted; `description` `""` / `"   "` / 501 characters / `5` / omitted. Expected: `422` with `field` naming that field.
2. Send both `"currency":"JPY"` and `"category":"x"`. Expected: `field` `"currency"`.
3. Send the bodies `[]`, `"text"` and `not json`. Expected: `422` with `field` `null`.
4. Send a 500-character description. Expected: `201`. Nothing is stored for the failing requests.

## AC4 — identity
1. For `POST /expenses` (with an invalid body), `GET /expenses`, `GET /expenses/1`, `GET /expenses/1/audit` and `GET /expenses/999/audit`, send the header missing, empty, `U-EMP-01`, `u-emp-01 ` (trailing space), and an unseeded id. Expected: `401`, `error.code` `unauthenticated`, `field` `null`.
2. Run `GET /health` with no header. Expected: `200` `{"status":"ok"}`.

## AC5 — listing
1. Submit two expenses as A and one as B, interleaved.
2. Run `GET /expenses` as A. Expected: `200`, `{"items": [...]}` with only A's expenses, ascending by `id`.
3. Run it as B. Expected: only B's expense.
4. Run it as a seeded user who has submitted nothing. Expected: `{"items": []}`.

## AC6 — read one
1. As A, run `GET /expenses/<A's id>`. Expected: `200` and the same object as at submission.
2. As B, run the same URL. Expected: `404`, `error.code` `not_found`.
3. As A, run `GET /expenses/abc`, `/expenses/0`, `/expenses/07` and `/expenses/99999`. Expected: `404` `not_found` each time.

## AC7 — audit
1. As A, run `GET /expenses/<id>/audit` for a new expense. Expected: `200` with exactly one item `{"seq":1,"event":"submitted","actor_id":"u-emp-01","from_status":null,"to_status":"pending","at":"…Z"}`.
2. Submit an invalid body, then check the audit of the next valid expense. Expected: still exactly one event (the failed attempt recorded nothing).
3. As B, request A's audit. Expected: `404` `not_found`. Do the same for an id that does not exist.
