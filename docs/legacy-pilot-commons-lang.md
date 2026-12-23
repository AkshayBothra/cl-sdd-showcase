# CL-SDD Legacy Pilot — Apache Commons Lang

Date: 2026-12-23. Nothing published. Repo: apache/commons-lang (depth-1 clone, main). JDK Temurin 21 (downloaded, no java/mvn in env; full Maven suite not run — compile + standalone harnesses only).

## Design
Same brownfield spec both arms (SPEC.md): add `StringUtils.maskMiddle(str, showStart, showEnd, mask)` — null, negatives→IAE, code-point semantics, never split surrogate pairs, existing behavior unchanged. Characterization: existing abbreviateMiddle/wrap pinned. Blind referee: 15 held-out checks (referee/Referee.java), neither arm read it. Arms run in parallel by separate agents, same start time.
Note: referee initially had 2 arithmetic errors (emoji hidden-count), caught because both arms failed identically; corrected and re-run — disclosed, not hidden.

## Results
| Measure | Plain | CL-SDD tiered |
|---|---|---|
| Referee defects | 0/15 fail | 0/15 fail |
| Wall time | ~25s | ~100s (~4x) |
| Files/artifacts | 1 file +44 lines | +54 lines code, traceability, characterization+clause tests (57 checks), blind-verifier checklist, gates sign-off, JUnit mirror |
| Characterization | none formal | 25 checks pre+post, green |
| Ambiguity surfaced | none | A1 null-vs-negative order documented, 4 more ambiguities explicit |

## Verdict
Tie on quality again, ~4x time — consistent with showcase null result. CL-SDD bought auditability: ambiguity log, characterization proof, traceability. On a small additive spec in a well-tested legacy class, plain agent already handles surrogate/overflow traps. CL-SDD value case remains high-risk/regulated/audit-required changes, not routine legacy feature work. N=1 spec, 1 run/arm — directional only, not proof either way. Next pilot worth doing: multi-file behavioral change with regression risk (e.g., DateUtils parsing), 3 runs/arm, real Maven suite as referee.
