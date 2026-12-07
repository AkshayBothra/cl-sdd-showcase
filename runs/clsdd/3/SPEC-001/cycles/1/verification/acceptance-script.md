# Acceptance script — SPEC-001

Setup: from the service root run `python -m app --port 8000 --db /tmp/t.db --seed seed/org.json`. Use two seeded ids, USER_A and USER_B. Base = http://127.0.0.1:8000. Use curl with `-H "X-User-Id: USER_A"`.

## AC1
1. POST /expenses with body `{"amount":"925.93","currency":"EUR","category":"travel","description":"Train"}` as A. Expect 201, status "pending", submitter_id A, amount_usd "1000.00".
2. POST `{"amount":"10.05","currency":"INR","category":"meals","description":"Tea"}`. Expect amount_usd "0.12" and an id greater than the earlier one.

## AC2
1. For each amount "0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00", 12.5 (JSON number), null, and a missing amount: POST as A. Expect 422, error.field "amount", code validation_error.
2. GET /expenses as A before and after. Expect identical lists.

## AC3
1. Send otherwise valid bodies with currency "usd"/"JPY"/"", category "Travel"/"food", description ""/"   "/501 characters. Expect 422 with field currency/category/description respectively.
2. Send two invalid fields (currency "JPY" and description ""). Expect field "currency".
3. Send bodies `[]`, `"text"`, `not json`, and 100000 repeated `[`. Expect 422 with field null for each (the last currently gets no response: defect D1).
4. GET /expenses: nothing was stored.

## AC4
1. For POST /expenses, GET /expenses, GET /expenses/1, GET /expenses/1/audit: omit the header, send it empty, send `U-A` (wrong case), `USER_A ` (trailing space), and an unknown id. Also try with an invalid body or nonexistent id. Expect 401 unauthenticated, field null.
2. GET /health with no header. Expect 200 `{"status":"ok"}`.

## AC5
1. A and B each submit expenses (interleaved). GET /expenses as each. Expect only own items, ascending id. A user with none gets `{"items":[]}`.

## AC6
1. A submits; GET /expenses/{id} as A. Expect 200, identical to the POST response.
2. Same request as B: expect 404 not_found. As A, ids 999999, abc, 0, 07: expect 404 not_found.

## AC7
1. GET /expenses/{id}/audit as A. Expect 200 with exactly one event: seq 1, "submitted", actor A, from_status null, to_status "pending", valid timestamp.
2. Submit an invalid body, then check the list and audit: no new expense or event.
3. As B, or with a nonexistent id: expect 404 not_found.
