# Final-review fix report (fixer for final-review.md, 7031c95..8c9ccf7)

No subagents were dispatched. No `run`, `analyze`, `mutation-green` or full `referee-sensitivity`
was run. referee/, specs/ and runs/ were not touched (runs/ was read: the snapshots for mutant
regeneration and the transcripts for a read-only token check).

## Important findings

### I1. A wholly unknown run printed as 0.00 / 0 in the range: fixed
- harness/report.py `Qty` now keeps `run_known` (known sessions per run). `cell()` takes
  min/max over runs with at least one known part and appends `n/a×K` for the wholly unknown
  runs. The mean is still the lower bound that counts them as 0 (ruling C1), and the
  `(lower bound)` suffix still applies. The adoption intro text and the module docstring say so.
- Real output (REPORT.md, SPEC-003 Baseline):
  `0.46 [0.68–0.70] n/a×1 (lower bound)` cost and `713676 [944274–1196754] n/a×1 (lower bound)`
  tokens. Before: `0.46 [0.00–0.70]` and `713676 [0–1196754]`. Note that the lower-bound mean now
  sits below the range minimum. That is correct (the unknown run counts 0 in the mean only) and the
  intro text explains it, but a reader may find it odd.
- Tests: new `test_qty_wholly_unknown_run_is_na_in_range_not_zero`. An existing assertion changed:
  `test_wholly_unknown_run_is_lower_bound_zero_and_undecided` asserted
  `"2.00 [0.00–3.00] (lower bound)"`, which is the exact behaviour I1 identifies as the defect. It
  now asserts `"2.00 [3.00–3.00] n/a×1 (lower bound)"` and that no `0.00` appears in the row. The
  rest of that test (denominator 3, "undecided", "over all runs") is unchanged. This assertion
  change comes from the review finding, not from a code regression. Flagging it for the controller.

### I2. Size table lacked the builder/verifier split; narrative overclaimed: fixed
- The ruling (progress.md:79, T5 C4; M8 in task-5-report.md) added `adversarial_test_count` and
  `adversarial_test_loc` to size.csv "so the report can split them". Both columns exist in
  data/size.csv. Only existing columns are used.
- harness/report.py `_size` now renders: App LOC | Test LOC, all | of which verifier adversarial |
  Test LOC outside `adversarial/` | Test count, all | of which verifier adversarial | Tests outside
  `adversarial/`. The "outside" columns are computed per run as total minus adversarial, and are
  n/a when either value is blank, as for clsdd-1 SPEC-002..004 counts (collection error). A lead
  paragraph says who wrote what: the framework copies the verifier's adversarial tests into
  `adversarial/` dirs (CD-SDD design doc; analyze `_is_adversarial`), every other test file is from
  the builder or fix sessions, and the baseline's tests are all its own agent's. It also says
  adversarial LOC counts helper files (the parked T5 minor). If the columns are absent, the old
  table is shown with a note saying the split is unavailable.
- SPEC-004 as rendered: CL-SDD test LOC 2284 [2063–2461], of which adversarial 1058.67
  [1009–1137], outside 1225.33 [1054–1431]; baseline 1030.67 [959–1083]. Counts outside
  adversarial: CL-SDD 180.5 [111–250] n/a×1 against baseline 315.67 [259–364].
- docs/report-narrative.md:
  - "roughly twice the baseline's lines of test code" became: by the final spec roughly twice,
    but most of the difference is the verifier's adversarial tests; the tests written by the CL-SDD
    builder and fix sessions have somewhat more lines than the baseline agent's on average and,
    where they could be counted, are fewer in number.
  - "Its larger test suites ended red" became "Its test suites, larger mainly because of the
    verifier's adversarial tests, ended red".
- Tests: new `test_size_splits_verifier_adversarial_tests` and
  `test_size_without_adversarial_columns_says_so`. In `test_mutation_and_size` the size-row regex
  changed only to follow the new column layout (a selector fix): the same values are still
  asserted, with the two new derived columns between them.
- The "6 values missing" footnote (was 3) now also counts the blank `adversarial_test_count` cells.

### I3. Green-subset sentence read as CL-SDD doing better: fixed
- docs/report-narrative.md: the sentence was replaced by sub-bullets. They say the measure is
  exploratory and not a verdict either way. Counting a timeout as caught (as `cl-sdd mutate`
  does), CL-SDD caught a similar share, slightly higher on average. Counting only failing-test
  kills, the order reverses and CL-SDD caught fewer. In one CL-SDD run, many kills came from the
  timeout and many tests were excluded. No digits.
- Data behind it (data/mutation-green.csv): catch rate baseline 0.98/1.0/0.82 against CL-SDD
  1.0/0.9/1.0. Failing-test kills baseline 47+49+40 = 136/150 against CL-SDD 36+44+49 = 129/150.

