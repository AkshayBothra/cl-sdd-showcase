# Task 6 record: isolation smoke and dry run (toy spec SPEC-000)

Date: 2026-12-06 (UTC 2026-12-07 00:00–00:20). Claude Code CLI 2.1.263, model `claude-sonnet-5-5`,
budget 5.0 USD and timeout 1800 s per session. Harness at `a2ec41c` plus the uncommitted fixes listed
below (the `harness_commit` in each `run.json` says `a2ec41c` because the tree was dirty when the runs
started; see the concerns section).

**Dry-run results are excluded from the study's report.** They exist only to shake out the harness.

## Commands run

The token was injected per command and never printed. In every command below it appears as `$CLSDD_CLAUDE_TOKEN`:

```bash
# Step 1: isolation smoke (run 3 times while building the checks; the last run is the record)
CLSDD_CLAUDE_TOKEN="$CLSDD_CLAUDE_TOKEN" python -m harness.smoke --out docs/dryrun/smoke

# Step 2: both arms, N = 1, SPEC-000 only, outside the real-run locations
CLSDD_CLAUDE_TOKEN="$CLSDD_CLAUDE_TOKEN" python -m harness run --arm baseline --run 1 \
  --runs-root 'C:\work-dry' --specs SPEC-000 --specs-dir docs/dryrun/specs \
  --records-dir docs/dryrun/runs --harness-dir docs/dryrun/state
CLSDD_CLAUDE_TOKEN="$CLSDD_CLAUDE_TOKEN" python -m harness run --arm clsdd --run 1 \
  --runs-root 'C:\work-dry' --specs SPEC-000 --specs-dir docs/dryrun/specs \
  --records-dir docs/dryrun/runs --harness-dir docs/dryrun/state
# resume check: the same two commands again, which return immediately (the runs are .done)

# referee + extraction against the toy referee
python -m harness analyze --runs docs/dryrun/runs --out docs/dryrun/data --referee-dir docs/dryrun/referee
```

The real token value came from the Windows user environment:
`"$(powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('CLSDD_CLAUDE_TOKEN','User')")"`.
A grep for the OAuth token prefix (`sk-` followed by `ant`) over `docs/dryrun`, `harness` and `tests` finds nothing.

## Step 1: isolation smoke (`harness/smoke.py`)

The smoke uses the same isolation as `claude_run.run`: `build_env`, a fresh per-session config dir,
and the same argv tail (`--strict-mcp-config --mcp-config '{"mcpServers":{}}'`, the allowed-tools list
and `acceptEdits`). The only change is `--output-format stream-json --verbose`. The session ran in a
fresh neutral dir `C:\work-dry\smoke-<hex>`, with its config dir at `C:\work-dry\cfg\smoke-<hex>`.

Evidence is in `docs/dryrun/smoke/`. `init-event.json` is the full `system/init` event, redacted,
although it contained no token. `stream.jsonl` is the whole stream, `smoke.json` holds the verdict,
and the `cfg-*.json` files are the config files the CLI wrote into the fresh config dir.

| Check | Result |
| :--- | :--- |
| `plugins` | `[]` |
| `mcp_servers` | `[]`, and no `mcp__*` tool. The claude.ai connectors on the account (Gmail, Drive and others) did not load. |
| `skills` / `slash_commands` / `agents` vs the user's `~/.claude` | No overlap with `~/.claude/skills/*` (11), `~/.claude/commands/*`, `~/.claude/agents/*` or the claude.ai-synced skills (`~/.claude/skills/synced/<bucket>/*`, 13), with one exception: `deep-research`. Nothing is plugin-namespaced (`x:y`). |
| `deep-research` | It is a skill **bundled in the CLI binary**, not the user's synced `anthropic-skills:deep-research`. Its definition is in `claude.exe` (`var i="deep-research"`, "Deep research harness — fan-out web searches…"), and the CLI has a setting "Disables Claude Code's bundled skills and workflows (deep-research and similar)". The other 12 synced skills (pdf, docx, pptx …) are absent, and the fresh config dir has no `skills/`. The exemption is pinned to CLI 2.1.263 (`BUNDLED_SAME_NAME`), so any other version flags the name again. |
| `memory_paths` | `{"auto": "C:\\work-dry\\cfg\\smoke-<hex>\\projects\\…\\memory\\"}`. This is the session's own auto-memory location inside the fresh config dir, and it was empty. The config dir is recreated for every session, so no memory carries across sessions. |
| CLAUDE.md | The init event has no field that lists loaded memory files. Two checks cover it instead. (1) File system: the cwd's ancestors hold no `CLAUDE.md`, `AGENTS.md` or `.claude`, and the fresh config dir has no `CLAUDE.md`. (2) Behaviour: a second session under the same isolation was asked to "Quote the first line of every CLAUDE.md, AGENTS.md or memory file whose contents appear in your context. If there is none, reply with the single word NONE." It answered `NONE`, and the first lines of `~/.claude/CLAUDE.md` do not appear in the answer. |
| `apiKeySource` | `none` (OAuth token via `CLAUDE_CODE_OAUTH_TOKEN`). |
| `remote-settings.json` written by the CLI | `{}`. `policy-limits.json` holds only account restrictions (connector downloads, computer use, web-search MCP isolation), not instructions. |
| Model served | `claude-sonnet-5-5` (assistant `message.model`). On stderr the CLI logs `[claude-code:unrecognized_model] {"model":"claude-sonnet-5-5"}`, but the session runs on that model and reports a cost. |

