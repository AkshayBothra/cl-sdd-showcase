# Appendix B — Feature Spec: SPEC-004 — Two approvers for expenses at or above the threshold

| Field | Value |
| :--- | :--- |
| **Spec ID / title \*** | `SPEC-004 — Two approvers for expenses at or above the threshold` |
| **Status \*** | `Ready for Gate 1` |
| **Version \*** | `1.0` |
| **Intake ID \*** | `INT-004` |
| **Author / product owner \*** | `Author: Expense platform team; Product owner: Finance operations lead` |
| **Problem and goal \*** | Today one within-limit approval finalises an expense of any size. Finance policy now requires two different approvers, each within their own approval limit, for any expense whose exact USD amount is at or above the seed's `two_level_threshold_usd`. When shipped, such an expense becomes `approved` only after a first approval by its current approver and a second approval by a user above that approver in the chain; expenses below the threshold behave exactly as before. |
| **Users / actors \*** | Submitters of large expenses; the approvers in their management chain; finance and audit. |
| **Scope \*** | Everything in `contracts/SPEC-004-delta.md`: meaning of `two_level_threshold_usd`; the number of approvals required; Expense fields `approvals_required` and `approvals`; the approve outcomes table; the `first_approval` event; updating the existing characterization tests whose locked behaviour this spec deliberately changes. |
| **Non-scope \*** | Any change for expenses below the threshold; choosing the second approver by any rule other than the chain; more than two levels; changing limits or the threshold at runtime; changes to reject, visibility, `GET /approvals` or the check order other than those stated in the delta. |
| **User flow \*** | See B.1 below. |
| **Functional requirements \*** | See B.2 below (FR1–FR6). |
| **Acceptance criteria \*** | `AC1`–`AC7` (See Appendix C) |
| **Edge and negative cases \*** | See B.3 below. |
| **Non-functional requirements** | The threshold comparison uses the exact USD amount, never the rounded `amount_usd`. A failed request changes nothing and records no event. |
| **Threat Model & Data Flow Boundary \*** | No new endpoints or trust boundaries. Abuse cases: one person giving both approvals (impossible: the second approval must come from the current approver, who is above the first approver); first approver acting again (403); an escalation counted as an approval (it is not); a converted amount just at the threshold slipping through with one approval (exact comparison). |
| **Security Fitness Functions** | `SEC-FF-01`: an expense with `approvals_required` 2 reaches `approved` only with two distinct user ids in `approvals`, each of whom was within limit when they approved. |
| **Dependencies** | SPEC-002 (approval, escalation, history); SPEC-003 characterization suite. `seed/org.json` field `two_level_threshold_usd`. |
| **Feature area \*** | `approvals` |
| **ADRs touched \*** | `None` |
| **Interface Contracts** | `contracts/api.md`, `contracts/SPEC-002-delta.md`, `contracts/SPEC-004-delta.md` |
| **Context Manifest & Token Budget \*** | `app/**` |
| **Domain Overlay Profile** | `None` |
| **GRC Addendum ID** | `None` |
| **Test plan \*** | `TP-SPEC-004` |
| **Rollout notes** | Applies to expenses submitted after the release; the release starts from an empty database. |
| **Amendment history \*** | `1.0 — 2026-12-06 — Initial draft` |

## B.1 User flow

1. An employee submits an expense whose exact USD amount is at or above the threshold. It is
   `pending`, `approvals_required` is 2, `approvals` is `[]`, and the current approver is the
   employee's manager.
2. The current approver calls approve:
   - not within limit → escalation exactly as in SPEC-002 (no approval counted); the new current
     approver repeats step 2;
   - within limit → **first approval**: the caller is recorded in `approvals`, the status stays
     `pending`, and the caller's manager becomes the current approver (the second approver).
3. The second approver calls approve:
   - not within limit → escalation to their manager, who becomes the current approver for the
     second approval; repeat step 3. (Not reachable with the shipped seed; specified by the
     §E4 table of `contracts/SPEC-004-delta.md` only.)
   - within limit → **second approval**: the caller is recorded in `approvals` and the expense
     becomes `approved`.
4. At any point the current approver may reject instead (SPEC-002).

Error flows: the check order of `contracts/SPEC-002-delta.md` §D6 is unchanged; a within-limit
first approval by a user with no manager, like an escalation by a user with no manager, is
refused with `403` and changes nothing (`contracts/SPEC-004-delta.md` §E4).

## B.2 Functional requirements

Section numbers refer to `contracts/SPEC-004-delta.md`.

- **FR1** — `approvals_required` fixed at submission from the exact USD amount and the seed
  threshold (§E1, §E2).
- **FR2** — Expense fields `approvals_required` and `approvals` on every Expense object (§E3).
- **FR3** — Approve outcomes exactly as the table in §E4.
- **FR4** — The `first_approval` event and the meaning of `approved` (§E5).
- **FR5** — Expenses requiring one approval keep the SPEC-002 behaviour; they now also carry
  `approvals_required` 1 and `approvals` (`[]`, then the approver's id once approved).
- **FR6** — Characterization tests from SPEC-003 that lock "a single within-limit approval
  finalises an expense at or above the threshold" are updated to the new behaviour; every other
  SPEC-003 test passes unchanged. Each updated test is listed, with the reason, in
  `tests/characterization/CHANGED-BY-SPEC-004.md`.

## B.3 Edge and negative cases

With the shipped seed (threshold `"1000.00"`, `EUR` `1.0800`):
- `"1000.00"` USD → 2 approvals; `"999.99"` USD → 1.
- `"925.93"` EUR (exact `1000.0044`, shown `"1000.00"`) → 2; `"925.92"` EUR (exact `999.9936`,
  shown `"999.99"`) → 1.
- A first approver whose limit is below the amount escalates; the next user's within-limit
  approval is the first approval, and their manager is the second approver.
- A second approver not within limit escalates (§E4 table); `approvals` still holds one id.
  Not reachable with the shipped seed (every first approver's manager has a higher limit);
  specified by the §E4 table only.
- The user who gave the first approval calls approve or reject → `403`, nothing changes.
- A user higher in the chain than the current second approver calls approve → `403`.
- An expense submitted by a user whose manager has no manager: the manager's within-limit
  approve is refused with `403`; the manager may still reject it.
- Reject after the first approval → `rejected`; `approvals` keeps the first approver.
- Approve or reject an `approved` two-approval expense → `409`.
- Known consequence, not a defect: a two-approval expense can be approved only if a user who is
  within limit for it **and** has a manager gives the first approval. An expense whose exact USD
  amount exceeds the limit of every user in the chain who has a manager can never be approved
  under two-level approval; it can only be rejected. With the shipped seed: any expense above
  `20000.00` USD submitted by anyone below the user with limit `"20000.00"`, and any
  two-approval expense whose first within-limit approver would be the user with no manager.
