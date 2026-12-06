# Appendix D — Test Plan: TP-SPEC-003

Tagging rule: every test covering a criterion carries the tag `SPEC-003-AC#` (name, docstring or comment); `cl-sdd trace SPEC-003` fails on untagged criteria.

| Field | Value |
| :--- | :--- |
| **Test plan ID / spec \*** | `TP-SPEC-003` (links to `SPEC-003`) |
| **Feature area \*** | `expenses` |
| **Criteria covered \*** | `AC1–AC6` |
| **Unit tests \*** | None: characterization is over HTTP only. |
| **Integration tests \*** | `tests/characterization/` — one or more HTTP tests per locked criterion of SPEC-001 and SPEC-002, each tagged `SPEC-003-AC#` and naming the criterion it locks — AC1–AC4. |
| **E2E tests \*** | Three consecutive full runs of the suite, plus each test file run on its own, against the unchanged service — AC5. A request replay comparing responses before and after this spec — AC6. |
| **Edge cases \*** | Limit boundaries through currency conversion; multi-level escalation; submitter with no manager — AC3, AC4. |
| **Negative cases \*** | Every refusal in the check order of `contracts/SPEC-002-delta.md` §D6 — AC4. |
| **Adversarial tests (verifier)** | |
| **Test data \*** | `seed/org.json` as shipped; a fresh `--db` file per test or per module. |
| **Environments / suites \*** | `Integration -> integration suite` (run with `python -m pytest tests/characterization`) |
| **Entry into the bed \*** | `tests/characterization/` — committed with this spec |
