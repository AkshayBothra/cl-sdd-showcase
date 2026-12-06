# Appendix D — Test Plan: TP-SPEC-001

Tagging rule: every test covering a criterion carries the tag `SPEC-001-AC#` (name, docstring or comment); `cl-sdd trace SPEC-001` fails on untagged criteria.

| Field | Value |
| :--- | :--- |
| **Test plan ID / spec \*** | `TP-SPEC-001` (links to `SPEC-001`) |
| **Feature area \*** | `expenses` |
| **Criteria covered \*** | `AC1–AC7` |
| **Unit tests \*** | Money parsing and formatting boundaries (`"0.01"`, `"999999999.99"`, every invalid amount in Appendix B §B.3); USD conversion and ROUND_HALF_UP display rounding for each currency — AC1, AC2. |
| **Integration tests \*** | Each endpoint over HTTP against the running service: response codes, bodies and error shape of `contracts/api.md` — AC1–AC7. |
| **E2E tests \*** | Start the service with the contract start command on a fresh database; submit, list, read and read history as two different users — AC1, AC5, AC6, AC7. |
| **Edge cases \*** | Description of exactly 500 and 501 code points; several invalid fields at once; restart with the same `--db` keeps expenses — AC1, AC3, AC5. |
| **Negative cases \*** | Missing, empty, wrong-case and unknown `X-User-Id`; another user's expense; malformed ids — AC4, AC6, AC7. |
| **Adversarial tests (verifier)** | |
| **Test data \*** | `seed/org.json` as shipped; a fresh `--db` file per test module. |
| **Environments / suites \*** | `Unit -> fast suite; Integration -> integration suite; E2E -> E2E suite` (all run with `python -m pytest`) |
| **Entry into the bed \*** | `tests/` — committed with the implementation |
