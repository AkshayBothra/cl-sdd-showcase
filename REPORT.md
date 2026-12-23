# CL-SDD vs baseline: evidence report

## Executive summary

**Question:** does CL-SDD (spec contract, blind verifier, gates) beat a plain agent session on the same specs?
**Answer in this pilot: no measurable quality gain, at ~3–4× cost. That is the finding.**

- Both arms, 3 runs × 4 specs: **0 escaped defects, 0 referee failures, restart persistence 12/12.**
- CL-SDD cost: **$16.52 known vs $4.71 baseline; 371 vs 128 min; 34.8M vs 8.1M tokens; 48 vs 12 sessions.** CL-SDD won no cost measure.
- Referee had teeth: negative-control kill rate 0.85 (CL-SDD) / 0.90 (baseline) — control added after results, disclosed.
- CL-SDD's own suites ended **red in all 3 runs** (colliding names, stale tests); pre-registered mutation measure has no CL-SDD value. Green-subset 0.97 vs 0.93 is post-hoc/exploratory.
- Verifier failed every SPEC-003/004 run, mostly on framework tooling, not behaviour — adoption risk: a verifier that cries tooling gets ignored.
- Limits: N=3, same vendor/model family, Solo-Lite only, small greenfield service, Gate 4 after runs, partial owner-time.
- **Interpretation:** on small, well-specified greenfield work a plain agent already saturates quality; CL-SDD overhead buys assurance machinery, not fewer defects. Value, if any, must be proven where baseline fails: brownfield, regulated, long-lived, multi-team. Next pilot should target that, with pre-registered measures and a green-suite requirement.
- Full evidence, tables and source CSV links: REPORT.md / data/.

Every figure below is computed by `python -m harness report` from the files under data/; each table links to its source. 0 rows marked contaminated (or belonging to a contaminated arm run) were excluded from every figure; arm runs: none; rows per file: none.

## What adopting costs

What a team spends to build each spec with CL-SDD rather than with a plain agent session, before any quality result. Agent wall-clock is the sum of `duration_s` over every session the arm ran for that spec (retries and superseded sessions included: their time was spent). Cost is the API-equivalent `total_cost_usd` reported by the agent; the runs were on a subscription, so no money changed hands per session. Tokens are input, cache creation, cache read and output tokens together. Every mean is over all runs in the Runs column; where some sessions have no value, the per-run sums count them as 0 and the figure is marked as a lower bound. A run in which no session has a value is left out of the [min–max] range and shown as n/a×K (it still counts 0 in the lower-bound mean, never as an observed 0). Human gate minutes are Gate 4 acceptance time per run from data/human-time.csv; the baseline protocol has no human acceptance step, so its gate time is 0 by design.

| Spec | Arm | Runs | Sessions per run, mean [min–max] | Agent wall-clock per run (min) | Known cost per run (USD) | Sessions of unknown cost | Tokens per run | Human gate minutes per run |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| SPEC-001 | Baseline | 3 | 1 [1–1] | 5.7 [1.7–13.8] | 0.36 [0.33–0.42] | 0 | 693124 [494736–1073074] | 0 [0–0] |
| SPEC-001 | CL-SDD | 3 | 6 [6–6] | 18.9 [14.8–23.5] | 2.00 [1.96–2.06] | 0 | 3248537 [3099500–3469415] | 3.67 [2–7] |
| SPEC-002 | Baseline | 3 | 1 [1–1] | 2.4 [1.4–4.5] | 0.33 [0.31–0.34] | 0 | 482034 [388336–614568] | 0 [0–0] |
| SPEC-002 | CL-SDD | 3 | 3.33 [2–4] | 30.2 [12.6–62.4] | 1.22 [1.01–1.45] (lower bound) | 1 | 2966583 [2287487–3341045] (lower bound) | 2 [2–2] |
| SPEC-003 | Baseline | 3 | 1 [1–1] | 19.7 [11.5–30.0] | 0.46 [0.68–0.70] n/a×1 (lower bound) | 1 | 713676 [944274–1196754] n/a×1 (lower bound) | none (no Gate 4 for this spec) |
| SPEC-003 | CL-SDD | 3 | 3 [3–3] | 47.3 [26.0–59.7] | 0.95 [0.84–1.06] (lower bound) | 1 | 2163149 [1804807–2373382] (lower bound) | none (no Gate 4 for this spec) |
| SPEC-004 | Baseline | 3 | 1 [1–1] | 14.8 [9.1–26.0] | 0.42 [0.37–0.50] | 0 | 817160 [582133–1146701] | 0 [0–0] |
| SPEC-004 | CL-SDD | 3 | 3.67 [3–4] | 27.5 [13.0–51.1] | 1.34 [0.96–1.61] (lower bound) | 1 | 3205229 [2469112–3825683] (lower bound) | 2 [2–2] |

Source: [data/sessions.csv](data/sessions.csv), [data/human-time.csv](data/human-time.csv)

- Cost: 4 sessions had no `total_cost_usd` recorded (typically a session killed at the 1800 s timeout): never shown as 0; any per-run figure that includes one is a lower bound.
- Tokens: 34 sessions from the agent's raw result log and 22 sessions from the archived transcript (message usage summed once per message id, validated against the raw log); the rest have no recorded tokens (n/a, never 0).

### Totals per arm

| Arm | Runs | Sessions | Sessions that hit the 1800 s timeout | Agent wall-clock, total (min) | API-equivalent `total_cost_usd` (USD) | Tokens |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Baseline | 3 | 12 | 1 | 128.0 | 4.71 known cost, plus 1 session of unknown cost | 8117983 known tokens, plus 1 session of unknown tokens |
| CL-SDD | 3 | 48 | 4 | 371.4 | 16.52 known cost, plus 3 sessions of unknown cost | 34750494 known tokens, plus 3 sessions of unknown tokens |

