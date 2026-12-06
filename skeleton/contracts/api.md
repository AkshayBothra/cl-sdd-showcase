# Expense service — API contract (shared conventions and expense submission)

Version 1.0. This document is the interface contract for the expense service. It holds the
conventions every endpoint follows and the endpoints for submitting and reading expenses.
Later contract documents (named `contracts/SPEC-###-delta.md`) add endpoints and fields; where a
later document changes a rule stated here, it says so explicitly. Everything not changed by a
later document stays as written here.

Keywords: **must** / **must not** are requirements. Examples are normative unless marked
"illustrative".

## 1. Running the service

- Start command, run from the service root:
  `python -m app --port <p> --db <path> --seed seed/org.json`
  - `--port`: TCP port to listen on, on host `127.0.0.1`.
  - `--db`: path of the SQLite database file. If the file does not exist it is created empty.
    If it exists, its data is kept: expenses and their history survive a restart with the same
    `--db`.
  - `--seed`: path of the seed file (section 3). It is read at every start. Users are defined
    only by the seed; there is no endpoint that creates or changes users.
- The service is ready when `GET /health` answers.
- The service speaks HTTP/1.1 and JSON only. Every response body defined here is a JSON object
  with `Content-Type: application/json`.
- Paths and methods not listed in a contract document are outside the contract; their behaviour
  is not specified.

## 2. Health

`GET /health` → `200` with body `{"status": "ok"}`. It needs no `X-User-Id` header and ignores
one if sent.

## 3. Seed file semantics (`seed/org.json`)

The seed file is the only source of users and exchange rates. Rules refer to seed fields by
name, never to particular user ids.

| Field | Meaning in this document |
| :--- | :--- |
| `users[].id` | The user's identity. Matched exactly (case-sensitive) against `X-User-Id`. |
| `users[].name` | Display name; not used by any rule here. |
| `fx_to_usd` | Map from currency code to a decimal string: the number of US dollars one unit of that currency is worth. |

Other fields in the seed file (including other fields of each user) are ignored by this
document; a later contract document that uses one defines its meaning.

## 4. Identity

- Every endpoint except `GET /health` requires the request header `X-User-Id` whose value equals
  the `id` of a user in the seed file, compared exactly (no trimming, case-sensitive).
- A request where the header is missing, empty, or names no seeded user gets `401` with error
  code `unauthenticated` (section 5). This check comes before every other check: a request
  without a valid identity never gets `404`, `422` or any other status.
- The caller ("the caller") is the user named by `X-User-Id`.

## 5. Errors

Every error response has this body. This document uses only the status codes below for errors; later documents may add codes, each with its own `error.code`:

```json
{"error": {"code": "validation_error", "message": "amount must have exactly two decimal places", "field": "amount"}}
```

| Status | `error.code` | When |
| :--- | :--- | :--- |
| `401` | `unauthenticated` | Missing, empty or unknown `X-User-Id` (section 4). |
| `404` | `not_found` | The expense does not exist **or** the caller may not see it (section 8). The two cases are indistinguishable. |
| `422` | `validation_error` | The request body is invalid (section 7). |

- `error.code`: exactly one of the codes in the table (later documents may add codes).
- `error.message`: human-readable English text. Its wording is not part of the contract.
- `error.field`: for `validation_error`, the name of the offending top-level request field
  (for example `"amount"`), or `null` when the body as a whole is unusable (not JSON, or not a
  JSON object). For every other code it is `null`. The key is always present.

## 6. Data formats

### 6.1 Money

- Money is a JSON **string** with exactly two digits after the decimal point, matching the
  regular expression `^(0|[1-9][0-9]{0,8})\.[0-9]{2}$` as a full match of the whole string
  (so `"12.50\n"`, with a trailing newline, is invalid; at most nine digits before the point,
  no sign, no leading zeros, no spaces, no exponent). Examples: `"0.01"`, `"12.50"`,
  `"999999999.99"`.
- A JSON number is never accepted as money, even `12.50`.
- Money values returned by the service use the same format.

### 6.2 Currencies

Exactly `USD`, `EUR`, `GBP` and `INR` (upper-case, case-sensitive).

### 6.3 Conversion to US dollars

- The **exact USD amount** of an expense is `amount × fx_to_usd[currency]`, computed with exact
  decimal arithmetic (Python `decimal.Decimal` from the strings, no binary floating point, no
  rounding). Every comparison of an expense against a dollar figure uses the exact USD amount.
- The `amount_usd` field shown in responses is the exact USD amount rounded to two decimal
  places with ROUND_HALF_UP, formatted as money (6.1). It is for display only and is never
  used in a comparison.
- Illustrative, with the seed's rates (`EUR` = `1.0800`, `INR` = `0.0120`):
  `"925.93"` EUR → exact `1000.0044`, shown `"1000.00"`; `"10.05"` INR → exact `0.12060`,
  shown `"0.12"`; `"0.04"` INR → exact `0.00048`, shown `"0.00"`.

