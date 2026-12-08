# Re-review of the final-review fix round (8c9ccf7..4ab9791)

## Finding Verdicts
- I1: ADDRESSED. harness/report.py Qty.cell/_qty now track run_known and show n/a x K in the range (REPORT.md SPEC-003 baseline row: `0.46 [0.68-0.70] n/a x1 (lower bound)`, tokens likewise). Test test_qty_wholly_unknown_run_is_na_in_range_not_zero added. The mean sits below the range because the unknown run counts 0 in the lower-bound mean. That is truthful and the cost section's intro now says so, but a reader could still stumble on a mean outside its own range (minor, see below).
- I2: ADDRESSED. _size adds adversarial and outside-adversarial columns (REPORT.md size table), with a column note and a fallback when size.csv lacks the columns. Narrative now says most of the difference is verifier adversarial tests; the builder-vs-baseline test-count claim is limited to "by the final spec" and matches the table (SPEC-003/004: 165/180 vs 306/316).
- I3: ADDRESSED. narrative gives both orderings, no digits, labelled exploratory, "not a verdict either way". Matches data (green 0.97 vs 0.93 with timeouts; 36/44/49 vs 47/49/40 by failing test).
- I4: ADDRESSED. referee_sensitivity.py now checks timeouts and survivors, falls back to mutation-green.csv total, names logs with directory, emits positive notes. Summary CSV: columns 1-8 identical, only notes changed (verified with git diff). The Limitations sentence now matches the notes (baseline matched on count and listed mutants; CLSDD vs green-subset run; in-time kills by count only).
- Minors: 1 (Gate 4 scope), 2, 3, 4, 5, 6, 7 ("their"), 8, 9 (capsysbinary stdout test), 10 (docs/mutation-green.md provenance), T4 app/ cwd guard (fake_claude refuses repo root + test), vtokens M1 (transcript_tokens returns None on a missing field): ADDRESSED. Minor 11 (report_page.py not committed) and 12 (rate formatting) not addressed; both were optional/cosmetic.

## New Breakage in the Fix Diff
- Changed test assertions: all encode the finding. test_mutation_and_size (extra columns), test_wholly_unknown_run... (0.00 minimum removed, I1), reproduction tests (old `== []` / "count only" were the behaviour I4 called wrong; new assertions are stricter: they require a positive note and MISMATCH detection, still tested for a bad survivor line). None hides a regression.
- check_narrative: run directly on docs/report-narrative.md, passes.
- Low: `0.46 [0.68-0.70]` mean below range may read as an error; the intro sentence explains it, but a footnote on the row is absent. Not blocking.
- Low: the new `--recheck-reproduction` path rewrote committed notes by regeneration, guarded by a refusal if regenerated mutants differ from scored rows (tested). Disclosed in docs/referee-sensitivity.md.

## Out-of-Scope Observations
- Narrative sentence "tests ... fewer in number" holds only for SPEC-003/004; SPEC-001/002 builder tests exceed the baseline. It is scoped by "By the final spec", so acceptable.

## Verdict
APPROVED. All four Important findings and the should-fix/cheap Minors are addressed; open items are only Minor 11 and 12 (optional) and the mean-below-range readability nit.