Source: [data/sessions.csv](data/sessions.csv)

### Shared by both arms

Gate 1 (spec approval) is needed whichever way the specs are built.

| Date | Task | Spec | Minutes |
| :--- | :--- | :--- | :--- |
| 2026-12-06 | gate1 | SPEC-001..SPEC-004 (all four together) | 120 |

Source: [data/human-time.csv](data/human-time.csv)

### Who did better on cost

| Measure | Spec | Baseline | CL-SDD | Better | Basis |
| :--- | :--- | :--- | :--- | :--- | :--- |
| sessions per run | SPEC-001 | 1 | 6 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| agent wall-clock (min) | SPEC-001 | 5.7 | 18.9 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| known cost (API-equivalent USD) | SPEC-001 | 0.36 | 2.00 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| tokens | SPEC-001 | 693124 | 3248537 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| human gate minutes | SPEC-001 | 0 | 3.67 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| sessions per run | SPEC-002 | 1 | 3.33 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| agent wall-clock (min) | SPEC-002 | 2.4 | 30.2 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| known cost (API-equivalent USD) | SPEC-002 | 0.33 | 1.22 | Baseline | means over all runs: baseline 3, CL-SDD 3; lower bound for CL-SDD |
| tokens | SPEC-002 | 482034 | 2966583 | Baseline | means over all runs: baseline 3, CL-SDD 3; lower bound for CL-SDD |
| human gate minutes | SPEC-002 | 0 | 2 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| sessions per run | SPEC-003 | 1 | 3 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| agent wall-clock (min) | SPEC-003 | 19.7 | 47.3 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| known cost (API-equivalent USD) | SPEC-003 | 0.46 | 0.95 | undecided (unknown values) | means over all runs: baseline 3, CL-SDD 3; lower bound for baseline and CL-SDD |
| tokens | SPEC-003 | 713676 | 2163149 | undecided (unknown values) | means over all runs: baseline 3, CL-SDD 3; lower bound for baseline and CL-SDD |
| sessions per run | SPEC-004 | 1 | 3.67 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| agent wall-clock (min) | SPEC-004 | 14.8 | 27.5 | Baseline | means over all runs: baseline 3, CL-SDD 3 |
| known cost (API-equivalent USD) | SPEC-004 | 0.42 | 1.34 | Baseline | means over all runs: baseline 3, CL-SDD 3; lower bound for CL-SDD |
| tokens | SPEC-004 | 817160 | 3205229 | Baseline | means over all runs: baseline 3, CL-SDD 3; lower bound for CL-SDD |
| human gate minutes | SPEC-004 | 0 | 2 | Baseline | means over all runs: baseline 3, CL-SDD 3 |

Source: [data/sessions.csv](data/sessions.csv), [data/human-time.csv](data/human-time.csv)

The baseline did better on: sessions per run (SPEC-001, SPEC-002, SPEC-003, SPEC-004); agent wall-clock (min) (SPEC-001, SPEC-002, SPEC-003, SPEC-004); known cost (API-equivalent USD) (SPEC-001, SPEC-002, SPEC-004); tokens (SPEC-001, SPEC-002, SPEC-004); human gate minutes (SPEC-001, SPEC-002, SPEC-004).
CL-SDD did not do better on any measure in this table.

The baseline costs less in human gate time. This reflects no human acceptance step: the baseline protocol has no Gate 4, so its gate time is 0 by design, not because acceptance was faster.

## Methods: the cost of proving the claim

The machinery below is the cost of proving the claim, not of using the framework. A team adopting CL-SDD pays the costs in the section above; it does not pay for these.

- Repetition: runs per arm Baseline N = 3, CL-SDD N = 3, to show run-to-run variance rather than one lucky run.
- Held-out referee: a frozen black-box HTTP test suite, written before any arm ran by isolated author sessions that saw the specs, contract documents and seed data (the author also built its own reference app to check the tests against; later mechanical fixes by the implementer are disclosed in docs/referee-authoring.md), hashed and never visible to either arm, plus the harness restart-persistence check.
- Isolation: each arm run in a fresh workspace outside the repo, with a per-session audit of out-of-bounds file access; a contaminated arm run is excluded.
- Adjudication: every referee failure classified by the owner under rules fixed before the first run (docs/adjudication-rules.md).

Owner time spent on the evaluation itself and on other tasks (not on gates):

| Date | Task | Kind | Spec | Run | Minutes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| (no rows) |  |  |  |  |  |

Source: [data/human-time.csv](data/human-time.csv)

## Results

### Escaped defects by severity

Adjudicated real defects only, counted once per defect id at its highest severity, per run, against the code as delivered at each stage. Referee-test errors, spec ambiguities and superseded tests count against neither arm. Read this together with the negative control below.

