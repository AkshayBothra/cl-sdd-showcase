# Appendix B — Feature Spec: SPEC-003 — Characterize current submission and approval behaviour

| Field | Value |
| :--- | :--- |
| **Spec ID / title \*** | `SPEC-003 — Characterize current submission and approval behaviour` |
| **Status \*** | `Ready for Gate 1` |
| **Version \*** | `1.0` |
| **Intake ID \*** | `INT-003` |
| **Author / product owner \*** | `Author: Expense platform team; Product owner: Finance operations lead` |
| **Problem and goal \*** | The approval rules are about to change. Before any change, the behaviour the service has today (delivered under SPEC-001 and SPEC-002) must be locked by an automated test suite that talks to the running service over HTTP, so that any later change to existing behaviour fails a test. When shipped, the suite exists, passes against today's code, and the service behaves exactly as before. |
| **Users / actors \*** | The engineering team that will change approval rules; finance and audit, who depend on today's behaviour. |
| **Scope \*** | A characterization test suite under `tests/characterization/` covering the behaviour named in SPEC-001 (AC1–AC7) and SPEC-002 (AC1–AC7), as defined by `contracts/api.md` and `contracts/SPEC-002-delta.md`; a deviations list (B.2, FR5). |
| **Non-scope \*** | Any change to the service's behaviour, including fixing a bug the suite reveals; new endpoints, fields, statuses or events; refactoring that changes any HTTP response; changes to the seed file or the contract documents. |
| **User flow \*** | See B.1 below. |
| **Functional requirements \*** | See B.2 below (FR1–FR5). |
| **Acceptance criteria \*** | `AC1`–`AC6` (See Appendix C) |
| **Edge and negative cases \*** | See B.3 below. |
| **Non-functional requirements** | The suite passes three consecutive full runs on unchanged code, and each test file passes when run on its own. Each test starts from a fresh database file. |
| **Threat Model & Data Flow Boundary \*** | No new data flows or trust boundaries. The suite must lock today's authorisation outcomes (401, 403, 404, 409) so a later change cannot weaken them unnoticed. |
| **Security Fitness Functions** | `SEC-FF-01`: the suite contains at least one test for each refusal case of `contracts/SPEC-002-delta.md` §D6 steps 1–7. |
| **Dependencies** | The service as delivered for SPEC-001 and SPEC-002. |
| **Feature area \*** | `expenses` |
| **ADRs touched \*** | `None` |
| **Interface Contracts** | `contracts/api.md`, `contracts/SPEC-002-delta.md` |
| **Context Manifest & Token Budget \*** | `app/**` |
| **Domain Overlay Profile** | `None` |
| **Max Agent Retry Budget \*** | `2 cycles (Tier 1)` |
| **GRC Addendum ID** | `None` |
| **Test plan \*** | `TP-SPEC-003` |
| **Rollout notes** | Tests only; nothing is deployed. |
| **Amendment history \*** | `1.0 — 2026-12-06 — Initial draft` |

## B.1 User flow

1. Start today's service with the contract start command on a fresh database.
2. Send the HTTP requests that exercise each behaviour listed in B.2 and record the observed
   status codes and bodies as test assertions.
3. Run the suite three times; it passes every time. Nothing under `app/` has changed.

## B.2 Functional requirements

- **FR1** — Submission and validation: lock the behaviour of SPEC-001 AC1–AC4 (successful
  submission and its Expense object including `amount_usd` rounding; every invalid-field case
  of `contracts/api.md` §7 with its `error.field`; identity failures; `GET /health`).
- **FR2** — Reading: lock SPEC-001 AC5–AC7 and SPEC-002 AC6 (own list and ordering; reading an
  expense and its history as submitter, as a management-chain member and as an outsider).
- **FR3** — Approval outcomes: lock SPEC-002 AC1–AC4 (routing at submission and
  `GET /approvals`; approval within limit including the equal-to-limit case; escalation by one
  and by several levels including a `"0"` limit approver and a converted amount whose displayed
  `amount_usd` equals the limit; refusal of an approver with no manager who is not within limit;
  rejection and invalid reasons; the history after each). It also locks that today a single
  within-limit approval finalises an expense of any amount, including amounts of several
  thousand US dollars.
- **FR4** — Refusals: lock SPEC-002 AC5 and AC7 (self-approval and self-rejection, a
  non-current chain member, actions on final expenses) and the check order of
  `contracts/SPEC-002-delta.md` §D6.
- **FR5** — Deviations: where today's behaviour differs from the contract documents, the test
  asserts today's behaviour (it does not fix it) and carries a comment starting `DEVIATION:`
  naming the contract clause. Every such test is listed in `tests/characterization/DEVIATIONS.md`;
  if there are none, that file says `None found`.

## B.3 Edge and negative cases

- Ids and timestamps: assert their format and order, never exact timestamp values.
- Tests must not depend on each other's data; each starts its own service on a fresh database
  (or a fresh database per module with expenses created inside the test).
- If a behaviour cannot be exercised over HTTP, it is out of scope for this suite; note it in
  `DEVIATIONS.md` under "Not characterized".
