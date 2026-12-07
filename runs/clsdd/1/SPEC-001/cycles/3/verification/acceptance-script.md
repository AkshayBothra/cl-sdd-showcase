# Acceptance script — SPEC-001

Setup: from the service root run `python -m app --port 8080 --db /tmp/x.db --seed seed/org.json`. Wait for `curl localhost:8080/health` to return `{"status":"ok"}`. Use two seeded ids, A and B, from the seed file.

1. **AC1** — `curl -i -XPOST localhost:8080/expenses -H "X-User-Id: A" -d '{"amount":"925.93","currency":"EUR","category":"travel","description":"Train"}'`. Expect 201, `amount_usd` "1000.00", status "pending", submitter_id A, integer id. Repeat with `"10.05"` INR and expect `amount_usd` "0.12". Submit again and expect a larger id.
2. **AC2** — POST with amount `"0.00"`, `"1.5"`, `12.50` sent as a JSON number, and `"1000000000.00"`. Expect 422 `validation_error` with field "amount" each time. Then `GET /expenses` as A and confirm no new items.
3. **AC3** — POST with currency `"usd"`, category `"Travel"`, description `""` or 501 characters, and each of those combined with a bad amount. Expect 422 with the right field (the first in amount, currency, category, description order). Body `[]` or `not json` gives field null. Nothing is stored.
4. **AC4** — Call POST /expenses, GET /expenses, GET /expenses/1 and GET /expenses/1/audit with the header missing, empty, in the wrong case, or with surrounding spaces. Expect 401 `unauthenticated` with field null, even with a garbage body or a nonexistent id. `GET /health` with no header gives 200.
5. **AC5** — Submit expenses as A and as B. `GET /expenses` as each user returns only their own items, in ascending id order. A user who has submitted nothing gets `{"items":[]}`.
6. **AC6** — As A, `GET /expenses/<id>` returns the same object that the POST returned. As B the same request returns 404 `not_found`. As A, `/expenses/abc`, `/expenses/0` and `/expenses/07` return 404 `not_found`.
7. **AC7** — As A, `GET /expenses/<id>/audit` returns exactly one event: seq 1, "submitted", actor A, from_status null, to_status "pending", with a valid timestamp. After a failed POST, the ids of later expenses still have exactly one event. As B, or for an unknown id, the audit request returns 404.