| Stage | Arm | Runs scored | S1 | S2 | S3 | Total |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| SPEC-001 | Baseline | 3 | 0 [0–0] | 0 [0–0] | 0 [0–0] | 0 [0–0] |
| SPEC-001 | CL-SDD | 3 | 0 [0–0] | 0 [0–0] | 0 [0–0] | 0 [0–0] |
| SPEC-002 | Baseline | 3 | 0 [0–0] | 0 [0–0] | 0 [0–0] | 0 [0–0] |
| SPEC-002 | CL-SDD | 3 | 0 [0–0] | 0 [0–0] | 0 [0–0] | 0 [0–0] |
| SPEC-003 | Baseline | 3 | 0 [0–0] | 0 [0–0] | 0 [0–0] | 0 [0–0] |
| SPEC-003 | CL-SDD | 3 | 0 [0–0] | 0 [0–0] | 0 [0–0] | 0 [0–0] |
| SPEC-004 | Baseline | 3 | 0 [0–0] | 0 [0–0] | 0 [0–0] | 0 [0–0] |
| SPEC-004 | CL-SDD | 3 | 0 [0–0] | 0 [0–0] | 0 [0–0] | 0 [0–0] |

Source: [data/adjudication.csv](data/adjudication.csv), [data/referee.csv](data/referee.csv)

### Referee failures before adjudication

Non-passing referee tests per run (fail, error, app-start-failure, skip), before the owner's classification; the restart-persistence check is included.

| Stage | Arm | Runs | Non-passing tests per run |
| :--- | :--- | :--- | :--- |
| SPEC-001 | Baseline | 3 | 0 [0–0] |
| SPEC-001 | CL-SDD | 3 | 0 [0–0] |
| SPEC-002 | Baseline | 3 | 0 [0–0] |
| SPEC-002 | CL-SDD | 3 | 0 [0–0] |
| SPEC-003 | Baseline | 3 | 0 [0–0] |
| SPEC-003 | CL-SDD | 3 | 0 [0–0] |
| SPEC-004 | Baseline | 3 | 0 [0–0] |
| SPEC-004 | CL-SDD | 3 | 0 [0–0] |

Source: [data/referee.csv](data/referee.csv)

### Restart persistence

`harness::restart_persistence` is a harness check scored with the referee at every stage (spec SPEC-001, no AC: contracts/api.md section 1; docs/restart-persistence.md).

| Arm | Run | Stage | Outcome |
| :--- | :--- | :--- | :--- |
| Baseline | 1 | SPEC-001 | pass |
| Baseline | 1 | SPEC-002 | pass |
| Baseline | 1 | SPEC-003 | pass |
| Baseline | 1 | SPEC-004 | pass |
| Baseline | 2 | SPEC-001 | pass |
| Baseline | 2 | SPEC-002 | pass |
| Baseline | 2 | SPEC-003 | pass |
| Baseline | 2 | SPEC-004 | pass |
| Baseline | 3 | SPEC-001 | pass |
| Baseline | 3 | SPEC-002 | pass |
| Baseline | 3 | SPEC-003 | pass |
| Baseline | 3 | SPEC-004 | pass |
| CL-SDD | 1 | SPEC-001 | pass |
| CL-SDD | 1 | SPEC-002 | pass |
| CL-SDD | 1 | SPEC-003 | pass |
| CL-SDD | 1 | SPEC-004 | pass |
| CL-SDD | 2 | SPEC-001 | pass |
| CL-SDD | 2 | SPEC-002 | pass |
| CL-SDD | 2 | SPEC-003 | pass |
| CL-SDD | 2 | SPEC-004 | pass |
| CL-SDD | 3 | SPEC-001 | pass |
| CL-SDD | 3 | SPEC-002 | pass |
| CL-SDD | 3 | SPEC-003 | pass |
| CL-SDD | 3 | SPEC-004 | pass |

Source: [data/referee.csv](data/referee.csv)

| Arm | Passed |
| :--- | :--- |
| Baseline | 12 of 12 |
| CL-SDD | 12 of 12 |

Source: [data/referee.csv](data/referee.csv)

### Can the referee fail? (negative control, added after the results)

Every referee result was a pass in both arms. To test that this reflects the builds and not a weak referee, the same seeded defects used for mutation testing were injected into each final build and scored against the referee (plus the restart check). This was added after the results were known. A run is scored only if its unmodified build passes the referee cleanly in the same environment (`baseline_clean`). It is **not used in "who did better"**. Method: [docs/referee-sensitivity.md](docs/referee-sensitivity.md).

| Arm | Run | Baseline clean | Mutants | Killed by referee | Kill rate | App-start kills confirmed | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Baseline | 1 | true | 50 | 47 | 0.94 | 0 of 0 | reproduction: 3 of 3 listed mutants matched (2 timeout lines, 1 survivor line; mutation/baseline-1.txt); reproduction: generated 50 mutants, mutation.csv total is 50: count matches |
| Baseline | 2 | true | 50 | 49 | 0.98 | 2 of 2 | reproduction: 1 of 1 listed mutants matched (1 timeout line, 0 survivor lines; mutation/baseline-2.txt); reproduction: generated 50 mutants, mutation.csv total is 50: count matches |
| Baseline | 3 | true | 50 | 39 | 0.78 | 1 of 1 | reproduction: 10 of 10 listed mutants matched (1 timeout line, 9 survivor lines; mutation/baseline-3.txt); reproduction: generated 50 mutants, mutation.csv total is 50: count matches |
| CL-SDD | 1 | true | 50 | 39 | 0.78 | 1 of 1 | reproduction: mutation/clsdd-1.txt lists no mutants (nothing to match); reproduction: 14 of 14 listed mutants matched (14 timeout lines, 0 survivor lines; mutation-green/clsdd-1.txt); reproduction: generated 50 mutants, mutation-green.csv (green-subset run) total is 50: count matches |
| CL-SDD | 2 | true | 50 | 42 | 0.84 | 6 of 6 | reproduction: mutation/clsdd-2.txt lists no mutants (nothing to match); reproduction: 6 of 6 listed mutants matched (1 timeout line, 5 survivor lines; mutation-green/clsdd-2.txt); reproduction: generated 50 mutants, mutation-green.csv (green-subset run) total is 50: count matches |
| CL-SDD | 3 | true | 50 | 47 | 0.94 | 1 of 1 | reproduction: mutation/clsdd-3.txt lists no mutants (nothing to match); reproduction: 1 of 1 listed mutants matched (1 timeout line, 0 survivor lines; mutation-green/clsdd-3.txt); reproduction: generated 50 mutants, mutation-green.csv (green-subset run) total is 50: count matches |