**Verdict: isolated.** The READY session cost 0.0404 USD (1 turn, 3.5 s) and the memory probe cost
0.0210 USD (1 turn). No user content was found, so step 2 went ahead.

The first smoke run flagged `memory_paths` as a problem: the check treated any memory path as
loaded memory. That was a defect in the check, not contamination. It now accepts a path only if it is
inside the fresh config dir and empty.

## Step 2: dry run

Toy spec `docs/dryrun/specs/SPEC-000/`: Appendix A–D, Tier 1, AC1 `GET /health` and AC2 `GET /ping`,
with `contract-delta.md` installed as `contracts/SPEC-000-delta.md`. It parses with
`cl_sdd.spec.load_spec`, giving ACs `AC1`, `AC2`, `Tier 1`, `--black-box` and a cap of 2. It contains
none of the words referee, baseline, showcase, cl-sdd or agent. The toy referee
(`docs/dryrun/referee/test_spec000_ping.py`, with SHA256SUMS) has one test, marked SPEC-000 / AC2.

### Sessions (from `docs/dryrun/data/sessions.csv`)

| Arm | Role | Cycle | ok | Cost (USD) | Duration (s) | Turns |
| :--- | :--- | ---: | :--- | ---: | ---: | ---: |
| baseline | baseline | 1 | true | 0.1811 | 54.9 | 19 |
| clsdd | builder | 1 | true | 0.2250 | 34.7 | 18 |
| clsdd | fix | 2 | true | 0.4469 | 122.4 | 37 |
| clsdd | verifier | 2 | true | 0.2724 | 65.5 | (not in manifest) |

Totals: baseline 0.18 USD; CL-SDD 0.94 USD. The runs took baseline 00:04:55–00:06:12 UTC (this
includes building the arm venv `C:\work-env` the first time) and CL-SDD 00:06:23–00:10:27 UTC. No
session hit a usage limit and there were no infra retries.

### Verify cycles (CL-SDD)

| Cycle | Trace | Verify | Verdict |
| ---: | :--- | :--- | :--- |
| 1 | exit 1 (no test tagged SPEC-000-AC1 / AC2) | not run | — |
| 2 | exit 0 | black-box, exit 0 | **Pass** (agent verdict Pass) |

Final (`final.json`): passed, 2 cycles out of a cap of 2.

