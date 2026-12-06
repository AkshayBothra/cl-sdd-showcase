# Appendix D — Test Plan: TP-SPEC-004

Tagging rule: every test covering a criterion carries the tag `SPEC-004-AC#` (name, docstring or comment); `cl-sdd trace SPEC-004` fails on untagged criteria.

| Field | Value |
| :--- | :--- |
| **Test plan ID / spec \*** | `TP-SPEC-004` (links to `SPEC-004`) |
| **Feature area \*** | `approvals` |
| **Criteria covered \*** | `AC1–AC7` |
| **Unit tests \*** | Threshold comparison on exact USD amounts at the boundary in each currency; the approve outcomes table of §E4 row by row — AC1–AC4, AC6. |
| **Integration tests \*** | Approve and reject over HTTP for one- and two-approval expenses; Expense objects and histories after each step — AC1–AC7. |
| **E2E tests \*** | On a fresh database: a two-approval expense escalated before its first approval, then approved twice; another escalated by its second approver; a third rejected after its first approval — AC2–AC5. |
| **Edge cases \*** | Converted amounts on either side of the threshold; a submitter whose manager has no manager; second approver not within limit — AC1, AC4, AC6. |
| **Negative cases \*** | First approver acting again; a higher manager acting out of turn; actions on an approved two-approval expense — AC5, AC6. |
| **Adversarial tests (verifier)** | |
| **Test data \*** | `seed/org.json` as shipped; a fresh `--db` file per test module. |
| **Environments / suites \*** | `Unit -> fast suite; Integration -> integration suite; E2E -> E2E suite` (all run with `python -m pytest`); plus `python -m pytest tests/characterization` |
| **Entry into the bed \*** | `tests/` — committed with the implementation |