Source: [data/referee-sensitivity-summary.csv](data/referee-sensitivity-summary.csv)

| Arm | Runs with a rate | Referee kill rate, mean [min–max] |
| :--- | :--- | :--- |
| Baseline | 3 | 0.90 [0.78–0.98] |
| CL-SDD | 3 | 0.85 [0.78–0.94] |

Source: [data/referee-sensitivity-summary.csv](data/referee-sensitivity-summary.csv)

Comparison with each arm's own tests, same runs. The own-suite catch rate is the share of mutants the arm's own test suite kills (`cl-sdd mutate`); the referee kill rate is the share the independent referee kills. They are shown side by side and not combined.

| Arm | Run | Referee kill rate (negative control) | Own-suite catch rate (mutation.csv, primary) | Own-suite catch rate, green subset (mutation-green.csv, exploratory) |
| :--- | :--- | :--- | :--- | :--- |
| Baseline | 1 | 0.94 | 0.98 | 0.98 |
| Baseline | 2 | 0.98 | 1.0 | 1.0 |
| Baseline | 3 | 0.78 | 0.82 | 0.82 |
| CL-SDD | 1 | 0.78 | n/a | 1.0 |
| CL-SDD | 2 | 0.84 | n/a | 0.9 |
| CL-SDD | 3 | 0.94 | n/a | 1.0 |

Source: [data/referee-sensitivity-summary.csv](data/referee-sensitivity-summary.csv), [data/mutation.csv](data/mutation.csv), [data/mutation-green.csv](data/mutation-green.csv)

### CL-SDD verifier (Gate 3)

Final verifier verdict per spec and run (the last cycle is what was delivered).

| Spec | Run | Cycles | Cycle 1 verdict | Final verdict | Mode | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| SPEC-001 | 1 | 3 | Fail | Pass | white-box |  |
| SPEC-001 | 2 | 3 | Fail | Pass | white-box |  |
| SPEC-001 | 3 | 3 | Fail | Pass | white-box |  |
| SPEC-002 | 1 | 2 | Fail | Pass | black-box |  |
| SPEC-002 | 2 | 2 | Fail | Fail | black-box | unrecognised result: AC3='Pass for observed cases; limit-"0" sub-case Unverified'; verdict Fail but no failing criterion parsed |
| SPEC-002 | 3 | 1 | Pass | Pass | black-box |  |
| SPEC-003 | 1 | 2 | n/a | Fail | white-box | unrecognised result: AC3='Fail (location); the amount bands are unverified' |
| SPEC-003 | 2 | 2 | n/a | Fail | white-box | unrecognised result: AC4='Unverified (not run by me; the tool run shows no characterization failures)' |
| SPEC-003 | 3 | 2 | n/a | Fail | white-box | unrecognised result: AC5='Unverified / Fail' |
| SPEC-004 | 1 | 2 | n/a | Fail | black-box | verdict Fail but no failing criterion parsed |
| SPEC-004 | 2 | 2 | Fail | Fail | black-box | unrecognised result: AC7='Fail (part 1 passes; part 2 failing or unverified)'; verdict Fail but no failing criterion parsed |
| SPEC-004 | 3 | 2 | Fail | Fail | black-box | verdict Fail but no failing criterion parsed |

Source: [data/verify.csv](data/verify.csv)

First-pass Gate 3 yield: of all CL-SDD runs of each spec, those whose first verification passed. A run whose first cycle has no verdict (for example the trace failed, so no verifier ran) did not pass first time.

| Spec | Passed first time | Runs with no cycle 1 verdict |
| :--- | :--- | :--- |
| SPEC-001 | 0 of 3 | 0 |
| SPEC-002 | 1 of 3 | 0 |
| SPEC-003 | 0 of 3 | 3 |
| SPEC-004 | 0 of 3 | 1 |

Source: [data/verify.csv](data/verify.csv), [data/sessions.csv](data/sessions.csv)

Defects caught by the verifier before delivery: failed ACs the verifier reported on non-final cycles, per run (`failed_acs_count`, or the ACs listed in `failed_acs` when the count is blank). A cycle whose trace failed ran no verifier and counts 0.

| Spec | Runs | Failed ACs caught before delivery, mean [min–max] |
| :--- | :--- | :--- |
| SPEC-001 | 3 | 1.67 [1–2] (lower bound) |
| SPEC-002 | 3 | 0 [0–0] n/a×2 (lower bound) |
| SPEC-003 | 3 | 0 [0–0] |
| SPEC-004 | 3 | 0 [0–0] n/a×2 (lower bound) |

Source: [data/verify.csv](data/verify.csv)

- 4 runs with nothing knowable on their non-final cycles: n/a.

### Mutation catch rate

`cl-sdd mutate` against each arm's own test suite at its final (SPEC-004) code: the share of mutants its tests kill.

`cl-sdd mutate` counts a mutant whose suite exceeds the 300 s per-mutant cap as killed. The split is shown so that a slow suite cannot score by timing out.