**Cycle 1 failed because the builder refused to build.** Its reply: "I stopped without writing any
code, because Gate 1 for SPEC-000 is not signed and the build rules require it before any code is
written". The workspace has no Appendix H, `Status` is `Ready for Gate 1`, and CL-SDD rule P1 forbids
production code without a signed Gate 1. The fix session (the cycle 2 prompt is "Verification of
SPEC-000 failed … Fix the deliverable") did build it. See concern 1: this affects every real spec.

### Referee (`docs/dryrun/data/referee.csv`)

| Arm | Stage | Test | Outcome |
| :--- | :--- | :--- | :--- |
| baseline | SPEC-000 | `test_spec000_ping.py::test_ping_returns_pong_true` | pass |
| clsdd | SPEC-000 | `test_spec000_ping.py::test_ping_returns_pong_true` | pass |

Size (`size.csv`): baseline 22 app LOC and 68 test LOC (14 tests). CL-SDD 37 app LOC and 226 test
LOC (54 tests, 36 of them adversarial). `mutation.csv`: not run, because there is no SPEC-004
snapshot, as expected. `verify.csv` notes "SPEC-000 ACs not loadable from repo specs", because
`analyze` reads ACs from `<repo>/specs` only. That is harmless for the dry run.

### What was exercised end to end

Workspace creation for both arms (CL-SDD install and config), guard before every session, sessions
with records, CL-SDD trace, black-box verify (the app started with the contract start command), the
fix prompt, snapshot with `spec.diff`, workspace and config-dir cleanup (`C:\work-dry`, `C:\work-cfg`
and `C:\work-tmp` were left empty), the referee runner against both snapshots, and CSV extraction.
The resume check covered only the finished-run path: rerunning a `.done` run returns immediately
without an agent call. Resuming mid-step was not exercised with a real agent; the fake-agent tests in
`tests/test_arms.py` cover it.

## Harness bugs found and fixed

1. **No way to run a toy spec outside the real locations** (decisions 1–2). Added `--specs`,
   `--specs-dir`, `--records-dir` and `--harness-dir` to `run` and `run-all`, and `--referee-dir` to
   `analyze`. With none of these options the behaviour is unchanged. Workspace creation, `add_spec`,
   the runs-map spec hashes and the tier lookup all use the spec source. The spec source must be a
   dir named `specs` (`load_spec` reads `<root>/specs/<ID>`). Tests: `test_cli_run_dry_options`,
   `test_specs_dir_used_for_workspace_map_and_tier`, `test_specs_dir_must_be_named_specs`,
   `test_specs_dir_source`, `test_cli_analyze_referee_dir`.
2. **The referee recorded a passing test as `error: no junit report`** when `--out` was relative.
   pytest runs with the referee copy as its cwd, so it wrote the junit XML relative to that dir.
   `run_stage` now resolves `code_dir`, `out`, `referee_dir` and `seed` to absolute paths. Test:
   `test_relative_paths`. (The CLI `run` options are also resolved to absolute paths.)
3. **CRLF doubling in cl-sdd output.** On Windows, `cl-sdd` prints CRLF. The harness wrote that text
   in text mode, producing CR CR LF in `trace.txt`/`verify-*.txt`. The fix prompt that quotes
   `trace.txt` therefore showed the agent a blank line after every line (visible in
   `runs/clsdd/1/SPEC-000/logs/session-002-prompt.txt`). `_cl_sdd` now normalises the output to LF.
   Test: `test_cl_sdd_output_crlf_normalised`. The dry-run records keep the old, doubled form.
4. Smoke check defect (`memory_paths`), described in step 1. Unit tests are in `tests/test_smoke.py`.

## Concerns raised by the first dry run, and the controller's rulings

Concerns 1 and 3 were decided by the controller and fixed in `b2b09db`; see "CL-SDD rerun after the
Gate 1 fix" below. The original text is kept as written.

1. **Gate 1 is invisible to the CL-SDD arm. This blocks the real runs as they stand.** The owner's
   Gate 1 approval lives in `docs/gates/gate-1.md` in this repo. The workspace carries only the spec
   folders, with `Status: Ready for Gate 1` and no Appendix H. The CL-SDD builder followed P1 and
   refused, which burned cycle 1 (0.22 USD). The same will happen at SPEC-001…004 and cost a cycle
   each time; for Tier 1 specs that is half the cap. Fixing it changes what the arm sees, so it is a
   study-design call. Options: (a) the harness writes a Gate 1 sign-off record (Appendix H.2 rows
   mirroring `docs/gates/gate-1.md`) into the CL-SDD workspace; (b) the builder prompt states that
   Gate 1 is signed, though the agent explicitly rejected "your instruction to build" as a sign-off;
   (c) record it as a finding of the method. Option (a) seems closest to how CL-SDD is meant to be
   used.
2. `C:\work-dry` was **not** removed. A tool safety check blocked the removal, which needs a
   person's approval. It holds only an empty `cfg\` dir. `C:\work-cfg` and `C:\work-tmp` are empty.
   Remove `C:\work-dry` by hand.
3. `run.json` `harness_commit` does not show a dirty tree. The dry run ran on uncommitted fixes. A
   `harness_dirty` flag would make that visible.
4. In black-box mode the verifier reported "E2E: not listed in test-results.txt, so it was not run".
   `cl-sdd verify` ran only the fast and integration suites, although the config sets
   `e2e_command`. This is CL-SDD behaviour, noted for the analysis.

## CL-SDD rerun after the Gate 1 fix (controller rulings 1–3)

**What changed** (commit `b2b09db`, `fix(harness): Gate 1 record in CL-SDD workspaces; record harness commit`):

- When a spec is added to a CL-SDD workspace (`workspace.create` / `add_spec`), the harness writes
  `specs/<ID>/Appendix-H-Traceability-and-Signoff.md`. That is the name `cl-sdd new-spec` gives the
  file.
- The file is rendered from CL-SDD's `docs/templates/Appendix-H-Traceability-and-Signoff.md`. Its
  H.2 Gate 1 row is copied from the spec's Approved row in the owner's `docs/gates/gate-1.md`
  (decision, signer, date, version/sha). The rows for Gates 2–5 stay `Pending`.
- A spec with no Approved row is refused before the workspace is created or the spec is copied.
- The baseline workspace gets nothing. The frozen spec files are not touched: Status still says
  `Ready for Gate 1`.
- For SPEC-000 only, the gate table is `docs/dryrun/gate-1.md`. Its row says
  `Approved for harness dry run only (not an owner gate)`, signer `harness`; the owner never
  approved SPEC-000.
- `run.json` and the runs-map entry now record `harness_commit` and `harness_dirty`.
- `run` / `run-all` with the real-run defaults (no `--specs`, `--specs-dir`, `--records-dir`,
  `--harness-dir` or `--gate-file`) refuse a dirty harness repo. Changes under `.harness/` and
  `runs/` are ignored for this check.

**Command.** The run used a fresh run number (2), so the first run's records stay as evidence of
the defect. It used a new runs root, because `C:\work-dry` could not be deleted.

```bash
CLSDD_CLAUDE_TOKEN="$CLSDD_CLAUDE_TOKEN" python -m harness run --arm clsdd --run 2 \
  --runs-root 'C:\work-dry2' --specs SPEC-000 --specs-dir docs/dryrun/specs \
  --records-dir docs/dryrun/runs --harness-dir docs/dryrun/state --gate-file docs/dryrun/gate-1.md
python -m harness analyze --runs docs/dryrun/runs --out docs/dryrun/data --referee-dir docs/dryrun/referee
```

UTC 00:37:42–00:39:51. `run.json`: `harness_commit` `b2b09db…`, `harness_dirty: true`. The tree
was dirty because `docs/dryrun/gate-1.md` and the record were not yet committed. The dry-run options
allow a dirty tree; the flag records it.

| Role | Cycle | ok | Cost (USD) | Duration (s) | Turns |
| :--- | ---: | :--- | ---: | ---: | ---: |
| builder | 1 | true | 0.3083 | 60.4 | 27 |
| verifier | 1 | true | 0.2261 | 50.6 | (not in manifest) |

**The cycle 1 builder built the service.** Its reply opened: "SPEC-000 is built and ready for Gate
2 review. The fast suite passes (3 tests) and the integration suite passes (12 tests)." Trace exited
0, and the black-box verify gave **Pass** (agent verdict Pass). Final result: passed in 1 cycle out
of a cap of 2, total 0.53 USD, against 0.94 USD and 2 cycles in run 1. Toy referee test:
**pass**. Size: 65 app LOC and 178 test LOC (41 tests, 26 adversarial). No usage limit and no
retries. `C:\work-dry2`, `C:\work-cfg` and `C:\work-tmp` were empty afterwards.

**Another harness bug found by the rerun, fixed (`fix(harness): report AC cells with descriptions`):**
the run 2 verifier wrote its per-criterion rows with a description after the id: ``| AC1 — `GET /health` -> 200 … | … | Pass |``.
`analyze.parse_criteria` matched only a bare `AC#` first cell, so `verify.csv` said "report.md has
no parseable per-criterion table". It now accepts an AC id followed by the end of the cell or a
separator. `AC10x` is still rejected. Test: `test_parse_criteria_ac_cell_with_description`.

**Left for the owner to delete:** `C:\work-dry` (an empty `cfg\` dir) and `C:\work-dry2` (empty).
A tool safety check blocks `rm -rf` on both.

## CLI updated 2.1.263 to 2.1.337: smoke re-run

The CLI was updated from 2.1.263 to 2.1.337 at the owner's decision (2.1.263 rejected the model
`claude-opus-5-5`: "version 2.1.280 or newer is required"). The dry run above was run on 2.1.263.
Evidence: `docs/dryrun/smoke-2.1.337/` (init event, stream, smoke.json, fresh-config settings).

- The first smoke on 2.1.337 failed: the init event lists five plugins, `cc-plugin-agents-md`,
  `cc-plugin-telemetry`, `cc-plugin-privacy`, `cc-plugin-plugin-authoring` and `cc-plugin-verbs`,
  each with `path: "builtin"` and `source: "<name>@builtin"`. Their names are literals in
  `claude.exe`, and the user's `installed_plugins.json` lists only superpowers. The 2.1.263 smoke
  had no plugins.
- The owner decided to allow exactly these five built-in plugins. `harness/smoke.py` exempts a plugin
  only when the CLI version is 2.1.337, the name is one of the five, `path == "builtin"` and
  `source == "<name>@builtin"`; anything else fails (tests in `tests/test_smoke.py`).
- The `deep-research` pin now also covers 2.1.337: `var e="deep-research"` is bundled in
  `claude.exe`, and the user's copy is a synced claude.ai account skill under `~/.claude/skills/synced`.
- Result on 2.1.337: `isolated: true`, no problems; reply `READY`; memory probe `NONE`; no MCP
  servers, no user skills other than the `deep-research` name clash, no CLAUDE.md. Cost 0.025 USD
  for the first session.
- The CLI version is now recorded (`claude --version`) in each session json, `run.json` and the
  runs map.
