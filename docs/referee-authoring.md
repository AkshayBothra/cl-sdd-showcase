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
