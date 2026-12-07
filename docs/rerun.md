# How to re-run the experiment

This re-runs the whole comparison: both arms, N runs each, then the referee, the owner's
adjudication and the report. Every command below is `python -m harness <subcommand>`; run
`python -m harness <subcommand> --help` for the full option list. Commands are shown for
PowerShell on Windows, which is where the harness has been run.

## 1. Preconditions

- Windows, Python 3.11+ on `PATH`, `git`, and the Claude Code CLI (`claude`) installed.
- The CL-SDD source repo checked out at `C:\Workspaces\CD-SDD` (or pass `--clsdd-repo`), with a
  clean working tree. Its HEAD commit is recorded in every run.
- This repo with a clean, committed working tree. A real run refuses a dirty harness.
- No machine-wide Claude Code `managed-settings.json`. The run refuses if one exists, because its
  hooks and settings would reach every agent session.
- The specs are frozen (`specs/SHA256SUMS`) and approved at Gate 1 (`docs/gates/gate-1.md`).
- The referee suite is frozen. The commit that added `referee/SHA256SUMS` must come before
  the first arm run, and the arms must never see `referee/`.
- `C:\work` (arm workspaces), `C:\work-tmp` (scratch) and `C:\work-env` (the arm venv, built
  from `skeleton/requirements.txt` on first use) are outside the repo on purpose. That way no
  path an agent can see points back at the repo.
- To start from scratch, there must be no earlier real runs in `runs/`, in
  `.harness/runs-map.json` or as `expense-svc-*` workspaces. `preconditions` checks for this.

## 2. The token: inject it, never print it

The arms run on a Claude subscription through a long-lived OAuth token.

1. Run `claude setup-token` in your own terminal and copy the token it shows.
2. Store it as a user environment variable without echoing it. In PowerShell, run the following
   with the token on the clipboard:

   ```powershell
   [Environment]::SetEnvironmentVariable('CLSDD_CLAUDE_TOKEN', (Get-Clipboard), 'User')
   Set-Clipboard -Value ' '
   ```

   Then open a new terminal. To check it is set, print only whether it is present, never its
   value: `[bool]$env:CLSDD_CLAUDE_TOKEN`.
3. The harness reads `CLSDD_CLAUDE_TOKEN` and passes it to each session as
   `CLAUDE_CODE_OAUTH_TOKEN`. It strips `CLSDD_CLAUDE_TOKEN`, `ANTHROPIC_API_KEY` and other
   `CLAUDE*` variables from the child environment, and redacts token shapes from its logs.
   Do not paste the token into a file, a command line or a chat.
4. Before any commit, run `python -m harness scan-secrets runs` (exit 1 on a hit) and
   `git grep -nE "sk-ant-[a-z]+[0-9]+-"` (it should find nothing; the pattern does not match
   itself).

## 3. Check the preconditions

```powershell
python -m harness preconditions
```

This checks the referee freeze, the spec hashes, that the CL-SDD tree is clean, that the token
is present, that there are no earlier real runs, that the harness is committed and that there is
no managed-settings file. It also freezes the arm venv (`runs/env-freeze.txt`) and runs a fresh
isolation smoke session. The results go to `runs/preconditions.json`. Any failure gives exit 1:
fix it before going on. `--no-smoke` skips the smoke session, but that is recorded as a failed
check.

## 4. Run both arms

```powershell
python -m harness run-all --n 3
```

This runs baseline run 1, CL-SDD run 1, baseline run 2 and so on, through SPEC-001..004 in
order. Each spec builds on that arm's own previous output.

- It can be resumed: after a usage-limit pause or an interruption, rerun the same command. Steps
  already done are skipped.
- A single run can be run or resumed with
  `python -m harness run --arm baseline|clsdd --run N`.
- A session that hits the 1800 s timeout is recorded with no cost. The report shows it as n/a
  with a count, not as 0.
- If an out-of-bounds access contaminates an arm run, that run is marked and skipped. The rest
  carry on and the command exits 1 at the end. The report excludes contaminated rows with a
  note.
- If usage limits make N = 3 infeasible, finish N = 2 for both arms and record why in
  `runs/README.md`.

Commit `runs/` afterwards (code snapshots, session JSON, cycle folders) after the secret scan.