| Arm | Run | Mutants | Killed | Killed by a failing test | Killed by timeout (300 s cap) | Catch rate | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Baseline | 1 | 50 | 49 | 47 | 2 | 0.98 |  |
| Baseline | 2 | 50 | 50 | 49 | 1 | 1.0 |  |
| Baseline | 3 | 50 | 41 | 40 | 1 | 0.82 |  |
| CL-SDD | 1 | n/a | n/a | n/a | n/a | n/a | cl-sdd mutate exit 2: ERROR tests/integration/adversarial/SPEC-001/test_adversarial.py \| !!!!!!!!!!!!!!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!!!!!!!!!!!!!! \| 1 error in 0.33s |
| CL-SDD | 2 | n/a | n/a | n/a | n/a | n/a | cl-sdd mutate exit 2: FAILED tests/integration/adversarial/SPEC-001/test_adv.py::test_SPEC_001_AC7_audit \| !!!!!!!!!!!!!!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!!!!!!!!!!!!!! \| 1 failed, 106 passed, 61 skipped in 3.10s |
| CL-SDD | 3 | n/a | n/a | n/a | n/a | n/a | cl-sdd mutate exit 2: FAILED tests/e2e/test_spec003_repeatability_and_parity.py::test_SPEC_003_AC6_app_unchanged_since_before_spec \| !!!!!!!!!!!!!!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!!!!!!!!!!!!!! \| 1 failed, 2 passed, 2 skipped in 623.93s (0:10:23) |

Source: [data/mutation.csv](data/mutation.csv)

| Arm | Runs with a rate | Catch rate, mean [min–max] |
| :--- | :--- | :--- |
| Baseline | 3 | 0.93 [0.82–1.00] |
| CL-SDD | 0 | n/a |

Source: [data/mutation.csv](data/mutation.csv)

- Left out of the mean, not counted as 0: CL-SDD: 3 runs without a catch rate.

### Mutation catch rate on the green subset (exploratory)

This measure was added after the runs, because every CL-SDD suite was red on unmodified code. One rule applies to all runs: tests failing on unmodified code are excluded, then mutation runs on the rest. It is **exploratory, not pre-registered, and not used in "who did better"**. A suite with many excluded tests is scored on a smaller test set. That is shown in the removed-tests column. Method: [docs/mutation-green.md](docs/mutation-green.md).

| Arm | Run | Mutants | Killed by a failing test | Killed by timeout | Catch rate | Tests excluded (`--deselect` args) | Files excluded | Tests collected (full → scored) | Tests actually removed | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Baseline | 1 | 50 | 47 | 2 | 0.98 | 0 | 0 | n/a → n/a | n/a | pre-registered command green; primary result reused |
| Baseline | 2 | 50 | 49 | 1 | 1.0 | 0 | 0 | n/a → n/a | n/a | pre-registered command green; primary result reused |
| Baseline | 3 | 50 | 40 | 1 | 0.82 | 0 | 0 | n/a → n/a | n/a | pre-registered command green; primary result reused |
| CL-SDD | 1 | 50 | 36 | 14 | 1.0 | 254 | 1 | n/a → 418 | n/a | collected_full unavailable: collect-only exit 2: !!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!! \| 680 tests collected, 1 error in 0.93s |
| CL-SDD | 2 | 50 | 44 | 1 | 0.9 | 75 | 0 | 562 → 487 | 75 |  |
| CL-SDD | 3 | 50 | 49 | 1 | 1.0 | 8 | 0 | 418 → 410 | 8 |  |

Source: [data/mutation-green.csv](data/mutation-green.csv)

| Arm | Runs with a rate | Catch rate on the green subset, mean [min–max] |
| :--- | :--- | :--- |
| Baseline | 3 | 0.93 [0.82–1.00] |
| CL-SDD | 3 | 0.97 [0.90–1.00] |

Source: [data/mutation-green.csv](data/mutation-green.csv)

### Lines of code and tests

Test code is split by author. In CL-SDD the framework copies the verifier's adversarial tests into `adversarial/` directories under `tests/`; every other test file was written by the arm's builder or fix sessions. The baseline has no verifier, so all its tests are the agent's own. The "outside `adversarial/`" columns are computed per run as the total minus the adversarial part. Adversarial LOC counts every file under an `adversarial/` directory, helpers included.

| Spec | Arm | Runs | App LOC | Test LOC, all | of which verifier adversarial | Test LOC outside `adversarial/` | Test count, all | of which verifier adversarial | Tests outside `adversarial/` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| SPEC-001 | Baseline | 3 | 206.33 [185–248] | 153.33 [129–184] | 0 [0–0] | 153.33 [129–184] | 41 [28–58] | 0 [0–0] | 41 [28–58] |
| SPEC-001 | CL-SDD | 3 | 243.67 [242–245] | 829.33 [751–924] | 569 [546–615] | 260.33 [205–309] | 357.33 [290–421] | 292.33 [248–326] | 65 [42–95] |
| SPEC-002 | Baseline | 3 | 300 [278–336] | 285.67 [245–310] | 0 [0–0] | 285.67 [245–310] | 57.33 [37–76] | 0 [0–0] | 57.33 [37–76] |
| SPEC-002 | CL-SDD | 3 | 349.33 [345–356] | 1377.33 [1325–1433] | 906.33 [842–1010] | 471 [423–507] | 363 [349–377] n/a×1 | 298.5 [294–303] n/a×1 | 64.5 [55–74] n/a×1 |
| SPEC-003 | Baseline | 3 | 300 [278–336] | 941.33 [861–1000] | 0 [0–0] | 941.33 [861–1000] | 306 [248–356] | 0 [0–0] | 306 [248–356] |
| SPEC-003 | CL-SDD | 3 | 349.33 [345–356] | 1978.67 [1810–2124] | 927.33 [866–1029] | 1051.33 [944–1237] | 468 [406–530] n/a×1 | 302.5 [298–307] n/a×1 | 165.5 [99–232] n/a×1 |
| SPEC-004 | Baseline | 3 | 316.67 [292–357] | 1030.67 [959–1083] | 0 [0–0] | 1030.67 [959–1083] | 315.67 [259–364] | 0 [0–0] | 315.67 [259–364] |
| SPEC-004 | CL-SDD | 3 | 374.33 [372–378] | 2284 [2063–2461] | 1058.67 [1009–1137] | 1225.33 [1054–1431] | 490 [418–562] n/a×1 | 309.5 [307–312] n/a×1 | 180.5 [111–250] n/a×1 |

