# Expense service — API contract delta for SPEC-004 (two-level approval)

Version 1.0. In a service repository this file is installed as `contracts/SPEC-004-delta.md`.
It extends `contracts/api.md` and `contracts/SPEC-002-delta.md`; every rule there still applies
unless this document changes it explicitly. `api §n` refers to `contracts/api.md`, `D§n` to
`contracts/SPEC-002-delta.md`.

## E1. Seed field given a meaning

| Field | Meaning |
| :--- | :--- |
| `two_level_threshold_usd` | Money string. An expense whose **exact USD amount** (api §6.3) is greater than or equal to this value needs two approvals. |

Illustrative, with the seed's threshold `"1000.00"` and `EUR` rate `1.0800`: `"1000.00"` USD
and `"925.93"` EUR (exact `1000.0044`) need two approvals; `"999.99"` USD and `"925.92"` EUR
(exact `999.9936`) need one.

## E2. Approvals required

- When an expense is submitted, the number of approvals it requires is fixed: **2** if its exact
  USD amount is at or above `two_level_threshold_usd`, otherwise **1**. It never changes
  afterwards.
- An approval is given only by an approve call from the current approver while that approver
  is **within limit** (D§1). An escalation (D§6) is never an approval.
- An expense becomes `"approved"` only when it has collected the number of approvals it
  requires. The two approvals of a two-approval expense always come from two different users.

## E3. Changes to the Expense object

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `approvals_required` | integer | `1` or `2` (E2). |
| `approvals` | array of strings | Seed ids of the users who gave an approval, in the order given. `[]` until the first approval. Kept unchanged when the expense is later rejected. |

## E4. Approve outcomes (replaces the approve outcomes of D§6)

`POST /expenses/{id}/approve` keeps the check order of D§6 steps 1–5. Then, for the caller (the
current approver):

| Caller within limit? | Approvals already given | Required | Outcome (`200`, updated Expense) | Event |
| :--- | :--- | :--- | :--- | :--- |
| yes | 0 | 1 | `status` `"approved"`, `current_approver_id` `null`, caller appended to `approvals` | `approved` |
| yes | 0 | 2 | caller has a manager: `status` stays `"pending"`, caller appended to `approvals`, `current_approver_id` becomes the caller's manager (the **second approver**) | `first_approval` |
| yes | 0 | 2 | caller has no manager: `403 forbidden`, nothing changes, no event | — |
| yes | 1 | 2 | `status` `"approved"`, `current_approver_id` `null`, caller appended to `approvals` | `approved` |
| no | any | any | caller has a manager: escalation exactly as D§6 (`status` stays `"pending"`, `current_approver_id` becomes the caller's manager, `approvals` unchanged) | `escalated` |
| no | any | any | caller has no manager: `403 forbidden`, nothing changes, no event | — |

Consequences, stated for clarity:

- The second approver is the manager of the user who gave the first approval. If the second
  approver is not within limit, their approve call escalates to their own manager, who then
  becomes the current approver for the second approval, and so on up the chain.
- A user who gave the first approval is no longer the current approver, so any further approve
  or reject call by them gets `403 forbidden` (D§6 step 5).
- Reject (D§6) is unchanged: the current approver may reject at any point, before or after the
  first approval.
- `GET /approvals` (D§6) is unchanged; it includes expenses waiting for a second approval from
  the caller.

## E5. History (change to D§7)

One event type is added:

| `event` | Caused by | `actor_id` | `from_status` → `to_status` | `assigned_to` |
| :--- | :--- | :--- | :--- | :--- |
| `first_approval` | approve giving the first of two required approvals | the caller | `pending` → `pending` | the caller's manager |

The `approved` event now means "the final required approval was given".

Illustrative history of an expense of exact USD amount `1500` submitted by a user whose manager
(limit `"5000.00"`) reports to a user with limit `"20000.00"`:

```json
{"items": [
  {"seq": 1, "event": "submitted", "actor_id": "<submitter>", "from_status": null, "to_status": "pending", "assigned_to": "<manager>", "reason": null, "at": "..."},
  {"seq": 2, "event": "first_approval", "actor_id": "<manager>", "from_status": "pending", "to_status": "pending", "assigned_to": "<manager's manager>", "reason": null, "at": "..."},
  {"seq": 3, "event": "approved", "actor_id": "<manager's manager>", "from_status": "pending", "to_status": "approved", "assigned_to": null, "reason": null, "at": "..."}
]}
```

Its Expense object ends with `"approvals_required": 2` and
`"approvals": ["<manager>", "<manager's manager>"]`.
