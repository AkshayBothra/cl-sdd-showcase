# Appendix C — Acceptance Criteria Checklist (SPEC-001)

## C.1 Quality Bar (Every Criterion Must Pass All 6)
- [x] **Observable:** Describes behaviour someone can see, measure, or query.
- [x] **Pass/fail:** A blind verifier can mark pass or fail without guesswork.
- [x] **Single behaviour:** Tests one thing (split compound "and" criteria).
- [x] **No solution language:** States *what* must be true, not *how* to implement it.
- [x] **No vague qualifiers:** No unquantified "fast", "easy", "secure", or "robust".
- [x] **Includes failure case:** Specifies behaviour on invalid input, expiry, or failure.

## C.2 Per-Criterion Record

Criterion IDs are `AC1…`; tests tag them as `SPEC-001-AC1` (e.g. in a test name, docstring or comment) so `cl-sdd trace` can find them. Section numbers (§) refer to `contracts/api.md`.

| Criterion ID \* | Criterion Statement (Given / When / Then) \* | Criterion Type \* | Testable? (Y/N) \* | Test(s) Covering It \* | Verified Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `AC1` | Given a running service and a seeded caller, When they `POST /expenses` with a valid body (§7), Then the response is `201` with an Expense object (§8) whose `amount`, `currency`, `category` and `description` equal the request values exactly, `submitter_id` is the caller, `status` is `"pending"`, `id` is an integer greater than every earlier expense id, and `amount_usd` is the amount times the seed `fx_to_usd` rate rounded ROUND_HALF_UP to two places (e.g. `"925.93"` EUR → `"1000.00"`, `"10.05"` INR → `"0.12"`). | `Deterministic` | `Y` | `See TP-SPEC-001` | `[Pending Gate 3]` |
| `AC2` | Given a seeded caller, When they `POST /expenses` with an `amount` that is not a money string greater than zero (any amount case in Appendix B §B.3), Then the response is `422` with body `{"error": {"code": "validation_error", "message": <string>, "field": "amount"}}`, and the caller's `GET /expenses` list is unchanged. | `Deterministic` | `Y` | `See TP-SPEC-001` | `[Pending Gate 3]` |
| `AC3` | Given a seeded caller and an otherwise valid body, When `currency`, `category` or `description` breaks its rule in §7 (cases in Appendix B §B.3), or the body is not a JSON object, Then the response is `422` `validation_error` with `field` naming that field (the first in the order `amount`, `currency`, `category`, `description` when several are invalid; `null` for a non-object body), and nothing is stored. | `Deterministic` | `Y` | `See TP-SPEC-001` | `[Pending Gate 3]` |
| `AC4` | Given a running service, When any of `POST /expenses`, `GET /expenses`, `GET /expenses/{id}` or `GET /expenses/{id}/audit` is called with `X-User-Id` missing, empty, or not exactly a seeded user id, Then the response is `401` with `error.code` `"unauthenticated"` and `field` `null`, even when the body is also invalid or the expense does not exist; and `GET /health` without the header returns `200` `{"status": "ok"}`. | `Deterministic` | `Y` | `See TP-SPEC-001` | `[Pending Gate 3]` |
| `AC5` | Given expenses submitted by two different users, When either calls `GET /expenses`, Then the response is `200` `{"items": [...]}` holding exactly that caller's expenses in ascending `id` order; a user with none gets `{"items": []}`. | `Deterministic` | `Y` | `See TP-SPEC-001` | `[Pending Gate 3]` |
| `AC6` | Given an expense submitted by user A, When A calls `GET /expenses/{id}`, Then the response is `200` with the same Expense object returned at submission; When any other seeded user calls it, or anyone calls it with an id that does not exist or is not in exact decimal form (`abc`, `0`, `07`), Then the response is `404` with `error.code` `"not_found"`. | `Deterministic` | `Y` | `See TP-SPEC-001` | `[Pending Gate 3]` |
| `AC7` | Given a newly submitted expense, When its submitter calls `GET /expenses/{id}/audit`, Then the response is `200` with exactly one event `{"seq": 1, "event": "submitted", "actor_id": <submitter>, "from_status": null, "to_status": "pending", "at": <timestamp §6.4>}`; a failed submission records no event; and any other user, or a non-existent id, gets `404 not_found`. | `Deterministic` | `Y` | `See TP-SPEC-001` | `[Pending Gate 3]` |