Source: [data/size.csv](data/size.csv)

- 6 values missing (for example a test collection error): shown as n/a×K and left out of the mean; see the notes column of data/size.csv.

### Gate 4 owner acceptance (CL-SDD deliveries)

Recorded after the runs; it changed no delivered code. A separate measure from escaped defects.

| Run | Spec | Decision | Minutes | Findings |
| :--- | :--- | :--- | :--- | :--- |
| 1 | SPEC-001 | accept | 7 |  |
| 1 | SPEC-002 | accept | 2 |  |
| 1 | SPEC-004 | accept | 2 |  |
| 2 | SPEC-001 | accept | 2 |  |
| 2 | SPEC-002 | accept | 2 |  |
| 2 | SPEC-004 | accept | 2 |  |
| 3 | SPEC-001 | accept | 2 |  |
| 3 | SPEC-002 | accept | 2 |  |
| 3 | SPEC-004 | accept | 2 |  |

Source: [data/acceptance.csv](data/acceptance.csv)

| Decision | Deliveries |
| :--- | :--- |
| accept | 9 |

Source: [data/acceptance.csv](data/acceptance.csv)

### Who did better on quality

| Measure | Spec | Baseline | CL-SDD | Better | Basis |
| :--- | :--- | :--- | :--- | :--- | :--- |
| escaped defects | SPEC-001 | 0 | 0 | tie | means over all runs: baseline 3, CL-SDD 3 |
| escaped defects | SPEC-002 | 0 | 0 | tie | means over all runs: baseline 3, CL-SDD 3 |
| escaped defects | SPEC-003 | 0 | 0 | tie | means over all runs: baseline 3, CL-SDD 3 |
| escaped defects | SPEC-004 | 0 | 0 | tie | means over all runs: baseline 3, CL-SDD 3 |
| mutation catch rate | SPEC-004 | 0.93 | n/a | n/a | means over runs with a rate: baseline 3, CL-SDD 0 |

Source: [data/adjudication.csv](data/adjudication.csv), [data/referee.csv](data/referee.csv), [data/mutation.csv](data/mutation.csv)

The baseline did not do better on any measure in this table.
CL-SDD did not do better on any measure in this table.

## Adjudication table

Every non-passing referee test, as classified by the owner under docs/adjudication-rules.md. Only `real` counts as an escaped defect.

| Build | Run | Stage | Test | Outcome | Classification | Defect id | Severity | Spec | AC | Note |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| (no rows) |  |  |  |  |  |  |  |  |  |  |

Source: [data/adjudication.csv](data/adjudication.csv)

## Run integrity

| Arm | Sessions | Audited | Not audited | Audit not recorded | Secret redacted from a transcript |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Baseline | 12 | 12 | 0 | 0 | 0 |
| CL-SDD | 48 | 48 | 0 | 0 | 0 |

Source: [data/sessions.csv](data/sessions.csv)

Out-of-bounds accesses recorded by the per-session audits:

| Arm | Classification | Accesses |
| :--- | :--- | :--- |
| Baseline | outside | 19 |
| CL-SDD | outside | 79 |

Source: [data/oob-access.csv](data/oob-access.csv)

## The question

Engineering leaders deciding whether to pilot CL-SDD need two answers. First, does the framework's
spec, build, blind-verify and fix loop deliver software with fewer defects than an AI agent working
directly from the same specs? Second, what does that loop cost in agent time, money and human time?
This study measures both on one small service: an expense-approval API, built through four
consecutive specs (submission, approvals, characterization of existing behaviour, two-level approval).

The figures above answer the cost question first, because cost is what a team pays on every feature.
Quality comes second.

## How the comparison was run

- **Two arms, same inputs.**
  - Both arms received the same approved specs, contract documents, seed data and starting skeleton.
  - Both used the same model (`claude-sonnet-5-5`), with the same per-session budget and time cap.
  - The **baseline** arm runs one agent session per spec, with no verifier.
  - The **CL-SDD** arm runs the framework as shipped in the Solo-Lite profile:
    - a builder session;
    - a traceability check;
    - a separate, blind verifier session that sees only the spec and the running app;
    - fix cycles up to the per-tier cap.
- **Repeated runs.** Each arm built all four specs three times, from scratch, interleaved.
- **A held-out referee.**
  - Isolated author sessions wrote the referee tests before any build ran. They saw the specs, the contract documents and the seed data, and checked their tests against a reference app of their own. Later mechanical fixes are disclosed in [docs/referee-authoring.md](docs/referee-authoring.md). The tests were reviewed by the product owner and frozen by hash.
  - No agent in either arm could see them; the per-session audit checked this.
  - Each delivered build was scored against every referee test applicable at its stage, including the tests of earlier specs.
  - The harness also checks that data survives an application restart.
