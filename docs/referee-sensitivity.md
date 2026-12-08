# Referee sensitivity (negative control)

**Added after the results.** It was not part of the pre-registered analysis and the report labels it as such.

## Why

All 6,474 referee results (24 deliveries x applicable stages, both arms) are `pass` and `data/adjudication.csv` is empty. Before the report says "no escaped defects in either arm" we must show the referee can fail at all. This measures how many seeded defects it catches.

## Method

`python -m harness referee-sensitivity [--runs] [--out] [--clsdd-repo] [--only ARM-RUN ...] [--max N] [--recheck-reproduction]`

1. For each final snapshot `runs/<arm>/<n>/SPEC-004/code` (incomplete runs are skipped with a note) generate exactly the mutants `cl-sdd mutate SPEC-004` uses. The sandbox is the one `analyze._build_sandbox` builds for mutation. CL-SDD's own `_select_files`, `generate_mutants`, sort key `(file, line, col, op)` and the `mutate_max` cap (50) are imported from `--clsdd-repo/tools/cl_sdd`; nothing is re-implemented.
2. Reproduction check: every mutant line that `cl-sdd mutate` printed (its `timeout (counted as killed)` lines and its survivor lines) in `data/mutation/<arm>-<run>.txt`, and for CL-SDD also in `data/mutation-green/clsdd-<n>.txt` (the green-subset run of the same code, generator and cap), must appear in the generated list as `(file, line, description)`. The generated count is compared with `total` in `data/mutation.csv`, or, where that is blank (every CL-SDD primary run, whose suite was red), with `total` in `data/mutation-green.csv`. Every check is stated in the `notes` column of the summary and in the per-run log, never silent: a positive note gives how many listed mutants matched and in which log (named with its directory, since `mutation/clsdd-1.txt` and `mutation-green/clsdd-1.txt` share a basename); `reproduction MISMATCH` notes name each line or count that does not match; a missing log (`reproduction unverified: no log`) or a log that lists no mutants (`lists no mutants`, a red primary run) is said so. A `cl-sdd mutate` log lists timeouts and survivors only, so mutants its tests killed in time are checked by count, not by line. (Skipped when `--max` is used.)
   `--recheck-reproduction` repeats only this step for the runs already scored: it regenerates the mutants (no referee and no mutation run), refuses if they differ from the per-mutant rows in `data/referee-sensitivity.csv`, and rewrites only the `reproduction` notes in the summary and the per-run logs. The notes in the committed data were rewritten this way after the final review (the check had compared timeout lines only and named logs by basename); every other column is unchanged.
3. **Baseline control.** Before any mutant, the unmutated snapshot goes through the identical path (`run_stage` plus the restart check). If any row is not `pass`, the run's mutants are not scored: the summary gets `baseline_clean=false`, the note `baseline not clean: <outcome counts>` and empty scores.
4. For each mutant: copy the code dir under `C:\work-tmp`, apply the mutant (same byte replacement as CL-SDD), run `harness.referee.run_stage(copy, "SPEC-004")` and the restart-persistence check (`harness/restart.py`, which the analysis scores as a SPEC-001 row). The mutant is **killed** when any row is not `pass`, an app-start failure included. Temp dirs are always removed.
   Killed includes harness `error` rows (any outcome other than `pass`). A mutant whose only non-pass outcomes are `app-start-failure` is rerun once: it counts as killed only if the rerun also fails to start (`start_failures_confirmed` in the summary); otherwise the rerun's result is used and the row is noted `start failure not reproduced`. If the restart check raises after `run_stage` already returned non-pass rows, the kill stands and the error is noted.
5. A mutant whose referee run raises is recorded with an empty `killed` and a `referee error` note; it is left out of `kill_rate` and the summary says how many.

## Outputs

- `data/referee-sensitivity.csv`: `arm,run,index,file,line,op,description,killed,failing_tests,notes`
- `data/referee-sensitivity-summary.csv`: `arm,run,mutants,killed,kill_rate,app_start_failures,start_failures_confirmed,baseline_clean,notes`
- `data/referee-sensitivity/<arm>-<run>.txt`: the survivors with their description.

`--max N` evaluates only the first N mutants and adds the summary note `partial: first N mutants`. `--only` replaces the rows of the selected runs and preserves every other run's rows.

## Limits

The referee checks the delivered behaviour through HTTP; it does not run the arms' own tests. A mutant the referee misses may be equivalent, or live in code the referee never exercises. The kill rate is a sensitivity estimate, not a defect-detection guarantee.