### 6.4 Timestamps and identifiers

- Timestamps are UTC strings in the form `YYYY-MM-DDTHH:MM:SS` optionally followed by a fraction
  of up to six digits, ending in `Z` (for example `"2026-12-06T10:15:30.123456Z"`). Exact values
  are not part of the contract; order is (section 9).
- An expense `id` is a JSON integer ≥ 1, unique, assigned by the service, strictly increasing
  in order of creation.
- In a path, `{id}` matches an expense only when it is the exact decimal form of that
  expense's id (`7`, not `07` or `7.0`). Any other value, including a non-numeric one, is
  treated as an expense that does not exist (`404`).

## 7. Expense submission

### `POST /expenses`

Request body (JSON object). `Content-Type` is not checked; the body is parsed as JSON.

| Field | Type | Rule |
| :--- | :--- | :--- |
| `amount` | money string | Format of 6.1 and value greater than zero (`"0.00"` is invalid). |
| `currency` | string | One of the currencies in 6.2. |
| `category` | string | Exactly one of `travel`, `meals`, `lodging`, `supplies`, `software`, `other` (lower-case, case-sensitive). |
| `description` | string | 1 to 500 characters (Unicode code points), not made only of whitespace (characters for which Python `str.isspace()` is true). Stored and returned exactly as sent (no trimming). |

- All four fields are required. A missing field, a `null`, or a value of the wrong JSON type is
  invalid for that field.
- Fields not listed are ignored.
- Validation order: if the body is not valid JSON or not a JSON object → `422` with
  `field: null`. Otherwise fields are checked in the order `amount`, `currency`, `category`,
  `description`, and the first invalid one is reported in `error.field`.
- On success: `201` with the Expense object (section 8) of the new expense. Its `status` is
  `"pending"`, its `submitter_id` is the caller, and one `submitted` event is recorded
  (section 9).
- On any error nothing is stored and no event is recorded.

Illustrative request (caller `u-emp-01`):

```json
{"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train to Lyon"}
```

Illustrative `201` response:

```json
{
  "id": 1,
  "submitter_id": "u-emp-01",
  "amount": "925.93",
  "currency": "EUR",
  "amount_usd": "1000.00",
  "category": "travel",
  "description": "Train to Lyon",
  "status": "pending",
  "created_at": "2026-12-06T10:15:30.123456Z"
}
```

## 8. Reading expenses

### Expense object

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `id` | integer | Section 6.4. |
| `submitter_id` | string | Seed id of the user who submitted it. |
| `amount` | money string | As submitted. |
| `currency` | string | As submitted. |
| `amount_usd` | money string | Section 6.3 (display value). |
| `category` | string | As submitted. |
| `description` | string | As submitted, unchanged. |
| `status` | string | `"pending"`. (Later documents add statuses.) |
| `created_at` | timestamp | When it was submitted. |

A response must contain every listed field. Clients must ignore fields they do not recognise,
so later documents can add fields.

### Visibility

In this document a user may see an expense only if they submitted it. Later documents may
widen this. An expense the caller may not see is reported exactly as if it did not exist
(`404 not_found`).

### `GET /expenses`

`200` with `{"items": [Expense, ...]}`: every expense the caller submitted, and no other, in
ascending `id` order. No pagination. `{"items": []}` when there are none.

### `GET /expenses/{id}`

`200` with the Expense object if it exists and the caller may see it; otherwise `404
not_found`.

## 9. Expense history

### `GET /expenses/{id}/audit`

Same visibility and `404` rule as `GET /expenses/{id}`. Returns `200` with
`{"items": [Event, ...]}` holding every event recorded for that expense, in ascending `seq`
order.

### Event object

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `seq` | integer | 1 for the first event of the expense, then 2, 3, … with no gaps. |
| `event` | string | Event type. In this document only `"submitted"`. |
| `actor_id` | string | Seed id of the user whose request caused the event. |
| `from_status` | string or null | Status before the event (`null` for `submitted`). |
| `to_status` | string | Status after the event. |
| `at` | timestamp | When it happened. Never earlier than the `at` of the previous event. |

Rules:
- A successful `POST /expenses` records exactly one event: `seq` 1, `event` `"submitted"`,
  `actor_id` the submitter, `from_status` `null`, `to_status` `"pending"`.
- Every change to an expense's state records exactly one event at the moment of the change.
  A request that fails (any `4xx`) records nothing. Reading never records anything.
- Events are never changed or removed.
- The same "ignore unknown fields" rule as for the Expense object applies.

Illustrative `200` response:

```json
{"items": [{"seq": 1, "event": "submitted", "actor_id": "u-emp-01", "from_status": null,
            "to_status": "pending", "at": "2026-12-06T10:15:30.123456Z"}]}
```
