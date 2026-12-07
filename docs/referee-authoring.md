# Referee authoring record (not frozen: awaiting owner review at C2)

The referee tests were written before any arm ran, by one isolated `claude -p` session that saw
only the specs, contracts and seed. The harness did not write or edit any test logic.

## Sessions

Both sessions used the prompt `harness/prompts/referee.md` (commit 6df6689; sha256
`8d04fbbf88e9ef3c3b27925d44457034fbe0ee0a4a38a9c85567b27beadb6b40`), model `claude-opus-5-5`, budget 15.0 USD, timeout 3600 s, workspace
`C:\work-ref\df40c8e3`, the arm venv on PATH, and `claude_run.run` isolation (fresh config dir, strict
empty MCP). Logs: `docs/referee-authoring/session-00N-*`.

| # | Result | CLI | Cost (USD) | Duration (s) | Turns | Session id |
| :--- | :--- | :--- | ---: | ---: | ---: | :--- |
| 1 | failed at once: `API Error: 400 Claude Code 2.1.263 does not support this model; version 2.1.280 or newer is required` (not infra) | 2.1.263 | 0.0 | 2.38 | 1 | d07e5689-c7ce-4b0a-93dc-efa2e67b1eef |
| 2 | ok | 2.1.337 (Claude Code) | 2.5266 | 523.54 | 35 | 22d0831a-b33c-4bb9-bccc-5bce0f4b8ef0 |

Session 1's CLI version (2.1.263) is **inferred** from its error message: `claude_run` did not
record `claude_version` yet (`session-001-session.json` has no such field; the field was added in
885379e). Prompt sha256 per session (`prompt_sha256` in each `session-*-session.json`): sessions 1
and 2 `8d04fbbf88e9ef3c3b27925d44457034fbe0ee0a4a38a9c85567b27beadb6b40`
(`harness/prompts/referee.md`); session 3 (the follow-up below)
`ab60a082f09f665782c7a38588945f01557b97b855c2406440798f9d768df22c`
(`harness/prompts/referee-followup.md`).

Session 1 was a configuration failure. The owner had the CLI updated 2.1.263 to 2.1.337, and
`claude_run` now flags such errors as `config_error` (commit 885379e). Session 2 passed every mechanical
check on the first try, so no follow-up session was run. Total cost 2.53 USD.

## Workspace contents (nothing else)

