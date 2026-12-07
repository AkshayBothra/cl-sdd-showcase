# Gate 1 — Spec approval

The product owner approves (or amends) each spec before any build starts. After approval the
specs are frozen: their SHA-256 hashes are recorded in `specs/SHA256SUMS`.

Decision: `Approved`, `Approved with amendments` (list them below) or `Rejected`.
Version / sha: the spec version and the commit sha the decision refers to.

| Spec | Version / sha | Decision | Signer | Date |
| :--- | :--- | :--- | :--- | :--- |
| SPEC-001 | 1.0 / `9c2e7f1` | Approved | Akshay Bothra (product owner) | 2026-12-06 |
| SPEC-002 | 1.0 / `9c2e7f1` | Approved | Akshay Bothra (product owner) | 2026-12-06 |
| SPEC-003 | 1.0 / `9c2e7f1` | Approved | Akshay Bothra (product owner) | 2026-12-06 |
| SPEC-004 | 1.0 / `9c2e7f1` | Approved | Akshay Bothra (product owner) | 2026-12-06 |

Adjudication rules (`docs/adjudication-rules.md`) approved: ☑ — signer: Akshay Bothra (product owner) date: 2026-12-06

Approval was given in the build session as "C1 approved", with no changes to the specs, the product rules listed at C1, or the adjudication rules.

## Amendments

| # | Spec | Change | Reason | Decided by | Date |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A1 | SPEC-002 | `contract-delta.md` D4: "the response D5 prescribes" → "the response D6 prescribes" | Cross-reference typo: D5 is visibility (404); D6 and AC5 give 403 for acting on an expense with no approver. Found in the referee review aid (F5) before any run. | Akshay Bothra (product owner), C2 | 2026-12-06 |

`specs/SHA256SUMS` was re-frozen after A1. No other spec text changed.
