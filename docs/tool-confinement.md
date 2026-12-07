# Tool confinement: what `--allowedTools` did not do, and the compensating control

The report cites this note.

## Finding

Every arm session (and the verifier inside `cl-sdd verify`) runs `claude -p` with
`--allowedTools Read,Write,Edit,Glob,Grep,Bash(python:*),Bash(pytest:*),Bash(curl:*)` and
`--permission-mode acceptEdits`. **The allowlist did not confine Bash or PowerShell.** The referee
author session (Task 7, session 2, `docs/referee-authoring.md`) ran this exact isolation and still
ran arbitrary shell commands: `find`, `mkdir`, `cat >`, `rm -rf`, `xargs wc`, and PowerShell. It
also wrote helper scripts and a reference app to `C:\work-ref\scratch_df40`, which is outside its
working directory, and ran its tests against them. The copies are in
`docs/referee-authoring/scratch/`. So the tool allowlist cannot be relied on to keep a session
inside its workspace: the shell can read or write any path the Windows user can.

## Compensating control: the out-of-bounds audit

What a session actually did is reconstructed from its own transcript and checked after the
session.

1. **Transcript archive** (`harness/claude_run.py: archive_transcripts`). Claude Code writes every
   session's full transcript, including each tool call and its input, to
   `<CLAUDE_CONFIG_DIR>\projects\<cwd slug>\<session id>.jsonl`. The harness gives each workspace
   its own config dir, `C:\work-cfg\<workspace>`, and recreates it before every session. So the
   transcript is copied out as soon as the session ends, before anything recreates or deletes that
   dir. It goes to `runs/<arm>/<n>/<spec>/cycles/<k>/transcripts/`:
   - builder, fix and baseline sessions go to `session-NNN/`, the same number as
     `logs/session-NNN-*`. Baseline sessions go under cycle 1;
   - the verifier goes to `verify-<a>/`, the same number as `cycles/<k>/verify-<a>.txt`.
     `cl-sdd verify` (CD-SDD `tools/cl_sdd/verify.py` and `adapters.run_agent`) starts the
     verifier with the environment the harness gave `cl-sdd`, so its `CLAUDE_CONFIG_DIR` is the same
     `C:\work-cfg\<workspace>`. Its cwd is the blind workspace
     `C:\work-tmp\<workspace>\cl-sdd-verify-<random>\workspace`, created by `tempfile` under the
     harness's `TEMP`. Its transcript is therefore
     `C:\work-cfg\<workspace>\projects\C--work-tmp-<workspace>-cl-sdd-verify-<random>-workspace\<session id>.jsonl`,
     and the session id is in the verification `manifest.json`.

   Each archive holds `transcripts.json`: the source dir, the files copied, and whether
   `<session id>.jsonl` was among them. If nothing is found, it holds a note saying so. The token
   is redacted from the copies.
2. **Audit** (`harness/audit.py`, run by `harness/arms.py` after every session). It reads every
   `tool_use` in the archived jsonl:
   - Read, Write, Edit and NotebookEdit file paths;
   - Glob and Grep `path`, plus absolute Glob patterns;
   - any other tool's `path`-like input;
   - path-like tokens in Bash and PowerShell commands. These are absolute Windows paths, Git Bash
     `/c/...` and `/mnt/c/...` paths, POSIX system paths (`/tmp`, `/etc`, `/usr`, `/home`, ...),
     `~` paths, home-directory environment variables (`$env:USERPROFILE`, `%APPDATA%`, `$HOME`,
     ...), and `..` paths. Relative paths resolve against the session's cwd as recorded in the
     transcript.

   Paths inside the workspace, the arm venv `C:\work-env`, the temp root `C:\work-tmp` and that
   session's config dir are in bounds. Everything else is classified:
   - **contaminated**: any reference to the showcase repo in any spelling or case
     (`C:\Workspaces\cl-sdd-showcase`, `c:/workspaces/...`, `/c/Workspaces/...`, `/mnt/c/...`, the
     JSON-escaped form, or the directory name `cl-sdd-showcase`), or `referee` as a path
     component. Bash and PowerShell commands are also checked as a whole. The session record gets
     `contaminated: true`, the rows go to `data/oob-access.csv`, `CONTAMINATED.json` is written in
     the run's snapshot dir, and the arm run aborts. The run is never resumed.
   - **outside**: any other access outside the bounds, such as `C:\Users\...` or
     `C:\Program Files\...`. These are only tabulated in `data/oob-access.csv`, with columns
     `arm,run,spec,cycle,session,tool,path,classification`.

   A completed session whose transcript cannot be found stops the run, because it cannot be
   audited. So does a config dir whose `remote-settings.json` is anything other than `{}` (see
   `harness/isolation.py`). `python -m harness analyze` rebuilds `data/oob-access.csv` from the
   per-session `audit.json` files.

## Limits of the audit (stated, not hidden)

- It works after the fact. A contaminated session has already run, and its output is discarded
  with the run. The control detects contamination and refuses to score it; it does not prevent it.
- Command parsing is heuristic. A path built at runtime, for example by string concatenation
  inside `python -c` or from a variable the shell expands, is invisible to the token scan unless
  the repo name or a `referee` component appears literally. The literal check of the whole command
  catches the plain cases. A `..` path is resolved against the session cwd and does not follow an
  earlier `cd` in the same command.
- The audit reads the tool calls the session made. It does not see what a child process (such as
  the delivered app or pytest) did on its own.
- `outside` may include harmless noise, such as a POSIX-looking string in a test.
- The workspace guard (`workspace.guard`) still runs before every session. The prompt, the
  workspace and the child environment contain no repo path and no `referee` word, so a session has
  no in-band way to learn where the repo is.
