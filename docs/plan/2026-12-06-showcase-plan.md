# CL-SDD Showcase (Part B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the same expense-approval service twice from identical specs (a baseline arm and a CL-SDD arm, N = 3 runs each), measure both against frozen held-out referee tests, and publish an evidence report in which every number traces to a raw data file.

**Architecture:** A private repo `AkshayBothra/cl-sdd-showcase` holds the skeleton, specs, frozen referee tests, a Python harness, run records and the report. The harness runs each arm in a fresh workspace under `C:\clsdd-runs\` (outside the repo and outside the user profile). It calls `claude -p` with a clean, isolated Claude config, snapshots every step into `runs/`, and extracts metrics into `data/*.csv`. The CL-SDD arm uses the real `cl-sdd` tool installed from `C:\Workspaces\CD-SDD` at a recorded commit.

**Tech Stack:** Python 3.12+ (dev box has 3.14), FastAPI + uvicorn + SQLite (app), pytest + httpx (tests), Claude Code CLI 2.1.263, `cl-sdd` v1.4, Git Bash.

**Spec:** `C:\Workspaces\CD-SDD\docs\design\2026-12-06-v1.4-gap-fixes-and-showcase-design.md`, section 6 (Part B), sections 2 (anti-goals) and 8 (owner tasks). Task 1 copies it to `docs/design.md` in the showcase repo.

## Global Constraints

- Every agent role in both arms uses `claude-sonnet-5-5`; same `max_budget_usd = 5.0` and `timeout_s = 1800` per session in both arms.
- N = 3 runs per arm; if subscription usage limits intervene, N = 2 for **both** arms, never drop SPEC-003/004.
- Specs: SPEC-001 (Tier 2, submit and list), SPEC-002 (Tier 1, approval), SPEC-003 (Tier 1, Legacy Characterization of the 001/002 code), SPEC-004 (Tier 1, two-level approval above a threshold). Each has ≤ 7 acceptance criteria. Specs are written once, approved at Gate 1, then used unchanged by both arms.
- Interface contract (pinned in every spec's Interface Contracts field and in `contracts/api.md`): identity via header `X-User-Id` naming a seeded user; seed file `seed/org.json`; start command `python -m app --port <p> --db <path> --seed seed/org.json`; `GET /health` → 200.
- Retry cap in the CL-SDD arm: 3 verify cycles for Tier 2, 2 for Tier 1. The verifier is black-box for Tier 1 specs.
- Baseline arm: exactly one agent session per spec document; no CL-SDD files in its workspace.
- No arm workspace or prompt may contain the referee tests, the showcase repo path, or the other arm.
- Arm sessions load no user instructions, memory, plugins, hooks or MCP servers. Only the CL-SDD arm's installed `CLAUDE.md` may load.
- Every number in `REPORT.md` is generated from, or links to, a file in `data/` or `runs/`. If CL-SDD does not win on a measure, the report says so.
- The repo stays private until the owner decides otherwise. Push only to `AkshayBothra/cl-sdd-showcase`. `gh` commands use `GH_TOKEN=$(gh auth token -u AkshayBothra)`.
- No secrets in the repo: the Claude token lives only in an environment variable.

## Owner checkpoints (hard stops: execution waits for the owner)

| # | After | Owner does | Est. time |
|---|---|---|---|
| C1 | Task 2 | Gate 1: approve (or amend) SPEC-001..004. Approve `docs/adjudication-rules.md` (severity scale, classification rules). Run `claude setup-token` and set `CLSDD_CLAUDE_TOKEN` in the user environment. | 45 min |
| C2 | Task 7 | Review the referee tests for fidelity to the specs, then approve the freeze. | 1 h |
| C3 | Task 8 | Gate 4: run the verifier's acceptance script for each CL-SDD-arm delivery of SPEC-001, 002 and 004 (9 total) and record the decision. Log human time. | ~90 min |
| C4 | Task 9 | Adjudicate every referee failure under the C1 rules (real defect / referee error / spec ambiguity, with severity and defect id). | ~1 h |
| C5 | Task 10 | Read REPORT.md and the artifact page; decide on sharing. | 30 min |

## Review Focus

1. **A usage limit hits mid-session.** A half-edited workspace must not become the delivery. The step is rolled back to the previous step's commit and retried as an infra retry, which is recorded but not counted (test in Task 4).
2. **The app from an arm fails to start for a referee stage.** Every referee test of that stage fails. They are recorded as one `app-start-failure` and never silently skipped (test in Task 5).
3. **Referee leakage.** If an arm workspace or prompt contains `referee`, the showcase repo path, or a referee file hash, the harness aborts before any agent call (test in Task 3).
4. **A stray process holds a port.** The referee and verify app processes are killed as a tree, and each stage uses a fresh free port and a fresh DB (test in Task 5).
5. **Paths with spaces and Windows separators** in the runs root and the workspaces (test in Task 3).

---

### Task 1: Showcase repo, skeleton and pinned environment

**Files:**
- Create: `README.md`, `.gitignore` (`.venv/`, `__pycache__/`, `.harness/`), `docs/design.md` (copy of the design doc), `skeleton/app/__init__.py` (empty), `skeleton/seed/org.json`, `skeleton/contracts/api.md` (placeholder heading; Task 2 fills it), `skeleton/requirements.txt`, `harness/__init__.py`, `harness/env.py`, `tests/test_skeleton.py`

**Interfaces:**
- Produces: `harness.env.ensure_venv(repo: Path) -> Path` (creates `.venv` at the repo root from `skeleton/requirements.txt` if it is absent or stale by requirements hash, and returns the venv `python` path); `harness.env.venv_path_prefix(repo: Path) -> str` (the directory to prepend to `PATH` so that `python` resolves to the venv).
- Seed shape (Task 2 and the referee rely on it): `{"users": [{"id": "u-…", "name": "…", "manager_id": "u-…"|null, "approval_limit_usd": "decimal string"}], "fx_to_usd": {"USD": "1", "EUR": "…", "GBP": "…", "INR": "…"}, "two_level_threshold_usd": "1000.00"}`. The seed has at least one 3-level chain, 8 or more non-manager employees, and one manager with limit `"0"`.

- [ ] **Step 1:** `git init -b main` at `C:\Workspaces\cl-sdd-showcase`. Create the private GitHub repo: `GH_TOKEN=$(gh auth token -u AkshayBothra) gh repo create AkshayBothra/cl-sdd-showcase --private --source . --remote origin`.
- [ ] **Step 2: Failing tests** in `tests/test_skeleton.py`:
  - `test_seed_shape`: every `manager_id` resolves to a user, there are no cycles, at least one chain is 3 deep, there are 8 or more users with no reports, and all money values parse as `Decimal` with ≤ 2 places.
  - `test_requirements_pinned`: every line is `name==version`.
  - `test_skeleton_has_no_clsdd_or_referee`: no path under `skeleton/` contains `cl-sdd`, `CLAUDE`, `AGENTS` or `referee`.
- [ ] **Step 3:** Write the seed. Pin `fastapi`, `uvicorn`, `httpx` and `pytest` to the current versions that install on the dev box's Python (check with a scratch `pip install`, then record the exact versions). Implement `env.py`.
- [ ] **Step 4:** Run `python -m pytest tests -q` and expect PASS. Then `python -c "from harness.env import ensure_venv; from pathlib import Path; print(ensure_venv(Path('.')))"` and expect it to print a venv python path. Running it a second time must not rebuild.
- [ ] **Step 5:** Commit `chore: showcase skeleton, seed and pinned environment` and push.

### Task 2: Specs, contract and adjudication rules (most capable model; ends at C1)

**Files:**
- Create: `specs/SPEC-00{1,2,3,4}/Appendix-{A,B,C,D}-*.md`; fill `skeleton/contracts/api.md`; `docs/adjudication-rules.md`; `docs/gates/gate-1.md` (an approval table that the owner fills); `tests/test_specs.py`

**Interfaces:**
- Consumes: the seed shape (Task 1).
- Produces: spec folders that `cl-sdd` parses, following the Appendix field names in `C:\Workspaces\CD-SDD\docs\templates\`:
  - **Feature area:** `expenses` (SPEC-001, 003) or `approvals` (SPEC-002, 004).
  - **Context Manifest:** `` `app/**` ``.
  - **ADRs touched:** `None`.
  - **Interface Contracts:** `contracts/api.md`.
  - **Risk Tier:** as in Global Constraints.
  - **Work Classification:** `New Feature` (001, 002), `Legacy Characterization` (003), `Enhancement` (004).
  - Acceptance criteria `AC1`…`AC≤7` in Appendix C.

Contract decisions to pin in `contracts/api.md` (the spec author writes the exact JSON shapes and error bodies):
- Money is a JSON string with exactly 2 decimals, and amount must be > 0.
- Currencies are USD, EUR, GBP and INR. A limit comparison converts the amount with the seed's `fx_to_usd` using exact `Decimal` arithmetic.
- A missing or unknown `X-User-Id` gives 401. Reading another user's expense when you are not in its approval chain gives 404. A validation error gives 422 with the offending field named.
- Self-approval gives 403.
- An approval above the approver's limit escalates to the approver's manager.
- Every state change appends to `GET /expenses/{id}/audit`.
- SPEC-004: an expense at or above `two_level_threshold_usd` needs two distinct approvers, each within limit, before it becomes `approved`.

- [ ] **Step 1: Failing tests** in `tests/test_specs.py`:
  - For each spec: load it with `cl_sdd.spec` from `C:\Workspaces\CD-SDD\tools` (path from env `CLSDD_REPO`, default that path). Assert 1–7 ACs, the right tier and work type, and that the Interface Contracts field names `contracts/api.md`.
  - No spec text contains `referee`, `baseline` or `showcase`.
- [ ] **Step 2:** Write the specs, the contract and `docs/adjudication-rules.md`, then run the tests and expect PASS.
  - Severity scale: S1 data loss, wrong money or authz bypass; S2 a wrong status, code or state on a specified path; S3 a cosmetic or error-shape mismatch.
  - Classification: real defect, referee-test error (excluded from both arms) or spec ambiguity (excluded from both arms and listed). Several failing tests with one cause form one defect id. An app that fails to start is one S1 defect for that stage.
- [ ] **Step 3:** Commit `docs: specs SPEC-001..004, API contract, adjudication rules` and push.
- [ ] **Step 4: STOP at C1.** The owner approves Gate 1 (fills in `docs/gates/gate-1.md`), approves the adjudication rules, and sets `CLSDD_CLAUDE_TOKEN`. Specs are frozen after this point: record their SHA-256 in `specs/SHA256SUMS` and commit.

### Task 3: Isolated agent runner and arm workspaces

**Files:**
- Create: `harness/claude_run.py`, `harness/workspace.py`, `harness/prompts/{baseline,builder,fix,referee}.md`, `tests/fake_claude.py`, `tests/test_claude_run.py`, `tests/test_workspace.py`

**Interfaces:**
- `claude_run.run(prompt: str, cwd: Path, model: str, budget: float, timeout_s: int, log_dir: Path) -> SessionResult`
  - `SessionResult` fields: `ok`, `exit_code`, `cost_usd`, `duration_s`, `num_turns`, `session_id`, `result_text`, `infra_error: bool`, `raw_path: Path`.
  - Builds the environment: `CLAUDE_CONFIG_DIR = <repo>/.harness/claude-config` (created fresh with only `settings.json` `{}`), `CLAUDE_CODE_OAUTH_TOKEN` from `CLSDD_CLAUDE_TOKEN` (exit with a clear error if unset), and the venv prefix on `PATH`.
  - Command: the CD-SDD adapter argv with `--strict-mcp-config --mcp-config '{"mcpServers":{}}'` added. The prompt goes on stdin, and the process tree is killed on timeout.
  - Writes the raw JSON and the prompt text to `log_dir`.
  - `infra_error` is true when the session is not ok and the result text or subtype matches usage, rate limit or overloaded.
- `workspace.create(arm: Literal["baseline","clsdd"], run: int, runs_root: Path, specs: list[str], clsdd_repo: Path) -> Path`
  - Copies `skeleton/` and the listed spec folders into `runs_root/<arm>-<run>/`, then runs `git init` and a commit.
  - For `clsdd`, it also runs `bash <clsdd_repo>/scripts/install-cl-sdd.sh <ws>` and writes `cl-sdd.config.toml` with `profile = "solo-lite"`, `deliverable = ["app"]`, `[app].start = "python -m app --port {port} --db {db} --seed seed/org.json"`, all suite and mutate commands as `python -m pytest …`, and the models and budgets from Global Constraints.
  - Refuses a dirty `clsdd_repo` and records its commit in `<ws>/.harness-meta.json`.
- `workspace.add_spec(ws: Path, spec_id: str) -> None` copies the next spec folder in (chaining).
- `workspace.guard(ws: Path, prompt: str) -> None` raises `LeakError` when:
  - the workspace or the prompt contains `referee`, the showcase repo path, or any hash from `referee/SHA256SUMS`;
  - any ancestor of `ws` holds `CLAUDE.md`, `AGENTS.md` or `.claude/`;
  - a `baseline` workspace contains `CLAUDE.md`, `AGENTS.md`, `rules/` or `tools/cl_sdd`.
- Default `runs_root`: `C:\clsdd-runs`. `C:\Users\user\.claude` is an ancestor of `%TEMP%`, so it cannot be used.

- [ ] **Step 1: Failing tests** (`fake_claude.py` mimics the Claude JSON as in CD-SDD `tools/tests/fake_agent.py`, with modes `ok`, `usage_limit` and `budget`):
  - `test_ok_session_recorded`: cost, turns and session are parsed, and the raw JSON and prompt files are written.
  - `test_usage_limit_is_infra`: `infra_error` is True.
  - `test_budget_exhausted_not_infra`: not ok and `infra_error` is False.
  - `test_missing_token_exits_clearly`.
  - `test_config_dir_clean`: the config dir contains only `settings.json`.
  - `test_baseline_ws_has_no_clsdd`.
  - `test_clsdd_ws_installed_and_configured`: `cl-sdd trace SPEC-001` exits with 0 or 1, never 2.
  - `test_guard_ancestor_claude_md` (a `tmp_path` with a `CLAUDE.md` parent).
  - `test_guard_referee_leak`.
  - `test_runs_root_with_spaces`.
- [ ] **Step 2:** Implement and run the tests; expect PASS. Write the prompts.
  - `baseline.md`: "Implement the spec in `specs/<ID>/` in `app/`; the contract in `contracts/api.md` is binding; write tests under `tests/`, run them with `python -m pytest`, make them pass." It contains no CL-SDD vocabulary beyond the spec files themselves.
  - `builder.md`: "You are the BUILDER for <ID> under CLAUDE.md; tag tests `<ID>-AC#`; make the fast and integration suites pass."
  - `fix.md`: "Verification of <ID> failed; the report and trace output follow verbatim; fix the deliverable; never weaken tests."
  - `referee.md`: see Task 6.

  Each prompt's SHA-256 is recorded in every session log.
- [ ] **Step 3:** Commit `feat(harness): isolated claude runner and arm workspaces`.

### Task 4: Arm runners (resumable)

**Files:**
- Create: `harness/arms.py`, `harness/__main__.py`, `tests/test_arms.py`

**Interfaces:**
- `arms.run_baseline(run: int, runs_root: Path, repo: Path) -> None`: one session per spec, in the order 001→004. After each spec, commit in the workspace and snapshot.
- `arms.run_clsdd(run: int, runs_root: Path, repo: Path) -> None`: for each spec, the steps are:
  1. a builder session;
  2. `cl-sdd trace`;
  3. if trace passes, `cl-sdd verify <ID>` (with `--black-box` for Tier 1);
  4. on trace failure or verdict Fail, a fix session with the trace output and the `verification/report.md` text, then back to step 2;
  5. stop at the cap (Tier 2: 3 cycles, Tier 1: 2). The delivery is whatever exists at that point.
- Snapshot layout: `runs/<arm>/<run>/<ID>/{code/ (app/, tests/, git diff), sessions/<k>-<role>.json, cycles/<c>/{trace.txt, verification/}}`. Each step writes `runs/<arm>/<run>/<ID>/.done/<step>`; a rerun skips completed steps.
- Infra error: `git reset --hard` to the commit before the step and retry, up to 5 times. Each infra retry is recorded in `sessions/` with `infra_retry: true`.
- `python -m harness run --arm baseline|clsdd --run N [--runs-root PATH]` and `python -m harness run-all --n 3` (interleaves B1, C1, B2, C2, B3, C3).

- [ ] **Step 1: Failing tests** use a fake claude that writes a working toy app from a fixture, plus the real `cl-sdd` with the verifier adapter pointed at the fake:
  - `test_baseline_one_session_per_spec`.
  - `test_clsdd_fail_then_pass_two_cycles`: verify Fail on cycle 1 and Pass on cycle 2, giving 2 cycle folders and a fix prompt that contains the report text.
  - `test_clsdd_tier1_cap_two`.
  - `test_trace_failure_counts_as_cycle`.
  - `test_infra_retry_rolls_back` (Review Focus 1).
  - `test_resume_skips_done_steps`.
  - `test_guard_called_before_every_session`.
- [ ] **Step 2:** Implement and run the tests; expect PASS. Commit `feat(harness): resumable baseline and CL-SDD arm runners`.

### Task 5: Referee runner and analysis extractors

**Files:**
- Create: `harness/referee.py`, `harness/analyze.py`, `tests/test_referee.py`, `tests/test_analyze.py`

**Interfaces:**
- `referee.run_stage(code_dir: Path, stage: str, out: Path) -> list[RefRow]`
  - For each referee file applicable at `stage`, start the app from `code_dir` with a free port and a fresh temp DB, poll `/health` for up to 30 s, run that file with `--junitxml`, and kill the process tree.
  - Applicable means: spec ≤ stage, excluding tests `superseded_by` a spec ≤ stage.
  - App not healthy: every test in the file is recorded with outcome `app-start-failure`.
  - Stages: `SPEC-001`, `SPEC-002`, `SPEC-004` (SPEC-003 adds no behaviour; its stage equals SPEC-002's referee set run against the SPEC-003 code and is reported as a regression check).
  - Verifies `referee/SHA256SUMS` before running and refuses on mismatch.
- `analyze.extract(repo: Path) -> None` writes:
  - `data/sessions.csv` (`arm,run,spec,role,cycle,ok,infra_retry,cost_usd,duration_s,num_turns,session_id`);
  - `data/verify.csv` (`arm,run,spec,cycle,mode,verdict,agent_verdict,failed_acs,deliverable_hash`), where `failed_acs` is parsed from the Appendix E per-criterion table rows marked Fail;
  - `data/referee.csv` (`arm,run,stage,test_id,spec,ac,outcome`);
  - `data/size.csv` (`arm,run,spec,app_loc,test_loc,test_count`; non-blank, non-comment lines);
  - `data/mutation.csv` (`arm,run,total,killed,timeouts,catch_rate`): `cl-sdd mutate SPEC-004` on each arm's final code in an analysis copy with cl-sdd installed and `[mutate].test_command = "python -m pytest tests -x -q"`, the same for both arms;
  - `data/adjudication.csv` stub, one row per non-pass referee result with `defect_id,classification,severity,notes` empty for the owner;
  - `data/evidence/<arm>-<run>-<stage>-<test>.md`: the failure output, the test source and the AC text, for C4.
- `python -m harness analyze` runs the referee stages for every run, then `extract`.

- [ ] **Step 1: Failing tests:**
  - `test_app_start_failure_recorded` (Review Focus 2).
  - `test_process_tree_killed_and_port_free` (Review Focus 4).
  - `test_superseded_excluded_at_spec004`.
  - `test_hash_mismatch_refuses`.
  - `test_failed_acs_parsed` (fixture report).
  - `test_csv_headers_exact`.
  - `test_mutation_same_command_both_arms`.
- [ ] **Step 2:** Implement and run the tests; expect PASS. Commit `feat(harness): referee runner and metric extraction`.

### Task 6: Isolation smoke and dry run on a toy spec (real agent; results discarded)

**Files:**
- Create: `docs/dryrun/SPEC-000/` (a toy spec, `GET /ping` only), `docs/dryrun/record.md`

- [ ] **Step 1:** Run a real `claude_run.run("Reply with the word READY.", ...)` with `--output-format stream-json --verbose` once. Assert that the `system/init` event lists no plugins, no MCP servers and no user skills. Record the event in `record.md` (token redacted). If any user instruction or plugin appears, stop and fix the isolation; never proceed with contamination.
- [ ] **Step 2:** Run both arms, N = 1, on SPEC-000 only, with `--runs-root C:\clsdd-runs\dryrun` and a one-test toy referee. This confirms end to end that the workspace, sessions, trace, black-box verify, snapshot, referee runner and resume all work.
- [ ] **Step 3:** Write `record.md`: commands, costs, anything fixed. State in it that dry-run results are excluded from the report. Commit `docs: isolation smoke and dry run record`.

### Task 7: Referee tests (separate session; ends at C2)

**Files:**
- Create: `referee/conftest.py`, `referee/test_spec00{1,2,4}_*.py`, `referee/SHA256SUMS`, `docs/referee-authoring.md`

**Interfaces:**
- The referee tests read the base URL from env `REFEREE_BASE_URL` and use `httpx`.
- Each test carries `@pytest.mark.spec("SPEC-00X")` and `@pytest.mark.ac("AC#")`. Tests whose behaviour SPEC-004 changes carry `@pytest.mark.superseded_by("SPEC-004")`.
- Each file runs against a fresh app and DB. Tests create their own data and never assume empty lists.

- [ ] **Step 1:** Create a workspace `C:\clsdd-runs\referee-author` holding only `specs/`, `contracts/` and `seed/`. Run one `claude_run.run` session with `harness/prompts/referee.md` ("write black-box HTTP tests for every AC of SPEC-001, 002, 004 per the contract; no implementation exists; mark each test as above"). Use model `claude-opus-5-5`: the referee is not an arm, and fidelity matters more than matching the arms' model. Record the session in `docs/referee-authoring.md`.
- [ ] **Step 2:** Copy the tests into `referee/` and check `python -m pytest referee --collect-only -q`. Every AC of 001, 002 and 004 must have at least one test (scripted check), and all tests must be marked.
- [ ] **Step 3: STOP at C2.** The owner reviews and edits. Then write `referee/SHA256SUMS`, commit `test: frozen referee tests` and push. **This commit must precede every real arm run** (Task 8 checks it).

### Task 8: Real runs (long-running; ends at C3)

- [ ] **Step 1: Preconditions** (a script check that fails loudly):
  - the referee freeze commit is an ancestor of HEAD, and `referee/SHA256SUMS` matches;
  - `specs/SHA256SUMS` matches;
  - the CD-SDD working tree is clean and its commit is recorded;
  - `CLSDD_CLAUDE_TOKEN` is set;
  - `C:\clsdd-runs` contains no real-run folders.
- [ ] **Step 2:** `python -m harness run-all --n 3`, in the background, monitored. Resume after usage-limit pauses by rerunning the same command. If limits make N = 3 infeasible, finish N = 2 for both arms and record why in `runs/README.md`.
- [ ] **Step 3:** Commit `runs/` (code snapshots, session JSON, cycle folders) and push.
- [ ] **Step 4: STOP at C3.**
  - The owner performs Gate 4 on each CL-SDD-arm delivery of SPEC-001, 002 and 004, using `runs/clsdd/<n>/<ID>/cycles/<last>/verification/acceptance-script.md` against the app started from that snapshot (`python -m harness serve --arm clsdd --run N --spec ID` prints the URL).
  - Decisions go in `data/acceptance.csv` (`run,spec,decision,minutes,findings`) and all human time in `data/human-time.csv` (`date,task,spec,run,minutes`).
  - Gate 4 is recorded after the runs and does not change any delivered code. Escaped defects are measured on the code as delivered; Gate 4 findings are reported as a separate measure.

### Task 9: Analysis (ends at C4)

- [ ] **Step 1:** `python -m harness analyze` writes `data/*.csv` and `data/evidence/`. Commit `data: extracted metrics and referee evidence`.
- [ ] **Step 2: STOP at C4.** The owner fills in `data/adjudication.csv` under `docs/adjudication-rules.md`, using `data/evidence/`. The orchestrator may pre-group failures that share a cause as a *suggestion* in `notes`. Classifications are the owner's alone.

### Task 10: Report and artifact page (ends at C5)

**Files:**
- Create: `harness/report.py`, `tests/test_report.py`, `REPORT.md`, `docs/rerun.md`

**Interfaces:**
- `report.render(repo: Path) -> str`: fills every figure in `REPORT.md` from `data/*.csv`, with a link to its source file after each table. Per spec and per arm it gives the mean, min and max across runs.
- Measures:
  - escaped defects by severity (adjudicated real defects only);
  - defects caught by the verifier before delivery (sum of `failed_acs` on non-final cycles);
  - first-pass Gate 3 yield;
  - mutation catch rate;
  - agent wall-clock time;
  - tokens and USD (labelled as the API-equivalent `total_cost_usd`, run on a subscription);
  - human gate time;
  - lines of code and tests;
  - Gate 4 findings.
- Narrative sections (written after reading the data): question, method, results, adjudication table, cost and time, what a pilot looks like, limitations (same vendor; small N; the orchestrator designed the specs and harness; Solo-Lite only; Gate 4 after the runs; Opus wrote the referee tests; dry run excluded), and how to re-run.

- [ ] **Step 1: Failing tests:**
  - `test_every_number_has_source`: every digit sequence in rendered tables sits in a table followed by a `data/` link.
  - `test_missing_adjudication_refuses`: a blank classification makes `render` exit non-zero.
  - `test_loss_reported`: on fixture data where the baseline wins on cost, the text says so.
- [ ] **Step 2:** Implement, render `REPORT.md`, write the narrative and `docs/rerun.md`, and commit `docs: evidence report`. Push.
- [ ] **Step 3:** Publish a private Claude artifact page with the report, linking to the raw files in the repo (call the artifacts `guide` first).
- [ ] **Step 4: STOP at C5.** The owner reviews. Sharing, or making the repo public, is the owner's call.
