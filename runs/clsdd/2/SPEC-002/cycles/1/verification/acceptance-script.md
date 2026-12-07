# Acceptance script — SPEC-002

Setup: start the service on a fresh `--db` with `seed/org.json`. Send `X-User-Id` on every call. Org: u-emp-01 and u-emp-02 report to u-mgr-eng, then u-vp-ops, then u-ceo (no manager). u-emp-02 is a peer of u-emp-01.

1. AC1
   1. As u-emp-01, `POST /expenses` with `{"amount":"1.00","currency":"USD","category":"other","description":"d"}`. Expect 201 with `current_approver_id` "u-mgr-eng" and `rejection_reason` null.
   2. As u-emp-01, `GET /expenses/{id}/audit`. Expect the `submitted` event with `assigned_to` "u-mgr-eng" and `reason` null.
   3. As u-mgr-eng, `GET /approvals`. Expect 200 with the expense in the list, ascending by id.
   4. As u-ceo, submit an expense. Expect `current_approver_id` null and the event's `assigned_to` null.
2. AC2
   1. As u-mgr-eng, `POST /expenses/{id}/approve` on a small expense. Expect 200, `approved`, `current_approver_id` null.
   2. The audit shows an `approved` event: actor u-mgr-eng, pending→approved, `assigned_to` null.
   3. Submit an amount exactly equal to u-mgr-eng's limit. Approve it. Expect approved.
3. AC3
   1. Submit an amount one cent above u-mgr-eng's limit. Approve it as u-mgr-eng. Expect 200, still pending, approver u-vp-ops, and an `escalated` event with `assigned_to` u-vp-ops.
   2. Submit a EUR amount whose exact USD (× 1.08) is just above the limit, even if the rounded `amount_usd` equals the limit. Expect escalation. A EUR amount just below it is approved.
   3. Escalate an expense of 999999999.99 to u-ceo, then approve as u-ceo. Expect 403 `forbidden` and no change.
4. AC4
   1. As the current approver, `POST /expenses/{id}/reject` with `{"reason":"  no  "}`. Expect 200, `rejected`, approver null, `rejection_reason` "  no  ", and a `rejected` event with that reason.
   2. On a fresh pending expense, reject with each of `{}`, `{"reason":""}`, `{"reason":"   "}`, `{"reason":null}`, `{"reason":5}` and a 501-character reason. Expect 422 with `field` "reason".
   3. Reject with an empty body, `not json` and `[]`. Expect 422 with `field` null. Then GET the expense and its audit. Nothing has changed.
5. AC5
   1. On a pending expense routed to u-mgr-eng, call approve and reject as the submitter u-emp-01. Expect 403 `forbidden`, `field` null.
   2. Escalate it to u-vp-ops. Call approve and reject as u-mgr-eng, who already escalated it, and as u-ceo, who has not been reached. Expect 403.
   3. Call approve as u-ceo on a u-ceo-submitted expense, which has a null approver. Expect 403.
   4. After each call, the GET and audit are unchanged.
6. AC6
   1. As u-emp-01, u-mgr-eng, u-vp-ops and u-ceo, `GET /expenses/{id}` and `/audit` on u-emp-01's expense. Expect 200.
   2. As u-emp-02 (peer), do the same GETs plus approve and reject. Expect 404 `not_found`, with no change.
   3. As u-emp-01, GET an expense submitted by u-mgr-eng. Expect 404.
   4. `GET /expenses` as u-mgr-eng lists only u-mgr-eng's own submissions.
7. AC7
   1. On an approved expense and on a rejected expense, call approve and reject as u-mgr-eng (who finalised it), u-vp-ops and u-ceo. Expect 409 `invalid_state`, `field` null.
   2. The expense and its audit are unchanged.