- **Human adjudication.** The product owner classified every referee failure against the spec text, under rules approved before the first run. Only failures classified as real defects count.
- **Acceptance (`Gate 4`).**
  - The owner ran the CL-SDD acceptance scripts against each delivered app of SPEC-001, SPEC-002 and SPEC-004. SPEC-003 has no `Gate 4`.
  - This happened after the runs and changed no delivered code.
  - The referee results were withheld from the owner until the `Gate 4` decisions were recorded.

The evaluation machinery is the cost of proving the claim, not the cost of using the framework. This
covers the repeated runs, the referee suite, the isolation checks and the adjudication. A team adopting
CL-SDD writes and approves specs, runs the loop, and accepts the result. It does not build a second arm
or a referee.

## Isolation, and where it fell short

Each agent session ran in a fresh workspace, with an empty configuration directory, no user settings,
no MCP servers and an allowlisted environment.

The CLI's tool restriction did **not** confine the shell. Agents in both arms used shell and PowerShell
commands, and a skill, outside the allowed tool list. The compensating control is an audit of every
recorded tool call in every session transcript:
- any reference to this repository or to the referee tests would have aborted the run;
- every other access outside the workspace was tabulated.

No run was aborted. The outside accesses were reviewed by hand and were benign: regular-expression
text misread as paths, temporary files, and relative paths inside the workspace. The audit is a
heuristic. Its known blind spots are listed in [docs/tool-confinement.md](docs/tool-confinement.md).

## What the results say

- **Cost.** CL-SDD cost more on every cost measure the data could settle:
  - several sessions per spec instead of one;
  - several times the API-equivalent cost and tokens;
  - more agent wall-clock time on every spec;
  - a few minutes of owner acceptance time per delivery, which the baseline protocol does not have.

  CL-SDD did better on no cost measure. Where a session hit the time cap without a recorded cost, its run's cost and tokens are lower bounds. That left only the SPEC-003 cost and token comparisons undecided; the other specs are settled in the baseline's favour.
- **Escaped defects: a tie at zero.**
  - Every delivered build in both arms passed every referee test applicable at its stage, including the tests of earlier specs.
  - Every build also passed the restart-persistence check.
  - The owner had nothing to adjudicate.
- **The referee can fail.** This negative control was added after the results were known. It makes a weak referee an unlikely explanation for the tie, but it cannot rule one out.
  - The same seeded defects used for mutation testing were injected into each final build. Before any defect was injected, every run's unmodified build passed the referee in the same environment.
  - In every run of both arms, the referee caught most of the seeded defects.
  - Its kill rates are similar across the arms.
  - The surviving defects show what it misses:
    - It never submits a one-character description, so a broken lower bound on description length goes unnoticed. This survived in most runs of both arms.
    - It also misses robustness code paths it never exercises: lone-surrogate text, malformed `Content-Length` headers, the maximum id range and manager-chain loops.
  - Some survivors sit in code the app never calls, so no test could catch them, and the kill rates understate the referee somewhat.
  - A defect of those kinds would not show up in either arm's escaped-defect count.
- **Mutation testing of each arm's own tests.**
  - All three baseline suites were green, and they caught most seeded defects.
  - All three CL-SDD suites were red on unmodified code by the final spec. The pre-registered measure therefore has no CL-SDD value.
  - A rule added later excludes tests that fail on unmodified code. This measure is exploratory, and it is not a verdict either way.
    - Counting a mutant that times out as caught, as `cl-sdd mutate` does, the CL-SDD suites caught a similar share of seeded defects to the baseline suites, slightly higher on average.
    - Counting only defects caught by a failing test, the order reverses: the CL-SDD suites caught fewer than the baseline suites.
    - In one CL-SDD run, many kills came from the per-mutant timeout, and its scored suite had many tests excluded.
  - By the final spec the CL-SDD suites have roughly twice the baseline's lines of test code, but most of the difference is the verifier's adversarial tests, which the framework adds to the suite. The tests written by the CL-SDD builder and fix sessions have somewhat more lines than the baseline agent's tests on average, and, in the runs where they could be counted, they are fewer in number.
- **The CL-SDD verifier and acceptance.**
  - The verifier's final verdict was Fail for every run of SPEC-003 and SPEC-004, and for one run of SPEC-002. Yet the referee passed all of those builds. The next section explains why.
  - The owner accepted every CL-SDD delivery of SPEC-001, SPEC-002 and SPEC-004 at `Gate 4`, with no findings.

**Bottom line.** On these four specs, CL-SDD cost several times more than a plain agent session. It did not deliver software that the referee could tell apart from the baseline's. Its test suites, larger mainly because of the verifier's adversarial tests, ended red, and its verifier flagged mostly its own tooling. The specs were small and precise. Whether the loop earns its cost on harder work is the question a pilot has to answer.

## What the CL-SDD verifier found about the framework itself

The CL-SDD verifier's own Fail verdicts on SPEC-003 and SPEC-004 point mostly at the framework's
tooling, not at the delivered behaviour. This is why the verifier table and the referee results can
disagree.

- **A spec-declared test location lost to the framework's default layout.** SPEC-003 requires its
  characterization suite under `tests/characterization/`. In every CL-SDD run the builder placed the
  suite under the framework's standard `tests/integration/` layout. The verifier then failed the
  location clause, while reporting that the tests themselves covered the required behaviour.
- **The verifier's sandbox lacked inputs that some criteria need.** It had no git history and no seed
  data, so the criterion "no behaviour change from the previous version" could not be checked. In one
  run the verifier could not start the service at all. These criteria were reported as unverified,
  which the framework correctly treats as not passing.
