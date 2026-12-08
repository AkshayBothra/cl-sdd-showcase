# Final whole-branch review: CL-SDD showcase (7031c95..8c9ccf7)

Reviewer: final code reviewer (read-only). Method: superpowers `requesting-code-review/code-reviewer.md`.
I did this review in several passes myself and dispatched no subagents. I read harness/report.py in full, plus
harness/mutation_green.py, harness/referee_sensitivity.py and the token and mutation-sandbox parts
of harness/analyze.py. I checked the CD-SDD `tools/cl_sdd/mutate.py` (generation, sort, cap and
log format), the ledger and rulings index, the rendered REPORT.md, docs/report-narrative.md, and
data/*.csv. I also read the final-snapshot source in runs/ for every surviving referee-sensitivity
mutant.

Checks I ran:
- `python -m pytest tests/test_report.py -q -p no:cacheprovider`: **54 passed**.
- `python -m harness report --out <scratch>/REPORT.md`: byte-identical (after CRLF normalisation)
  to the committed REPORT.md, so REPORT.md is current with data/ and the narrative.
- `git grep -nE "<anthropic-token-prefix>-[A-Za-z]+[0-9]+-[A-Za-z0-9_-]{10,}"`: no hits. The only tracked `sk-ant`
  text is the self-non-matching grep pattern in docs/rerun.md:45. `git log --all -S"<anthropic-token-prefix>-oat01"`
  found nothing. The token was never committed.
- `git log -p 7031c95..HEAD -- tests`: I read every removed `assert` line. Each one belongs to a
  ruling-driven behaviour change made in the same commit (for example, the
  reproduction-notes-never-silent ruling in b7c27ca and the secret-scan redact-not-delete ruling in
  125ea48). None of them weakens a test to get past a code regression.

## Strengths

- **report.py's honesty machinery is careful and mostly right.** The `Qty` lower bound plus
  `_better` names a winner only when the bounds settle the comparison. I checked it on the real
  data: SPEC-003 cost and tokens show as undecided, and SPEC-002/004 correctly go to Baseline even
  though the CL-SDD value is a lower bound. The contamination filter covers every file. Adjudication
  is checked for consistency and the report refuses to render when it fails. Human-time vocabulary
  is enforced. Escaped defects are counted once per defect id at the highest severity.
- **Post-hoc measures are kept out of the verdicts.** `_referee_sensitivity` and `_mutation_green`
  return no verdict rows. The "Who did better on quality" table uses only adjudication, referee
  and the pre-registered mutation.csv. Both sections carry an "added after the results" or
  "exploratory, not pre-registered" label.
- **Cost comes first and is framed as adoption cost.** The section order is: What adopting costs,
  then Methods (labelled "the cost of proving"), then Results. The baseline's "0 human gate
  minutes" is explained as "by design".
- **referee_sensitivity reproduces cl-sdd's mutants faithfully.** It uses the same sandbox
  (`analyze._build_sandbox`), cl-sdd's own `_select_files` and `generate_mutants`, the same sort
  key `(file, lineno, col, op)` and the same `mutate_max` cap (compare mutate.py:218-231). It runs
  an unmutated baseline control through the same code path. Start failures are rerun before they
  count. Temp dirs are removed in `finally` blocks in both `_attempt` and the generator. Each run's
  results are written incrementally, so one run's failure cannot lose the others.
- **mutation_green handles Windows carefully.** The probe and the final command are the same shell
  string (shell=True, as cl-sdd uses). `%` is refused or replaced by the parametrize base. The
  @argfile is decided once per exclusion set, so the probe, collect and final commands agree. Prefix
  deselection is measured with collect-only counts instead of being assumed.
- **Token sourcing was validated.** `modelUsage` is used instead of final-turn `usage`. The
  transcript source turns on only after at least one session was compared and none mismatched, and
  timed-out sessions stay empty.
- **The 8c9ccf7 stdout change is correct.** `sys.stdout.buffer.write(md.encode("utf-8"))` followed
  by `flush()` avoids the cp1252 `UnicodeEncodeError` on the `–`, `→` and `×` glyphs. Nothing is
  written to the text layer before it, so output order is safe. The `--out` path was already UTF-8
  with LF.

## Issues

### Critical (must fix)

None.

### Important (should fix before finish)

**I1. A run whose cost is entirely unknown is shown as `0.00` (and `0` tokens) in the per-run range.**
- File: harness/report.py:150-154 (`Qty.cell`) and 157-165 (`_qty`). Rendered at REPORT.md:15
  (`SPEC-003 | Baseline | … | 0.46 [0.00–0.70] (lower bound) | 1 | 713676 [0–1196754] (lower bound)`).
- What's wrong: baseline run 2 SPEC-003 has a single session, and it timed out with no cost and no
  tokens (data/sessions.csv). That run's sum is 0, and that 0 is printed as the range minimum. A
  reader sees "a run cost $0.00 and used 0 tokens".
- Why it matters: this breaks the binding rule "missing values show n/a with counts, never 0".
  docs/rerun.md:74 also says such a session "shows as n/a". The `(lower bound)` suffix qualifies the
  mean, but it does not tell the reader that the 0.00 is not a measurement. Ruling C1 (Task 10
  round 1) allows 0 *inside the lower-bound mean*. It does not require printing the 0 as an
  observed minimum.
- Fix: in `Qty`, track the runs with no known part (`known_in_run == 0`). Take min and max over runs
  with at least one known part. Add `n/a×K` for the wholly-unknown runs, as `_stat` does. Keep the
  mean as the lower bound that counts those runs as 0. Example output:
  `0.46 [0.33–0.70] n/a×1 (lower bound)`. Add a test with one wholly-unknown run.

**I2. The size table drops the adversarial-test split, and the narrative's "roughly twice" and
"larger test suites" claims depend on it.**
- Files: harness/report.py:838-857 (`_size` reads only app_loc, test_loc and test_count).
  docs/report-narrative.md:80 ("The CL-SDD suites have roughly twice the baseline's lines of test
  code") and :85 ("Its larger test suites ended red").
- What's wrong: ruling T5 C4 added `adversarial_test_count` and `adversarial_test_loc` to size.csv
  "so the report can split them". The report never shows them. At SPEC-004, CL-SDD test LOC is
  2461, 2328 and 2063, of which the verifier's adversarial tests are 1030, 1137 and 1009. That
  leaves about 1431, 1191 and 1054 builder-written lines, against 1050, 959 and 1083 for the
  baseline: about 1.2×, not 2×. By test count it reverses: builder-written CL-SDD tests are 250
  (run 2) and 111 (run 3), against 259–364 for the baseline. Run 1 is n/a because of the collection
  error.
- Why it matters: leaders will read "twice the test code" as "the builder writes far more tests".
  Most of the difference is verifier-generated adversarial tests. Counting them in the suite is
  legitimate (the ruling says so), but the report should show the split.
- Fix: add "of which verifier adversarial" columns for LOC and count to `_size` (n/a where blank).
  Reword :80 to separate the builder's tests from the verifier's adversarial tests. For example:
  "about twice, most of the difference being the verifier's adversarial tests". Optionally soften
  "larger test suites" at :85.

**I3. The narrative says the green-subset CL-SDD suites caught "a similar or higher share". That
holds only if timeout kills count as catches.**
- File: docs/report-narrative.md:79. Data: data/mutation-green.csv.
- What's wrong: kills by a failing test (the column the ledger ruling at line 185 made mandatory)
  are 47, 49 and 40 out of 150 for the baseline (about 0.91), and 36, 44 and 49 out of 150 for
  CL-SDD (about 0.86). CL-SDD run 1 has 14 timeout kills, and its scored suite had 254 deselect
  args. The sentence names run 1's timeouts, but its headline comparison still leans CL-SDD's way
  using a post-hoc, exploratory measure.
- Why it matters: the binding constraint says post-hoc measures never feed a "who did better"
  verdict. A comparative sentence in the narrative is such a verdict in prose. The check_narrative
  digit rule cannot catch it because the comparison is in words.
- Fix: remove the comparison, or state it both ways without digits. For example: "counting timeouts
  as kills, as cl-sdd does, the CL-SDD suites caught a similar share; counting only failing tests,
  they caught somewhat fewer. This is exploratory and not a verdict."

**I4. The referee-sensitivity reproduction notes and the matching Limitations sentence misstate
what was checked.**
- Files: harness/referee_sensitivity.py:90-113 and 308-314. REPORT.md:167-169 (notes column).
  docs/report-narrative.md:128-131 ("could be checked against the arm's own mutation run by count
  only. That run had no defect list to compare against").
- What's wrong:
  1. No count was checked for CL-SDD. `expected_total` comes only from mutation.csv, which is blank
     for CL-SDD, so the note says "reproduction unverified: no total in mutation.csv".
  2. A stronger check did run and passed silently. The CL-SDD repro logs include
     data/mutation-green/clsdd-N.txt, which has 14, 1 and 1 `timeout (counted as killed)` lines.
     Every one matched the generated mutants, since there is no MISMATCH note.
  3. The "count only (clsdd-1.txt has no timeout lines)" note refers to data/mutation/clsdd-1.txt
     (the red primary log). Both logs have the same basename, so the reader cannot tell which file
     is meant.
  4. The green-subset runs used the same generator, code and cap. Their totals (50) and their
     survivor lines (`file:line: description`, printed by mutate.py) are a defect list that could
     be compared, so "no defect list to compare against" is wrong.
- Why it matters: a Limitations sentence in the leaders' report contradicts both the table next to
  it and what the code actually did. It also understates how well the negative control's
  reproduction holds up.
- Fix:
  - Code: when mutation.csv has no total, fall back to mutation-green.csv `total` (labelled
    "green-subset total"). Also compare survivor lines from the logs, not only timeout lines. Put
    the directory in log names in notes (`mutation/clsdd-1.txt`). Emit a positive note such as
    "reproduction: 14 timeout lines matched (mutation-green/clsdd-1.txt)".
  - Then re-render. This needs no re-run of referee-sensitivity if the notes are recomputed from the
    existing logs and data. Otherwise edit the summary notes by hand and disclose that.
  - Narrative: say the CL-SDD mutants were checked against the green-subset mutation run of the
    same code (its timeout mutants, and survivors if added), and that the red primary run has no
    list.

### Minor (nice to have)

1. **"Every CL-SDD delivery" and "each delivered app" overstate Gate 4.** docs/report-narrative.md:31
   and :83. SPEC-003 has no Gate 4 (GATE4_SPECS; acceptance.csv has 9 rows, not 12). Say "every
   CL-SDD delivery of SPEC-001, SPEC-002 and SPEC-004".
2. **"Sessions that hit the cap have no recorded cost" is not universally true.**
   docs/report-narrative.md:119. The clsdd-2 SPEC-003 fix session ran 2294 s with ok=false and has
   `cost_usd` 0.21. That is why Totals shows 4 timeouts but 3 unknown-cost sessions for CL-SDD.
   Say "most sessions that hit the cap". Line 63 ("the comparison is marked undecided") is also too
   broad: only SPEC-003 cost and tokens are undecided, and SPEC-002/004 are still settled.
3. **"Scored … at every later stage" reverses the direction.** docs/report-narrative.md:27 and :65.
   Earlier specs' tests are re-run against later builds (referee.py:10-12). A SPEC-001 build is not
   scored at SPEC-002. Reword to "each build was scored against every referee test applicable at
   its stage, including earlier specs' tests".
4. **The negative control is used to overclaim.** docs/report-narrative.md:68 ("The tie is not an
   artefact of a weak referee") and :157-158 ("so the specs were simply within reach of a competent
   agent"). With kill rates of 0.78–0.98 on seeded mutants, the post-hoc control makes a weak
   referee unlikely. It does not exclude it, and it says nothing about why no defects escaped.
   Soften both.
5. **Equivalent mutants are mixed into "what it misses".** docs/report-narrative.md:72-75. Five of
   CL-SDD run 1's 11 survivors are in `approve_outcome` (runs/clsdd/1/SPEC-004/code/app/approvals.py:36-41),
   which nothing calls (grep finds only its definition). These mutants cannot be killed, and the
   0.78 rate understates the referee. Baseline run 1's survivor at server.py:42 is a schema-migration
   path, which is not in the narrative's list. Add one clause, for example "some survivors are in
   code the app never calls".
6. **"A test that needs git history" is the wrong diagnosis.** docs/report-narrative.md:174. The
   CL-SDD run 3 red test, `test_SPEC_003_AC6_app_unchanged_since_before_spec`, asserts
   `git diff BASELINE -- app` is empty. SPEC-004 legitimately changes app/, so it is a stale
   SPEC-003 test that would fail in the arm's own workspace too. It also needs git, which the
   mutation sandbox lacks. Describe it as stale, since that is the actual reason.
7. **The verifier "caught before delivery" table mixes semantics.** harness/report.py:679-680 and
   :692. `(lower bound)` is attached to a mean taken over known runs only (for example SPEC-002 is
   `0 [0–0] n/a×2 (lower bound)`, where the single known run is an exact 0). Also, "with nothing
   knowable on its non-final cycles" should read "their". Attach the lower-bound flag only when a
   known run contains an inexact or unknown cycle.
8. **Methods and narrative wording on referee authorship.** harness/report.py:506-508 says "by a
   separate session that saw only the specs", and docs/report-narrative.md:25 says "from the specs
   alone". In fact there were two author sessions plus implementer mechanical edits, and they saw
   specs, contracts and seed and built a reference app (ledger C2; docs/referee-authoring.md).
   Say "specs, contracts and seed".
9. **The stdout path of `report.main` is untested.** tests/test_report.py:512 covers only `--out`.
   Add a capsys test of `cli.main(["report", "--repo", …])` with a non-ASCII glyph.
10. **mutation-green clsdd-1 provenance is undocumented in the repo.** The clsdd-1 row was produced
    at b9c698a in a scratch `--out` dir and merged by hand; clsdd-2/3 ran at a41cf6f. That is
    recorded only in the git-ignored ledger. Add a short paragraph to docs/mutation-green.md, and
    mention that `--only` rewrites unselected rows as `not run`, which is why the merge was manual.
11. **The artifact page generator is not in the repo.** The ledger says report_page.py lives in the
    session scratchpad. The published page cannot be regenerated once the scratchpad is cleared.
    Commit it, for example to scripts/.
12. **Rate formatting is mixed** (`1.0`, `0.9` and `0.98` in the same column, REPORT.md:184-189 and
    :270-275). This was already parked as an rsens minor and is cosmetic. Format with `_fixed(2)`.

## Parked or deferred minors: triage

| Parked item (ledger) | Ruling here | Why |
|---|---|---|
| T1 transitive pins | leave | runs/env-freeze.txt records the venv |
| T2 Gate 1 status vocabulary; seed CRLF | leave | template text; SHA256SUMS hash committed blobs |
| T3 guard env from live os.environ; rmtree onerror deprecated | leave | fail-closed; runs complete; deprecation only |
| T4 C4 'oauth' infra regex | leave | runs complete; raw kept |
| T4 M4/M5 (verifier.md template, _token sys.exit, CYCLE_CAP, _snapshot overwrite) | leave | no effect on recorded data |
| T4 _fix_prompt None guard, spliced comment arms.py:57-59, bad [app].start | leave | cosmetic, or a builder-owned outcome that is visible in records |
| T4 test writes app/ into repo root ("fix in final review") | **should fix, not blocking** | tests/fake_claude.py:38-47 writes to `cwd/app`. I could not confirm whether any test still runs it with the repo as cwd (I did not run the full suite). app/ is not git-ignored, so it could be committed by accident. Fix: run those tests in tmp_path or add `/app/` to .gitignore |
| T5 M2 node ids on command line | leave | 6474 referee rows, no `error` from length |
| T5 Pass+parsed fails, duplicate AC rows, extra ACs, temp-dir warning, adjudication.new.csv, adversarial LOC counts helpers | leave | none affects the rendered report. Adversarial LOC including helpers is moot until I2 shows that column; mention it in the column note |
| T6 deep-research exemption name-only; dirty-harness test machine-dependent | leave | test-environment only |
| T7 referee_check bare superseded_by(), aliased getenv, doc details | leave | folded into Task 8 prep per ledger |
| mut-green: inflated `.py::` lines (symmetric), note-on-score row, no collect timeout | leave | symmetric across arms. A missing collect timeout only matters for re-runs |
| mut-green round 3/4 minors; `--only` rewrites unselected rows | **document** (Minor 10) | provenance of a hand-merged data row |
| vtokens M1 missing usage field → silent 0 | leave for this data, fix for re-runs | the controller checked 688 lines with 0 missing. analyze.py:185-189 still contradicts its own "never 0" rule. Cheap fix: return None if any message lacks a field |
| rmut negative `_diff` guard; TABLE_SOURCES ordering | leave | real data never has timeouts > killed |
| refsens non-atomic CSV write | leave | incremental write per run; data committed |
| rsens rate formatting | leave (Minor 12) | cosmetic |
| 8c9ccf7 stdout UTF-8 | accept | correct; add a test (Minor 9) |

## Declined to judge

- Arm runner, isolation, audit and secrets-scan code (arms.py, claude_run.py, workspace.py, audit.py,
  secrets_scan.py): reviewed in earlier rounds and outside the focus areas named for this review.
  I checked only their output columns as the report uses them.
- Referee test content and its fidelity to the specs: owner-approved and frozen at C2.
- CD-SDD framework behaviour (verifier sandbox, test layout): outside this repo. The report's
  framework findings come from verifier reports, which I did not re-read.
- The published artifact page and its mobile rendering: not in the repo, and the ledger records
  verification at 375, 720 and 1280.
- Gate 4 acceptance details (D1–D9 coverage): there is no committed per-delivery record beyond
  acceptance.csv. I relied on the ledger for the disclosures in the narrative.
- Whether the clsdd-1 basename collision would also be red in the arm's own workspace: that needs
  a run, which this review is not allowed to do.

## Assessment

**Ready to merge: With fixes.**

**Reasoning:** The harness and the renderer are sound. Every table matches data/, verdicts are
computed correctly from lower bounds, post-hoc measures are kept out of the verdict tables, and no
secret is in the repo. Four reader-facing honesty problems should be fixed before finishing: a 0.00
shown for an unknown run, a missing adversarial split behind "twice the test code", a green-subset
comparison that depends on timeout kills, and reproduction notes and a Limitations sentence that
misstate what was verified. All four are cheap: renderer edits, a re-render, and narrative wording.
None needs an experiment re-run.