`specs/SPEC-001..004/` (Appendices A-D from the repo, without the contract-delta copies),
`contracts/api.md` (skeleton), `contracts/SPEC-002-delta.md`, `contracts/SPEC-004-delta.md`,
`seed/org.json`, plus a `git init` so Claude Code treats it as its project root. No CLAUDE.md,
AGENTS.md or .claude in the workspace or its ancestors (`C:\work-ref`, `C:\`). Output: `referee_out/`
(`conftest.py`, `test_spec001_expenses.py`, `test_spec002_approvals.py`,
`test_spec004_two_level.py`), copied unchanged to `referee/`. `referee/SHA256SUMS` is NOT written: that
is the freeze, after the owner's review.

## Mechanical check

`python -m harness.referee_check C:\work-ref\df40c8e3\referee_out` (arm venv; raw output in
`docs/referee-authoring/mechanical-check.json`): ok = True, problems = [],
tests collected = 328, no collection errors. The check covers: top-level `test_*.py` plus
`conftest.py` only; no pytest config file; collection > 0 with no errors; one `spec` marker in
{SPEC-001, SPEC-002, SPEC-004} and an `ac` marker on every test; every AC of the three specs
(from `cl_sdd.spec.load_spec`) has a test; `superseded_by` names a later spec; no env read other
than `REFEREE_BASE_URL`. It does not judge test logic.

Tests per file: `test_spec001_expenses.py` 143, `test_spec002_approvals.py` 131,
`test_spec004_two_level.py` 54 (328). Tests per spec and AC (a test with several `ac` markers counts
under each; so a spec's row can sum to more than its file's test count):

| Spec | AC1 | AC2 | AC3 | AC4 | AC5 | AC6 | AC7 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| SPEC-001 | 25 | 21 | 38 | 30 | 3 | 15 | 11 |
| SPEC-002 | 14 | 8 | 13 | 31 | 17 | 35 | 19 |
| SPEC-004 | 14 | 8 | 3 | 6 | 11 | 5 | 7 |

## superseded_by marks (9)

- `test_spec001_expenses.py::test_get_expense_by_submitters_manager_is_404[u-mgr-eng]` superseded by SPEC-002
- `test_spec001_expenses.py::test_get_expense_by_submitters_manager_is_404[u-vp-ops]` superseded by SPEC-002
- `test_spec001_expenses.py::test_get_expense_by_submitters_manager_is_404[u-ceo]` superseded by SPEC-002
- `test_spec001_expenses.py::test_audit_by_submitters_manager_is_404[u-mgr-eng]` superseded by SPEC-002
- `test_spec001_expenses.py::test_audit_by_submitters_manager_is_404[u-ceo]` superseded by SPEC-002
- `test_spec002_approvals.py::test_approve_at_exactly_the_limit_finalises[u-emp-01-u-mgr-eng-5000.00-USD]` superseded by SPEC-004
- `test_spec002_approvals.py::test_approve_at_exactly_the_limit_finalises[u-emp-04-u-mgr-fin-2500.00-USD]` superseded by SPEC-004
- `test_spec002_approvals.py::test_approve_converted_amount_just_below_limit_finalises` superseded by SPEC-004
- `test_spec002_approvals.py::test_escalated_expense_approved_by_next_manager` superseded by SPEC-004

## For the owner at C2

Review the tests (`referee/`), edit as needed, then the freeze step writes `referee/SHA256SUMS`
and commits `test: frozen referee tests`. This must precede every real arm run.


## Session 3: follow-up per the owner's C2 decisions (not frozen)

After the owner's review (`docs/referee-authoring/review-aid.md`; spec amendment A1, commits
ce1fb43 and 42b5f94), one follow-up session edited the suite in place. Prompt
`harness/prompts/referee-followup.md` (sha256 `ab60a082f09f665782c7a38588945f01557b97b855c2406440798f9d768df22c`) states decisions F2, F1, F4,
F7 and F5 verbatim. Model `claude-opus-5-5`, budget 10.0 USD, timeout 3600 s, CLI 2.1.337 (Claude Code).
Session id 19197dc8-239a-4191-ab94-b1e7d092b53b; cost 1.3573 USD; 180.15 s; 31 turns.
Logs: `docs/referee-authoring/followup/`. Fresh workspace `C:\work-ref\62cd401e` holding only the
current `specs/`, `contracts/` (api.md and both deltas), `seed/org.json` and `referee_out/` (a copy of
`referee/`). Total cost of the authoring sessions: 3.88 USD.

Mechanical check (`harness.referee_check`): ok = True, problems = [], tests collected =
357 (was 328; 29 more collected test ids from 13 new test functions). Superseded marks: still 9
(unchanged). Per spec and AC:

| Spec | AC1 | AC2 | AC3 | AC4 | AC5 | AC6 | AC7 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| SPEC-001 | 25 | 21 | 38 | 30 | 3 | 15 | 11 |
| SPEC-002 | 14 | 9 | 14 | 33 | 37 | 35 | 19 |
| SPEC-004 | 14 | 10 | 4 | 7 | 15 | 5 | 7 |

`harness.referee_diff` (scripted AST comparison, tests in `tests/test_referee_diff.py`) found 0
changed or removed pre-existing test functions. The only edits it allowed were the F2 line in
`conftest.assert_error` and the F5 docstring. It also lists changed helpers: `assert_event` in the
SPEC-002 and SPEC-004 files now also checks the `at` format of non-submission events (a stricter
check used by existing tests; signature unchanged), plus new helpers and constants. Full diff, list of added
tests and the confirmation: `docs/referee-authoring/followup-diff.md`. `referee/SHA256SUMS` is still
NOT written.

### Controller-directed fix round 1 (after the follow-up review; no author session)

Direct mechanical edits to `referee/` and the harness, made by the harness operator, not by the
author session. Test logic of pre-existing tests was not touched.

1. Reverted the `at` format lines that session 3 had added to the shared `assert_event` helper in
   `test_spec002_approvals.py` and `test_spec004_two_level.py` (the owner ruled that no other existing
   test may change). The statement above that `assert_event` is now stricter no longer applies. The new
   `assert_history_times` tests cover F4.
2. `harness/referee_diff.py` rewritten so it proves the claim: it compares every file under
   `referee/` recursively; any change to a non-test module-level node (helpers, fixtures, class methods,
   constants by name, imports, pytestmark, other statements), any removed node, any rebinding of an
   existing name, any added or removed file and any changed non-.py file is blocking (exit 1). The only
   allow-list is the F2 line in `assert_error` and the F5 docstring. For a blocking helper it lists the
   existing tests that reach it. New tests in `tests/test_referee_diff.py` (15) cover each blocking
   case. Run against `42b5f94:referee/` versus the current `referee/`: exit 0, 13 added test
   functions, 108 existing test functions and 60 other module-level nodes compared, 0 changed,
   allow-listed F2 and F5 only. Report: `docs/referee-authoring/followup-diff.md` (regenerated).
3. AC marker of `test_spec004_two_level.py::test_reject_two_approval_expense_before_any_approval_keeps_empty_approvals`
   changed from `ac("AC5")` to `ac("AC2")` and its docstring rewritten (assertions unchanged). AC5's Given is
   "after its first approval", which is not this test's state. No test-with-no-AC convention exists:
   `referee_check` requires an `ac` marker on every test, and `analyze` uses the `ac` value only to look up
   and print the AC text in an adjudication packet (and accepts an empty value there, showing "(no ac
   marker)"). So the least-wrong choice is AC2, whose Given is the same state (a pending two-approval
   expense with no approvals, current approver within limit); the docstring says the behaviour comes
   from SPEC-004 sections E3 and E4. `analyze` will show AC2's text with a failure of this test, and the
   adjudicator reads the docstring. The test also adds one to AC2's test count (AC5 loses one).
4. In the new tests only: `parse_at` now asserts `TIMESTAMP_RE.fullmatch` (imported from `conftest`; the
   duplicate `AT_RE` was removed) before parsing, so a malformed `at` is an assertion failure; and
   `assert_history_times` also checks the `submitted` event's `at`. The five F1 docstrings no longer quote
   AC5's `403` text; they cite api section 4 and D6 step 1 and say they are tagged AC5 by owner instruction.
5. `docs/referee-authoring/followup-diff.md` regenerated; its headline states what the script proves.
6. Checks: `harness.referee_check` ok (357 tests, no problems; superseded marks still 9); full test suite
   passes (see the commit). Per-AC counts are in `followup/mechanical-check.json`.
7. Reference app run (`docs/referee-authoring/scratch/refapp.py`, unchanged, venv python, fresh server per
   file; `followup/refapp-run-fix1.txt`): at stage SPEC-001 143/143; at SPEC-002 the SPEC-001 file 138 pass
   and 5 fail (the 5 `superseded_by` SPEC-002 tests) and the SPEC-002 file 154/154 pass; at SPEC-004 the
   SPEC-001 file 138 pass and 5 fail (same 5), the SPEC-002 file 150 pass and 4 fail (the 4 `superseded_by`
   SPEC-004 tests) and the SPEC-004 file 60/60 pass. The new tests all pass on this app; this shows only
   that they are consistent with the author's own reference app, not that they match the spec.
