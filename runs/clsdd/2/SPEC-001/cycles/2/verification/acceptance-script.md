# Acceptance script — SPEC-001

Setup: create a seed file with users `u-emp-01`, `u-emp-02`, `u-emp-03` and `fx_to_usd` {USD 1.0000, EUR 1.0800, GBP 1.2500, INR 0.0120}. Start: `python -m app --port 8099 --db /tmp/x.db --seed <seed>`. Use `curl -i` with `X-User-Id` as noted. `B=http://127.0.0.1:8099`.

## AC1
1. `curl -i -X POST $B/expenses -H 'X-User-Id: u-emp-01' -d '{"amount":"925.93","currency":"EUR","category":"travel","description":"Train"}'`. Expect 201, `amount_usd` `"1000.00"`, `status` `"pending"`, `submitter_id` `u-emp-01`, integer `id`.
2. Repeat with `"10.05"` INR. Expect `amount_usd` `"0.12"` and a larger `id`.
3. Stop and restart with the same `--db`; `GET /expenses/<id>` returns the same object.

## AC2
1. POST with `amount` each of `"0.00"`, `"-1.00"`, `"1"`, `"1.5"`, `"1.505"`, `"01.00"`, `" 1.00"`, `"1e2"`, `"1000000000.00"`, `12.5`, `null`, and omitted. Expect 422, `error.code` `validation_error`, `error.field` `"amount"` each time.
2. `GET /expenses` as u-emp-01: the list is unchanged.

## AC3
1. With a valid amount, POST `currency` `"usd"`/`"JPY"`/`""`/missing → 422 field `currency`; `category` `"Travel"`/`"food"`/missing → field `category`; `description` `""`/`"   "`/501 chars/`5`/missing → field `description`. Exactly 500 characters (also non-ASCII) → 201.
2. Two invalid fields (bad currency and bad description) → field `currency`.
3. Body `[]`, `"text"`, `not json` → 422, `field` null.
4. `GET /expenses` shows nothing was stored.

## AC4
1. For each of `POST /expenses` (even with invalid body), `GET /expenses`, `GET /expenses/1`, `GET /expenses/999/audit`: send with no header, `X-User-Id:` empty, `U-EMP-01`, `u-emp-01 ` (trailing space), ` u-emp-01` (leading space, raw socket), `nobody`. Expect 401, `unauthenticated`, `field` null each time. **Currently the leading-space case returns 200/422 (defect D1).**
2. `GET /health` with and without the header → 200 `{"status":"ok"}`.

## AC5
1. u-emp-01 submits 2 expenses, u-emp-02 submits 3. `GET /expenses` as u-emp-02 → exactly its 3 in ascending id; as u-emp-01 → its 2.
2. As u-emp-03 → `{"items": []}`.

## AC6
1. As submitter, `GET /expenses/<id>` → 200, identical to the POST response.
2. As another user, and for a nonexistent id (e.g. 987654) → 404 `not_found`, identical bodies.
3. As any seeded user, `GET /expenses/abc`, `/expenses/0`, `/expenses/07` → 404 `not_found`.

## AC7
1. `GET /expenses/<id>/audit` as submitter → 200, exactly one item: `seq` 1, `event` `submitted`, `actor_id` submitter, `from_status` null, `to_status` `pending`, `at` ends in `Z`.
2. Call it again; still one event.
3. As another user, or for a nonexistent id → 404 `not_found`.
4. Make a failed POST (bad amount), then submit a valid one; its audit shows exactly one event.
