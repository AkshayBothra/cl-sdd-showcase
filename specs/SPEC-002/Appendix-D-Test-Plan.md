# Appendix D — Test Plan: TP-SPEC-002

Tagging rule: every test covering a criterion carries the tag `SPEC-002-AC#` (name, docstring or comment); `cl-sdd trace SPEC-002` fails on untagged criteria.

| Field | Value |
| :--- | :--- |
| **Test plan ID / spec \*** | `TP-SPEC-002` (links to `SPEC-002`) |
| **Feature area \*** | `approvals` |
| **Criteria covered \*** | `AC1–AC7` |
| **Unit tests \*** | Within-limit comparison on exact USD amounts at the boundary (equal, one cent above, converted amounts whose display rounds to the limit); management chain and visibility from the seed — AC2, AC3, AC6. |
| **Integration tests \*** | Approve, reject and `GET /approvals` over HTTP; the full check order of §D6 one failing check at a time; history events after each action — AC1–AC7. |
| **E2E tests \*** | On a fresh database: an expense climbs two levels by escalation and is approved; another is rejected; histories read back by the submitter and by a manager — AC1–AC4, AC6. |
| **Edge cases \*** | Limit `"0"` approver; submitter with no manager; top-of-chain approver not within limit; repeated approve by the same user — AC1, AC3, AC5, AC7. |
| **Negative cases \*** | Self-approval and self-rejection in every status; non-current chain member; peer and subordinate of the submitter; invalid reject reasons; actions on final expenses — AC4–AC7. |
| **Adversarial tests (verifier)** | |
| **Test data \*** | `seed/org.json` as shipped; a fresh `--db` file per test module. |
| **Environments / suites \*** | `Unit -> fast suite; Integration -> integration suite; E2E -> E2E suite` (all run with `python -m pytest`) |
| **Entry into the bed \*** | `tests/` — committed with the implementation |