### I4. Reproduction check misstated what it checked: fixed
- harness/referee_sensitivity.py:
  - `mutant_lines()` parses both the timeout lines and the survivor lines `cl-sdd mutate` prints.
    The descriptions are restricted to the three forms `generate_mutants` writes, so pytest output
    in the green logs is not mistaken for a mutant.
  - `reproduction_notes()` checks every listed line against the generated `(file, line,
    description)` set.
  - Each log now gets a positive note, for example `reproduction: 14 of 14 listed mutants matched
    (14 timeout lines, 0 survivor lines; mutation-green/clsdd-1.txt)`, plus a MISMATCH note per
    unmatched line.
  - A log that lists nothing says `lists no mutants (nothing to match)`.
  - Logs are named `<dir>/<file>`.
  - The count is compared with mutation.csv `total`, or, where that is blank, with
    mutation-green.csv `total`, labelled `mutation-green.csv (green-subset run)`. A matching count
    is now stated (`count matches`) instead of staying silent.
- New `recheck_reproduction()` and CLI flag `python -m harness referee-sensitivity
  --recheck-reproduction`. It regenerates the mutants only (sandbox, `_select_files`,
  `generate_mutants`, cap). It runs no referee and no mutation. It refuses, writing nothing, if
  the regenerated list differs from the scored per-mutant rows in data/referee-sensitivity.csv.
  Otherwise it replaces only the `reproduction…` notes in the summary CSV and the per-run logs,
  and keeps every other note, column and row.
- Ran `python -m harness referee-sensitivity --recheck-reproduction` (about 1m22s). For all 6 runs
  the regenerated mutants equalled the scored rows. Results:
  - baseline 1/2/3: 3/3, 1/1 and 10/10 listed mutants matched; count 50 = mutation.csv.
  - clsdd 1/2/3: mutation/clsdd-N.txt lists no mutants; mutation-green/clsdd-N.txt 14/14, 6/6
    (1 timeout + 5 survivors) and 1/1 matched; count 50 = mutation-green.csv total.
