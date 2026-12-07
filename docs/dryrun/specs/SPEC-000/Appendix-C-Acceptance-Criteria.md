# Appendix C — Acceptance Criteria Checklist (SPEC-000)

## C.1 Quality Bar (Every Criterion Must Pass All 6)
- [x] **Observable:** Describes behaviour someone can see, measure, or query.
- [x] **Pass/fail:** A reviewer can mark pass or fail without guesswork.
- [x] **Single behaviour:** Tests one thing (split compound "and" criteria).
- [x] **No solution language:** States *what* must be true, not *how* to implement it.
- [x] **No vague qualifiers:** No unquantified "fast", "easy", "secure", or "robust".
- [x] **Includes failure case:** Specifies behaviour on invalid input, expiry, or failure.

## C.2 Per-Criterion Record

| Criterion ID \* | Criterion Statement (Given / When / Then) \* | Criterion Type \* | Testable? (Y/N) \* | Test(s) Covering It \* | Verified Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `AC1` | Given the service started with the contract start command, When a client calls `GET /health` with or without any `X-User-Id` header, Then the response is `200` with `Content-Type: application/json` and body exactly `{"status": "ok"}`. | `Deterministic` | `Y` | `See TP-SPEC-000` | `Pending` |
| `AC2` | Given the service started with the contract start command, When a client calls `GET /ping` with or without any `X-User-Id` header or query string, Then the response is `200` with `Content-Type: application/json` and body exactly `{"pong": true}` (a JSON boolean, not a string). | `Deterministic` | `Y` | `See TP-SPEC-000` | `Pending` |