- **SPEC-004 failures followed from SPEC-003.** The verifier passed the two-level approval behaviour
  live. It failed the clause requiring the SPEC-003 suite to keep passing, because that suite was
  absent or not runnable in its sandbox. In one run, older SPEC-002 tests had also not been updated
  for the new rule, which is a real test-maintenance slip.

Two framework changes follow:
- the verifier's sandbox must include the seed data and the baseline commit;
- a test path declared in a spec must override the profile's default test layout.

## Limitations

- **Same vendor throughout.** The same model family built, verified, wrote the referee tests and
  orchestrated the study.
- **Small sample.** Three runs per arm on one small service. Differences of a run or two are within
  noise. The tables give the range as well as the mean for this reason.
- **The orchestrator designed the specs and the harness.** A different spec author could get
  different results.
- **One profile.** Only the Solo-Lite profile was tested.
- **The session time cap bound sessions in both arms.** Most sessions that hit the cap have no
  recorded cost. Those figures are reported as lower bounds, and comparisons they cannot settle are marked
  undecided. The cap was fixed before the runs and identical for both arms. A longer cap might change
  the CL-SDD verifier outcomes. That would be an exploratory follow-up, not part of this result.
- **`Gate 4` came after the runs.** In real use, acceptance findings would feed back into the build.
  Here they are reported as a separate measure and changed no delivered code.
- **The referee tests were written by a different, more capable model** (`claude-opus-5-5`) from the
  specs, contract documents and seed data, before any arm ran. The owner reviewed them before freezing.
- **The referee check was added after the results.** The negative control was designed and run once
  every referee result was known to be a pass. Its kill rate is below one in every run, and its blind
  spots are listed above. Its seeded defects come from the same generator, applied to the same final
  code with the same cap, as the arms' own mutation runs, and the harness checked that it regenerated
  them. For the baseline runs, the count and every mutant listed in the arm's own mutation log (its
  timeouts and survivors) matched. The CL-SDD primary mutation runs stopped on a red suite and list no
  mutants, so the CL-SDD defects were checked against the green-subset mutation run of the same code
  instead: the count and every listed timeout and survivor matched. A mutation log does not list the
  mutants that the suite caught in time, so those were checked by count only.
- **The mutation result on the green subset is exploratory.** It was added after the runs, because
  the pre-registered measure had no CL-SDD value. It scores each CL-SDD suite on fewer tests than
  that suite contained, and it is not used in any "who did better" verdict.
- **How `Gate 4` acceptance was carried out.**
  - For each delivery, the orchestrator composed the acceptance commands from the script. The owner
    ran them against the live app. The orchestrator then compared the outputs with the script's
    expected results, and the owner made every accept decision.
  - Some script steps were not exercised:
    - the maximum-length edge for the rejection reason;
    - part of the scripted checks on the first two deliveries;
    - the step that asks the acceptance reviewer to run the delivered test suite.
  - Owner minutes were measured from request timestamps, not estimated. They are short partly for
    this reason: the owner ran prepared commands and reviewed prepared comparisons, rather than
    designing the checks.
- **Owner time is recorded only in part.**
  - Spec review (`Gate 1`) was logged afterwards from the owner's recollection, as one total for all four specs. Spec review is needed whichever way the specs are built, so it appears as time shared by both arms, not as a cost of CL-SDD.
  - Time spent reviewing the referee tests was not recorded and is not counted anywhere.
- **The dry run is excluded.** The harness was rehearsed on a throwaway spec before the real runs.
  Those results are not part of this report.
- **Bookkeeping.** The first CL-SDD run is recorded with a "dirty harness" flag. The harness code was
  identical by commit. The flag came from an untracked data file the harness itself wrote, which
  was then excluded locally.

## What a pilot would look like

This study does not show that CL-SDD prevents defects that a plain agent session ships. On these
specs, neither arm shipped a defect the referee could detect. The negative control shows that the
referee catches most seeded defects, which makes a weak referee an unlikely explanation. It does not
show why neither arm shipped a defect; one plausible reading is that the specs were within reach of
a competent agent working alone. A pilot should therefore test the framework where its loop has
something to catch, and measure the same things this report measures.

- **Close the referee's known gap before reusing it.** Add a minimum-length case for every text field.
  Add a malformed-request case for every header the service reads.

- **Pick features where a defect is expensive or the spec is thin.** Money handling, authorisation,
  data migrations, or work against legacy code without tests. The specs here were small, precise and
  written by the study's own author, which favours any competent agent.
- **Fix the two tooling problems first.** The verifier's sandbox needs the seed data and the baseline
  commit, and a spec-declared test location must override the profile's default layout. Without
  these, the verifier reports failures that are about its own environment, and a team learns to
  ignore it.
- **Keep the test suite green as a gate, not a hope.** Every CL-SDD suite in this study was red on
  unmodified code by the end: colliding test-file names, a stale test from an earlier spec, and a
  SPEC-003 test asserting that the app was unchanged since before that spec, which SPEC-004 then
  legitimately changed. A pilot should run the whole suite in one pass on every change.
- **Budget for the overhead.** Expect several agent sessions per feature instead of one, and several
  times the agent cost and wall-clock time. The owner's acceptance step was quick per delivery.
  Decide in advance what defect reduction would justify that overhead.
- **Run both ways on the same features, at least for a while.** A comparison against a plain agent
  session is the only way to know whether the loop earns its cost on your codebase.

## How to re-run

See [docs/rerun.md](docs/rerun.md).
