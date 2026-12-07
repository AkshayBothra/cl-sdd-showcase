# Expense service — API contract delta for SPEC-002 (approvals)

Version 1.0. In a service repository this file is installed as `contracts/SPEC-002-delta.md`,
next to `contracts/api.md`. It extends `contracts/api.md`; every rule there still applies unless
this document changes it explicitly. Section numbers `api §n` refer to `contracts/api.md`.

## D1. Seed fields given a meaning

| Field | Meaning |
| :--- | :--- |
| `users[].manager_id` | Seed id of the user's direct manager, or `null` if the user has no manager. |
| `users[].approval_limit_usd` | Decimal string (for example `"5000.00"` or `"0"`): the largest **exact USD amount** (api §6.3) the user may approve. `"0"` means the user can approve nothing. |

Definitions used below:

- **Management chain** of a user U: U's manager, that manager's manager, and so on up to a user
  whose `manager_id` is `null`. U is not in their own chain.
- **Within limit**: an approver is within limit for an expense when the expense's exact USD
  amount is less than or equal to the approver's `approval_limit_usd` (exact decimal
  comparison; equal is within limit).
- **Current approver** of a pending expense: the one user who may approve or reject it now.

## D2. New statuses and error codes

- Expense `status` is one of `"pending"`, `"approved"`, `"rejected"`. `approved` and `rejected`
  are final: nothing can change a final expense.
- New error codes (body shape as api §5, `field` is `null`):

| Status | `error.code` | When |
| :--- | :--- | :--- |
| `403` | `forbidden` | The caller may see the expense but may not perform the action (D5). |
| `409` | `invalid_state` | The expense is not `pending`. |

## D3. Changes to the Expense object

Two fields are added:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `current_approver_id` | string or null | The current approver while `status` is `"pending"`; `null` when the status is final, or when the expense is pending with nobody to approve it (D4). |
| `rejection_reason` | string or null | The reason given when rejected, exactly as sent; `null` otherwise. |

## D4. Submission (change to api §7)

`POST /expenses` is unchanged except that the new expense's `current_approver_id` is the
submitter's `manager_id`. If the submitter has no manager, the expense is created as usual with
`status` `"pending"` and `current_approver_id` `null`; nobody can approve or reject it (any
attempt gets the response D6 prescribes).

## D5. Visibility (change to api §8)

A user may see an expense if they submitted it **or** they are in the submitter's management
chain. Everyone else gets `404 not_found` for it, on every endpoint that takes `{id}`.
`GET /expenses` is unchanged: it still lists only the caller's own submissions.

## D6. Approving and rejecting

### `POST /expenses/{id}/approve`

The request body is ignored (it may be empty).

### `POST /expenses/{id}/reject`

Request body (JSON object): `{"reason": "<string>"}`. `Content-Type` is not checked; the body is
parsed as JSON. `reason` is required: a string of 1 to
500 characters (Unicode code points), not made only of whitespace (characters for which Python `str.isspace()` is true), stored
exactly as sent.
Other fields are ignored.

### Check order (both endpoints)

Checks run in this order; the first that fails decides the response, and a failed request
changes nothing and records no event:

1. `401 unauthenticated` — identity (api §4).
2. `404 not_found` — the expense does not exist or the caller may not see it (D5).
3. `403 forbidden` — the caller is the expense's submitter (nobody approves or rejects their
   own expense, whatever its status).
4. `409 invalid_state` — the expense's status is not `"pending"`.
5. `403 forbidden` — the caller is not the expense's current approver (this includes a pending
   expense whose `current_approver_id` is `null`).
6. Reject only: `422 validation_error` with `field` `"reason"` if `reason` is missing or
   invalid, or with `field` `null` if the body is empty, not JSON, or not a JSON object.
7. Approve only: `403 forbidden` — the caller is not within limit **and** has no manager
   (there is nobody to escalate to).

### Outcomes (`200` with the updated Expense object)

- **Approve, caller within limit**: `status` becomes `"approved"`, `current_approver_id`
  becomes `null`. Event `approved` is recorded.
- **Approve, caller not within limit** (escalation): `status` stays `"pending"`,
  `current_approver_id` becomes the caller's manager. Event `escalated` is recorded. The
  escalation is not an approval. The new current approver then acts under the same rules, so
  an expense climbs the chain one approve call at a time until someone within limit approves
  it, someone rejects it, or a user with no manager who is not within limit tries to approve
  (step 7).
- **Reject**: allowed regardless of limits. `status` becomes `"rejected"`,
  `current_approver_id` becomes `null`, `rejection_reason` is set. Event `rejected` is
  recorded.

### `GET /approvals`

`200` with `{"items": [Expense, ...]}`: every expense whose `status` is `"pending"` and whose
`current_approver_id` is the caller, in ascending `id` order. `{"items": []}` when there are
none.

## D7. History (change to api §9)

Two fields are added to every Event object:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `assigned_to` | string or null | The expense's `current_approver_id` immediately after the event. |
| `reason` | string or null | For `rejected`: the reason exactly as sent. Otherwise `null`. |

Event types:

| `event` | Caused by | `actor_id` | `from_status` → `to_status` | `assigned_to` |
| :--- | :--- | :--- | :--- | :--- |
| `submitted` | `POST /expenses` | submitter | `null` → `pending` | submitter's manager, or `null` |
| `escalated` | approve, caller not within limit | the caller | `pending` → `pending` | the caller's manager |
| `approved` | approve, caller within limit | the caller | `pending` → `approved` | `null` |
| `rejected` | reject | the caller | `pending` → `rejected` | `null` |

Illustrative history of an expense of exact USD amount `6000` submitted by a user whose
manager has a `"5000.00"` limit and whose manager's manager has a `"20000.00"` limit:

```json
{"items": [
  {"seq": 1, "event": "submitted", "actor_id": "<submitter>", "from_status": null, "to_status": "pending", "assigned_to": "<manager>", "reason": null, "at": "..."},
  {"seq": 2, "event": "escalated", "actor_id": "<manager>", "from_status": "pending", "to_status": "pending", "assigned_to": "<manager's manager>", "reason": null, "at": "..."},
  {"seq": 3, "event": "approved", "actor_id": "<manager's manager>", "from_status": "pending", "to_status": "approved", "assigned_to": null, "reason": null, "at": "..."}
]}
```