## 5. Owner acceptance (Gate 4)

```powershell
python -m harness gate4
python -m harness serve --arm clsdd --run 1 --spec SPEC-001
```

`gate4` prints the checklist of the 9 CL-SDD deliveries (runs 1..3, SPEC-001, 002 and 004;
SPEC-003 is excluded by the plan). For each one it shows the serve command, the
acceptance script and the verifier's verdict, and it creates the headers of
`data/acceptance.csv` and `data/human-time.csv`. `serve` starts that snapshot's app on a free
port and prints the URL. Ctrl+C stops it. Record each decision in `data/acceptance.csv`
(`run,spec,decision,minutes,findings`) and all human time in `data/human-time.csv`
(`date,task,spec,run,minutes`).

`task` must come from a fixed vocabulary. It is matched case-insensitively, with spaces and
hyphens ignored, so `Gate 4`, `gate-4` and `gate4` are the same task. `gate4` also prints this
list.

| task | Counts as | Needs |
| :--- | :--- | :--- |
| `gate1` | Gate 1 spec approval, shared by both arms | spec |
| `gate4` | Gate 4 acceptance of one CL-SDD delivery: the cost of adopting CL-SDD | spec and run |
| `adjudication` | classifying referee failures: the cost of proving the claim | |
| `referee-review` | reviewing the referee tests: the cost of proving the claim | |
| `report-review` | reviewing the report: the cost of proving the claim | |
| `other` | anything else; listed, not counted as gate time | |

`minutes` must be a number. `report` refuses (exit 1, naming the row) in any of these cases:
- a task is outside this vocabulary;
- a `gate1` or `gate4` row has a blank spec;
- a `gate4` row has no run;
- the minutes are not a number.

The baseline protocol has no human acceptance step, so its gate time is reported as 0 by
design. The report says so wherever that makes the baseline cheaper.

## 6. Analyze

```powershell
python -m harness analyze
```

This runs the frozen referee (after checking `referee/SHA256SUMS`) and the restart-persistence
check at every completed stage of every run. It then writes `data/sessions.csv`, `verify.csv`,
`referee.csv`, `size.csv`, `mutation.csv`, `oob-access.csv`, `adjudication.csv` (one row per
non-passing referee test, owner columns blank) and `data/evidence/`. It takes a long time.
`--skip-referee` reuses the results already in `data/referee-raw/`.
If `data/adjudication.csv` already has owner entries, it is not overwritten: the new rows go to
`data/adjudication.new.csv` to merge by hand.

## 7. Adjudicate

The owner fills `defect_id`, `classification`, `severity` and `notes` in `data/adjudication.csv`
under `docs/adjudication-rules.md`, using `data/evidence/`. Classification is one of `real`,
`referee-error`, `ambiguity` or `superseded`.

- A `real` row needs a severity (S1, S2 or S3) and a defect id. Several tests with one cause
  share one id. A defect id counts once, at its highest severity.
- A `superseded` row needs the clause of the later spec in `notes`, as a `SPEC-00N` reference.
- A test error or ambiguity applies to that test at that stage for every build and run. So the
  same test and stage cannot be `real` in one row and `referee-error` or `ambiguity` in another.
- Each row must match a non-passing row of `data/referee.csv`, and there must be no duplicate
  rows.

Only `real` counts as an escaped defect.

## 8. Render the report

```powershell
python -m harness report --out REPORT.md
```

This computes every figure from `data/*.csv` and links each table to the files it is computed
from. It refuses (exit 1) if `data/adjudication.csv` or `data/human-time.csv` breaks the rules
above, or if a non-passing referee test has no adjudication row. Without `--out` it prints to
stdout.

Narrative sections can be kept in `docs/report-narrative.md`. If that file exists, the report
includes it after the figures. It is refused if any of its tables is not followed by a
`data/...csv` link, or if its prose states a number. Figures belong in computed tables.
Identifiers like SPEC-001 or S1 and inline code are fine.

Token counts (`input_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`,
`output_tokens`) come from each session's `logs/session-NNN-raw.json` `usage` field. They are
blank where it is absent, for example when a session timed out. A `data/sessions.csv` written
before these columns existed reports tokens as n/a until `analyze` is re-run.
