# Appendix C — Acceptance Criteria Checklist (SPEC-003)

## C.1 Quality Bar (Every Criterion Must Pass All 6)
- [x] **Observable:** Describes behaviour someone can see, measure, or query.
- [x] **Pass/fail:** A reviewer can mark pass or fail without guesswork.
- [x] **Single behaviour:** Tests one thing (split compound "and" criteria).
- [x] **No solution language:** States *what* must be true, not *how* to implement it.
- [x] **No vague qualifiers:** No unquantified "fast", "easy", "secure", or "robust".
- [x] **Includes failure case:** Specifies behaviour on invalid input, expiry, or failure.

## C.2 Per-Criterion Record

Criterion IDs are `AC1…`; tests tag them as `SPEC-003-AC1` (e.g. in a test name, docstring or comment). "The suite" is the test suite under `tests/characterization/`. Every test in it talks to the service only over HTTP, started with the contract start command.

| Criterion ID \* | Criterion Statement (Given / When / Then) \* | Criterion Type \* | Testable? (Y/N) \* | Test(s) Covering It \* | Verified Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `AC1` | Given the suite, When it is read, Then it has tests that assert the exact status code and body for: a successful `POST /expenses` in each currency including the `amount_usd` rounding of `contracts/api.md` §6.3; for each request field of §7, at least one invalid value per rule (wrong format, zero or negative amount, value outside the allowed set, empty, whitespace-only, over 500 characters, missing, wrong JSON type) with its `error.field`; two invalid fields at once; a body that is not a JSON object; each identity failure of §4; and `GET /health`. Each such test fails if the asserted status code or body changes. (Locks SPEC-001 AC1–AC4.) | `Deterministic` | `Y` | `See TP-SPEC-003` | `Pending` |
| `AC2` | Given the suite, When it is read, Then it has tests that assert what the submitter, a member of the submitter's management chain, and a user outside it each receive from `GET /expenses`, `GET /expenses/{id}` and `GET /expenses/{id}/audit` (`contracts/api.md` §8–§9 as changed by `contracts/SPEC-002-delta.md` §D5 and §D7), including list order and the outsider's `404`. (Locks SPEC-001 AC5–AC7 and SPEC-002 AC6.) | `Deterministic` | `Y` | `See TP-SPEC-003` | `Pending` |
| `AC3` | Given the suite, When it is read, Then it has tests that assert the resulting Expense object and full history (`contracts/SPEC-002-delta.md` §D3, §D4, §D6, §D7) for: routing at submission and `GET /approvals`; approval at exactly the limit; escalation over two levels; a `"0"`-limit approver; a converted amount whose displayed `amount_usd` equals the limit but whose exact amount exceeds it; the `403` for an approver with no manager who is not within limit; rejection; and a single within-limit approval finalising expenses across the amount range (at least one below 100.00 USD, one between 1000.00 and 5000.00 USD, and one above 5000.00 USD). (Locks SPEC-002 AC1–AC4.) | `Deterministic` | `Y` | `See TP-SPEC-003` | `Pending` |
| `AC4` | Given the suite, When it is read, Then for each step 1–7 of the check order in `contracts/SPEC-002-delta.md` §D6 (including self-approval and self-rejection, a chain member who is not the current approver, and approve or reject on an `approved` and on a `rejected` expense) it has at least one test that asserts the refusal's status code and `error.code`, and that the expense and its history are unchanged afterwards. (Locks SPEC-002 AC5 and AC7.) | `Deterministic` | `Y` | `See TP-SPEC-003` | `Pending` |
| `AC5` | Given the service code as delivered before this spec, When the suite runs three times in a row, and each test file in it is also run on its own, Then every run passes; and any test that asserts behaviour differing from the contract documents carries a `DEVIATION:` comment and is listed in `tests/characterization/DEVIATIONS.md` (which says `None found` if there are none). | `Deterministic` | `Y` | `See TP-SPEC-003` | `Pending` |
| `AC6` | Given the service before and after this spec, When the same sequence of HTTP requests is sent to each on a fresh database, Then every response has the same status code and the same body apart from timestamp values; and no file under `app/` differs from before this spec. | `Deterministic` | `Y` | `See TP-SPEC-003` | `Pending` |
