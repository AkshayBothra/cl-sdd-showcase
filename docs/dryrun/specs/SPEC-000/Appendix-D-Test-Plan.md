# Appendix D — Test Plan: TP-SPEC-000

| Field | Value |
| :--- | :--- |
| **Test plan ID / spec \*** | `TP-SPEC-000` (links to `SPEC-000`) |
| **Feature area \*** | `platform` |
| **Criteria covered \*** | `AC1–AC2` |
| **Unit tests \*** | Response bodies of both handlers — AC1, AC2. |
| **Integration tests \*** | Both endpoints over HTTP against the running service, with and without an `X-User-Id` header — AC1, AC2. |
| **E2E tests \*** | Start the service with the contract start command on a fresh database and call both endpoints — AC1, AC2. |
| **Edge cases \*** | Query string on `GET /ping`; unknown `X-User-Id` value — AC1, AC2. |
| **Negative cases \*** | `{"pong": "true"}` (string) must not be accepted as correct — AC2. |
| **Test data \*** | `seed/org.json` as shipped; a fresh `--db` file per run. |
| **Environments / suites \*** | `Unit -> fast suite; Integration -> integration suite; E2E -> E2E suite` (all run with `python -m pytest`) |
| **Entry into the bed \*** | `tests/` — committed with the implementation |