- Per-run logs data/referee-sensitivity/*.txt: the old reproduction lines were replaced with the
  new ones. Head line and survivor lines are unchanged.
- docs/referee-sensitivity.md step 2 describes the new check and the recheck flag, and discloses
  that the committed notes were rewritten this way after the final review.
- docs/report-narrative.md Limitations now says:
  - the generator, code and cap are the same as the arms' mutation runs, and the harness checked
    the regeneration;
  - baseline: count and every listed timeout and survivor matched the arm's own mutation log;
  - CL-SDD: the primary runs list no mutants (red suite), so the check used the green-subset run
    of the same code, where the count and every listed timeout and survivor matched;
  - mutants a suite killed in time are not listed in any log, so those are checked by count only.
- Tests: new `test_reproduction_checks_survivor_lines`,
  `test_expected_total_falls_back_to_green_subset`,
  `test_recheck_reproduction_rewrites_only_reproduction_notes` and
  `test_recheck_refuses_when_regenerated_mutants_differ`. Two existing tests encoded the old note
  format and the old "silent on full match" behaviour that I4 asks to change. They were updated:
  - `test_reproduction_flags_missing_timeout_line`: `len(n) == 1` became exactly one MISMATCH
    note; `== []` on a full match became no MISMATCH plus the positive matched note.
  - `test_reproduction_never_silent`: the exact missing-log string now includes the directory,
    the count match is now stated, and "count only" became "lists no mutants".
  - The intent of both (a missing timeout line is flagged; nothing is silent) is kept.

#### CSV diff check (data/referee-sensitivity-summary.csv)
- 7 lines (header + 6 rows) before and after. The header is identical.
- For every line, fields 1-8 (`arm,run,mutants,killed,kill_rate,app_start_failures,
  start_failures_confirmed,baseline_clean`) are byte-identical to HEAD. Checked by splitting each
  raw line at its first 8 commas; these fields hold no quotes or commas. A csv-module comparison of
  every non-notes column also passed.
- Only `notes` changed. It is now quoted because it contains commas.
- data/referee-sensitivity.csv (per-mutant) is unchanged (git shows no diff).

## Minor findings

| # | Finding | Action |
|---|---|---|
| T4 | test fake writes app/ into cwd | Already contained: tests/conftest.py (583c558) chdirs every test to tmp_path. Added a guard to tests/fake_claude.py, which exits non-zero when its cwd is the repo root, and the test `test_fake_agent_refuses_the_repo_root_as_cwd`. No stray `app/` exists: `git status --short --ignored` shows none, and `ls app` fails. Nothing to remove. |
| 10 | mutation-green clsdd-1 provenance | Added a "Provenance of the committed rows" section to docs/mutation-green.md. It covers the baseline rows reused, clsdd-2/3 at a41cf6f, clsdd-1 attempts at 7827b33 and b9c698a with `--only clsdd-1 --out <scratch>` hand-merged, and why `--only` forces a manual merge. I checked the claim that clsdd-2/3 were unaffected by later commits and corrected it. Neither run has a `%` id. clsdd-2's inline command was 7909 chars, which is above the later 7000 threshold (b9c698a would have used the args file) but below cmd.exe's 8191 limit, so it ran fine inline with the same exclusion set. The doc says this. |
| 9 | stdout UTF-8 path untested | Added `test_cli_report_stdout_is_utf8`: capsysbinary, `cli.main(["report","--repo",…])`, decodes UTF-8 and checks `–` and `×`. |
| vtokens M1 | missing usage field → silent 0 (marked "cheap fix") | `analyze.transcript_tokens` returns None if any message lacks one of the four counts. Test added. No data change: a read-only scan of every `*.jsonl` under runs/ found 2010 usage lines and 0 lacking a field. analyze was not re-run. |
| 1 | "every delivery" overstates Gate 4 | Narrative now says "each delivered app of SPEC-001, SPEC-002 and SPEC-004. SPEC-003 has no `Gate 4`" and "every CL-SDD delivery of SPEC-001, SPEC-002 and SPEC-004". |
| 2 | "cap = no recorded cost"; "marked undecided" too broad | Limitations: "Most sessions that hit the cap have no recorded cost." Results: only the SPEC-003 cost and token comparisons are undecided, and the other specs are settled for the baseline (checked against REPORT.md's who-did-better table). |
| 3 | "scored at every later stage" direction | Both places now say "against every referee test applicable at its stage, including the tests of earlier specs". |
| 4 | negative control overclaims | The heading no longer says "not an artefact of a weak referee". It says the control makes a weak referee unlikely but cannot rule one out. The pilot paragraph says the control does not show why no defects shipped, and calls "within reach of a competent agent" one plausible reading. |
| 5 | equivalent mutants in "what it misses" | Added a bullet: some survivors sit in code the app never calls, so the kill rates understate the referee somewhat. I took this from the review and did not re-verify it myself. |
| 6 | "needs git history" misdiagnosis | Now reads: a SPEC-003 test asserting the app was unchanged since before that spec, which SPEC-004 legitimately changed. |
| 8 | referee authorship wording | Methods (report.py) and the narrative (method list and Limitations) now say specs, contract documents and seed data, mention the author's own reference app, and point to docs/referee-authoring.md for the later mechanical fixes. |
| 7 | verifier "caught" table lower-bound semantics | **Grammar part fixed** ("its" or "their" by count). **Semantics not changed:** the review proposes dropping the lower-bound flag when the only unknown run is wholly unknown. That contradicts `test_caught_unknown_run_marks_its_spec_only` (Task 10 fix round 2, per-spec flag ruling), which asserts the flag in exactly that case. Changing it would mean changing a ruling-backed assertion for a nice-to-have minor. Left for the controller to rule. |
| 11 | report_page.py not in the repo | Not done. It is nice-to-have, and the file lives in another session's scratchpad that I did not look for. |
| 12 | rate formatting mixed | Left, as the review says. |

Left as the review's triage says ("leave"): T1 transitive pins; T2 Gate 1 vocabulary / seed CRLF;
T3 guard env / rmtree onerror; T4 C4 'oauth' regex; T4 M4/M5; T4 `_fix_prompt` guard / spliced
comment / bad `[app].start`; T5 M2 node ids on the command line; T5 Pass+parsed fails, duplicate
AC rows, extra ACs, temp-dir warning, adjudication.new.csv, adversarial LOC counting helpers
(now mentioned in the size column note); T6 deep-research exemption, dirty-harness test; T7
referee_check items; mut-green inflated `.py::` lines, note-on-score row, no collect timeout;
rmut negative `_diff` guard, TABLE_SOURCES ordering; refsens non-atomic CSV write; rsens rate
formatting (Minor 12).

## Verification
- Narrative check: `check_narrative(docs/report-narrative.md)` passes (no digits in prose).
- `python -m harness report --out REPORT.md` re-rendered.
## Test results
- Focused test runs during the work:
  - tests/test_report.py: 58 passed (54 before; 4 new).
  - tests/test_referee_sensitivity.py: 20 passed (4 new).
  - tests/test_vtokens.py + tests/test_analyze.py: 41 passed (1 new).
  - tests/test_claude_run.py: 59 passed (1 new).
- Full suite, run once at the end: `python -m pytest tests -q -p no:cacheprovider` gave
  **505 passed in 479.56s (0:07:59)**. No failures, no skips reported.
- After the commits, `python -m harness report` rendered to scratch is byte-identical to the
  committed REPORT.md.
- `git diff --cached | grep -c sk-ant` gave 0 for both commits.

## Commits

On `main`, where all earlier work was committed. Not pushed.
- 5d9493c fix(report, refsens): final-review I1, I2, I4 and minors (harness/ + tests/)
- 4ab9791 data, docs: rewritten reproduction notes; narrative and report per final review
  (data/referee-sensitivity*, docs/, REPORT.md)

Range: 8c9ccf7..4ab9791. This report file is under the git-ignored .superpowers/ and is not
committed.
