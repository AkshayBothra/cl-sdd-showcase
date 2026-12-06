# Appendix A — Spec Intake / Backlog Entry (SPEC-003)

| Field | Value |
| :--- | :--- |
| **Intake ID \*** | `INT-003` |
| **Date raised \*** | `2026-12-06` |
| **Raised by \*** | `Finance operations` |
| **Problem / need \*** | The approval rules are about to change. Before changing them, the current submission and approval behaviour must be pinned by tests, so any unintended change is caught. |
| **Who is affected \*** | The engineering team changing approval rules; finance and audit, who rely on current behaviour. |
| **Value if solved \*** | A safety net: any change to existing behaviour shows up as a failing test before release. |
| **Risk if not solved** | The next change silently breaks submission, visibility or approval rules. |
| **Risk of doing it** | Low: tests only. Risk is tests that pin the wrong thing or are flaky. |
| **Size class \*** | `S` |
| **Risk Tier \*** | `Tier 1 (Regulated / High Blast Radius)` |
| **Work Classification \*** | `Legacy Characterization` |
| **Priority score / rank \*** | `3 of 4` |
| **Decision \*** | `Accept for spec` |
| **Decided by / date \*** | `Product owner — at Gate 1` |
| **Linked spec** | `SPEC-003` |
