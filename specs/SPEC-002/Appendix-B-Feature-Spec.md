# Appendix B — Feature Spec: SPEC-002 — Approve and reject expenses within approval limits

| Field | Value |
| :--- | :--- |
| **Spec ID / title \*** | `SPEC-002 — Approve and reject expenses within approval limits` |
| **Status \*** | `Ready for Gate 1` |
| **Version \*** | `1.0` |
| **Intake ID \*** | `INT-002` |
| **Author / product owner \*** | `Author: Expense platform team; Product owner: Finance operations lead` |
| **Problem and goal \*** | Submitted expenses have no approval step. When shipped, each expense is routed to the submitter's manager; a manager approves it only if the expense's exact USD amount is within their seeded approval limit, otherwise their approval passes it up to their own manager; nobody acts on their own expense; only people in the submitter's management chain can see it; and every change is in the expense's history. |
| **Users / actors \*** | Submitters (any seeded user); approvers (users in a submitter's management chain, per `manager_id` in `seed/org.json`); finance and audit, who read histories. |
| **Scope \*** | Everything in `contracts/SPEC-002-delta.md`: meaning of `manager_id` and `approval_limit_usd`; statuses `pending`/`approved`/`rejected`; error codes `forbidden` (403) and `invalid_state` (409); Expense fields `current_approver_id` and `rejection_reason`; routing at submission; widened visibility; `POST /expenses/{id}/approve`; `POST /expenses/{id}/reject`; `GET /approvals`; events `escalated`, `approved`, `rejected` and event fields `assigned_to` and `reason`. All behaviour of `contracts/api.md` not changed by the delta stays as it is. |
| **Non-scope \*** | Changing an expense after submission; withdrawing an expense; delegation or out-of-office routing; changing users or limits at runtime; notifications; payment. |
| **User flow \*** | See B.1 below. |
| **Functional requirements \*** | See B.2 below (FR1–FR7). |
| **Acceptance criteria \*** | `AC1`–`AC7` (See Appendix C) |
| **Edge and negative cases \*** | See B.3 below. |
| **Non-functional requirements** | Limit comparisons use the exact USD amount (`contracts/api.md` §6.3), never the rounded `amount_usd`. A failed request changes nothing and records no event. |
| **Threat Model & Data Flow Boundary \*** | Trust boundary is the HTTP interface; `X-User-Id` is trusted as identity. Abuse cases: approving one's own expense (403); approving above one's limit (escalates instead); acting on an expense routed to someone else (403); discovering expenses outside one's chain (404, indistinguishable from not found); approving or rejecting twice (409); rounding tricks at the limit boundary (exact comparison). |
| **Security Fitness Functions** | `SEC-FF-01`: an expense reaches `approved` only through an approve call by its current approver who is within limit. `SEC-FF-02`: no user ever approves or rejects an expense they submitted. `SEC-FF-03`: every status or approver change has exactly one history event. |
| **Dependencies** | SPEC-001 (submission, reading, history). `seed/org.json` fields `manager_id` and `approval_limit_usd`. |
| **Feature area \*** | `approvals` |
| **ADRs touched \*** | `None` |
| **Interface Contracts** | `contracts/api.md`, `contracts/SPEC-002-delta.md` |
| **Context Manifest & Token Budget \*** | `app/**` |
| **Domain Overlay Profile** | `None` |
| **Max Agent Retry Budget \*** | `2 cycles (Tier 1)` |
| **GRC Addendum ID** | `None` |
| **Test plan \*** | `TP-SPEC-002` |
| **Rollout notes** | `None: the release starts from an empty database.` |
| **Amendment history \*** | `1.0 — 2026-12-06 — Initial draft` |

## B.1 User flow

1. An employee submits an expense (SPEC-001). It is `pending` and its current approver is the
   employee's manager.
2. The manager sees it in `GET /approvals` and calls `POST /expenses/{id}/approve`:
   - within limit → `approved`;
   - not within limit → passed to the manager's own manager, still `pending` (escalation).
   The new current approver repeats step 2.
3. Instead, the current approver may call `POST /expenses/{id}/reject` with a reason →
   `rejected`.
4. The submitter and anyone in the submitter's management chain can read the expense and its
   history (`GET /expenses/{id}`, `GET /expenses/{id}/audit`).

Alternate and error flows (check order is exactly that of `contracts/SPEC-002-delta.md` §D6):
`401` identity → `404` not visible → `403` caller is the submitter → `409` not pending →
`403` caller is not the current approver → `422` invalid reject reason → `403` approve by a
caller not within limit who has no manager.

## B.2 Functional requirements

Section numbers refer to `contracts/SPEC-002-delta.md`.

- **FR1** — Routing at submission and the new Expense fields (§D3, §D4).
- **FR2** — Visibility widened to the submitter's management chain (§D5).
- **FR3** — Approve within limit finalises the expense as `approved` (§D6).
- **FR4** — Approve not within limit escalates to the caller's manager; with no manager it is
  refused with `403` (§D6).
- **FR5** — Reject by the current approver with a valid reason (§D6).
- **FR6** — Check order and error responses for approve and reject (§D6).
- **FR7** — `GET /approvals` and the history events and fields of §D7.

## B.3 Edge and negative cases

- Exact USD amount equal to the approver's limit → approved. One cent above → escalated.
- A limit compared through currency conversion: e.g. an approver with limit `"5000.00"`
  approving `"4629.63"` EUR (exact `5000.0004`) escalates; `"4629.62"` EUR (exact `4999.9896`)
  is approved. The first escalates even though its displayed `amount_usd` is `"5000.00"`,
  equal to the limit.
- An approver with limit `"0"` always escalates.
- An expense passed up several levels (each escalation is one event).
- An expense whose submitter has no manager: `current_approver_id` `null`; every approve or
  reject attempt fails (`403`) except where an earlier check applies.
- A user with no manager who is not within limit calls approve → `403`, nothing changes.
- The manager who escalated an expense tries to approve or reject it again → `403`.
- A higher manager acts before the expense reaches them → `403`.
- Approve or reject an already `approved` or `rejected` expense → `409`, even by the user who
  finalised it.
- The submitter approves or rejects their own expense, in any status → `403`.
- A peer or a subordinate of the submitter (not in the chain) → `404` on read, history,
  approve and reject.
- Reject with `{}`, `{"reason": ""}`, `{"reason": "   "}`, `{"reason": null}`, a 501-character
  reason or a non-string reason → `422`, `field: "reason"`; an empty body, a body that is not
  JSON, or a JSON value that is not an object → `422`, `field: null`.
