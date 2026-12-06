# Appendix B — Feature Spec: SPEC-001 — Submit and list expenses

| Field | Value |
| :--- | :--- |
| **Spec ID / title \*** | `SPEC-001 — Submit and list expenses` |
| **Status \*** | `Ready for Gate 1` |
| **Version \*** | `1.0` |
| **Intake ID \*** | `INT-001` |
| **Author / product owner \*** | `Author: Expense platform team; Product owner: Finance operations lead` |
| **Problem and goal \*** | Employees need one place to record an expense claim in the currency they paid and to check what they claimed. When shipped, any seeded user can submit a valid claim over HTTP, gets precise validation errors for an invalid one, and can list and read back their own claims and each claim's history. |
| **Users / actors \*** | Any user in `seed/org.json`, identified by the `X-User-Id` header. |
| **Scope \*** | The service start command; `GET /health`; identity via `X-User-Id`; the error body; money, currency and timestamp formats; USD conversion for display; `POST /expenses`; `GET /expenses`; `GET /expenses/{id}`; `GET /expenses/{id}/audit` with the `submitted` event. All exactly as in `contracts/api.md`. |
| **Non-scope \*** | Any review or decision on an expense; editing or deleting expenses; users other than the seeded ones; real authentication; pagination; attachments; any user interface. |
| **User flow \*** | See B.1 below. |
| **Functional requirements \*** | See B.2 below (FR1–FR7). |
| **Acceptance criteria \*** | `AC1`–`AC7` (See Appendix C) |
| **Edge and negative cases \*** | See B.3 below. |
| **Non-functional requirements** | Money is never handled as binary floating point. Data survives a restart with the same `--db`. Starts with the contract's start command and answers `GET /health` within 10 seconds of launch. |
| **Threat Model & Data Flow Boundary \*** | Trust boundary is the HTTP interface. `X-User-Id` is trusted as identity (internal network; real authentication is out of scope), but must name a seeded user. Abuse cases: reading another user's expense (must look like it does not exist: 404); submitting malformed money to cause rounding errors (rejected: 422); oversized descriptions (capped at 500 characters). |
| **Security Fitness Functions** | `SEC-FF-01`: no endpoint other than `GET /health` returns anything but 401 without a valid `X-User-Id`. `SEC-FF-02`: no response reveals an expense to a user other than its submitter. |
| **Dependencies** | `seed/org.json` (users, `fx_to_usd`). SQLite file given by `--db`. |
| **Feature area \*** | `expenses` |
| **ADRs touched \*** | `None` |
| **Interface Contracts** | `contracts/api.md` |
| **Context Manifest & Token Budget \*** | `app/**` |
| **Domain Overlay Profile** | `None` |
| **Max Agent Retry Budget \*** | `3 cycles (Tier 2)` |
| **GRC Addendum ID** | `None` |
| **Test plan \*** | `TP-SPEC-001` |
| **Rollout notes** | `None: first release of the service.` |
| **Amendment history \*** | `1.0 — 2026-12-06 — Initial draft` |

## B.1 User flow

1. The service is started with `python -m app --port <p> --db <path> --seed seed/org.json`.
2. A user sends `POST /expenses` with `X-User-Id` and a JSON body `amount`, `currency`,
   `category`, `description`. The service answers `201` with the stored expense, status
   `pending`, and records a `submitted` event.
3. The user lists their expenses with `GET /expenses`, reads one with `GET /expenses/{id}`, and
   reads its history with `GET /expenses/{id}/audit`.

Alternate and error flows:
- No or unknown `X-User-Id` → `401 unauthenticated`, before any other check.
- Invalid body → `422 validation_error` naming the first invalid field in the order `amount`,
  `currency`, `category`, `description` (`field: null` when the body is not a JSON object).
- Expense that does not exist, or belongs to another user → `404 not_found`.

## B.2 Functional requirements

All shapes, codes and formats are those of `contracts/api.md`; section numbers refer to it.

- **FR1** — Start and health: the start command of §1; `GET /health` of §2.
- **FR2** — Identity of §4 on every endpoint except `GET /health`, checked before anything else.
- **FR3** — `POST /expenses` validates the body as in §7 and §6.1–6.2 and stores a valid
  expense with status `pending`, returning `201` and the Expense object of §8.
- **FR4** — `amount_usd` is computed as in §6.3 (exact product, ROUND_HALF_UP to two places for
  display).
- **FR5** — `GET /expenses` returns only the caller's own expenses, ascending by `id` (§8).
- **FR6** — `GET /expenses/{id}` returns the expense to its submitter and `404 not_found` to
  everyone else and for ids that do not exist (§6.4, §8).
- **FR7** — `GET /expenses/{id}/audit` returns the event list of §9; a new expense has exactly
  one `submitted` event.

## B.3 Edge and negative cases

- `amount`: `"0.00"`, `"-1.00"`, `"1"`, `"1.5"`, `"1.505"`, `"01.00"`, `" 1.00"`, `"1e2"`,
  `"1000000000.00"` (ten integer digits), a JSON number `12.5`, `null`, missing → all `422`,
  `field: "amount"`. `"0.01"` and `"999999999.99"` are valid.
- `currency`: `"usd"`, `"JPY"`, `""`, missing → `422`, `field: "currency"`.
- `category`: `"Travel"`, `"food"`, missing → `422`, `field: "category"`.
- `description`: `""`, `"   "`, 501 characters, a number, missing → `422`,
  `field: "description"`. Exactly 500 characters is valid, including non-ASCII characters
  (counted as code points).
- Two invalid fields at once: the first in the order `amount`, `currency`, `category`,
  `description` is reported.
- Body `[]`, `"text"` or not JSON → `422`, `field: null`.
- Extra unknown body fields are ignored.
- `X-User-Id: U-EMP-01` (wrong case) or with surrounding spaces → `401`.
- Invalid identity together with an invalid body → `401`.
- `GET /expenses/abc`, `GET /expenses/0`, `GET /expenses/07` → `404`.
- A user with no expenses → `GET /expenses` returns `{"items": []}`.
