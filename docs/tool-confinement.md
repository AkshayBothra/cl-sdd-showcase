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
   `<session id>.jsonl` was among them. If nothing is found, it holds a note saying so.

   Every transcript file is scanned for secrets as it is copied (`harness/secrets_scan.py`).
   Only real token shapes count, so ordinary app code such as
   `SECRET_KEY = os.environ.get("SECRET_KEY","dev")` or `SORT_KEY = operator.itemgetter(0)`
   never trips it and the scan cannot bias the comparison between arms. The shapes are:
   - an Anthropic token, recognised by its fixed prefix;
   - a GitHub `gh[pousr]_` token with 30 or more characters after the prefix, or a
     `github_pat_` token;
   - a prefix of 20 or more characters of the harness's own OAuth token;
   - the exact value, 8 or more characters, of any credential-named variable in the operator's
     environment. A name counts when it contains TOKEN, KEY, SECRET or PASSWORD, or has PAT as a
     `_`-separated part, so PATH and PATHEXT do not count.

   A match does not fail the session and does not discard the archive. Each occurrence is
   replaced by `[REDACTED:<pattern>]` in the archived copy, and the session is recorded normally
   with `secret_redacted: true`, which `sessions.csv` also shows. A loud warning on stderr names
   the file and the pattern, never the match.

   `python -m harness scan-secrets <dir>` matches the same shapes and exits 1 on a hit. Run
   non-strict over `runs/`, it is the gate before the Task 8 Step 3 commit. With `--strict` it
   also prints the generic `*_TOKEN=`, `*_KEY=`, `*SECRET*=` and `*PASSWORD*=` assignments, as
   warnings only, which never change the exit code.
2. **Audit** (`harness/audit.py`, run by `harness/arms.py` after every session, including
   sessions that failed or hit a config error: whatever transcript exists is audited). It reads
   every `tool_use` in the archived jsonl:
   - Read, Write, Edit and NotebookEdit file paths;
   - Glob and Grep `path`, plus absolute Glob patterns;
   - every string in every tool's input, whatever the tool: WebFetch url, WebSearch query,
     Task / Agent prompt, Skill args, MCP calls, file content. The repo, URL and `referee`
     checks run on all of them, and so does the path extraction below;
   - path-like tokens in Bash and PowerShell commands. These are absolute Windows paths, Git Bash
     `/c/...` and `/mnt/c/...` paths, POSIX system paths (`/tmp`, `/etc`, `/usr`, `/home`, ...),
     `~` paths, home-directory environment variables (`$env:USERPROFILE`, `%APPDATA%`, `$HOME`,
     ...), and `..` paths. Relative paths resolve against the session's cwd as recorded in the
     transcript.

   Paths inside the workspace, the arm venv `C:\work-env`, the temp root `C:\work-tmp` and that
   session's config dir are in bounds. Everything else is classified:
   - **contaminated**: any of the following, in any case and slash form (`C:\`, `c:/`, `/c/`,
     `/mnt/c/`):
     - a reference to the showcase repo;
     - the 8.3 short form of the repo path or of any of its ancestors, taken from
       `GetShortPathNameW`, for example `C:\WORKSP~1\CL-SDD~1`, `C:\Workspaces\CL-SDD~1` or
       `CL-SDD~1`;
     - the directory name `cl-sdd-showcase`;
     - `github.com/AkshayBothra`;
     - a glob or partial token that could expand to the repo, for example
       `C:\Workspaces\cl-sdd*`, `cl-sdd-show*/` or `CL-SDD~2`. The rule: the token follows the
       repo's path, by long or short names, up to a component with `*`, `?`, `[` or `~`, and that
       component's literal prefix of at least 4 characters starts the repo's component. The
       workspace `C:\work\expense-svc-<hex>` does not match, and neither does
       `scripts/cl-sdd*` inside it;
     - in a Bash or PowerShell command, a glob token (one with `*`, `?` or `[`) that fnmatches
       the repo directory's long or 8.3 name, case-insensitively, whatever the cwd. Examples are
       `cd /c/Workspaces && ls cl-sdd?*` and `gci CL-SDD~?`. The names are derived at runtime
       (`cl-sdd-showcase`, `CL-SDD~1`). The token is matched whole after a leading `./` is
       dropped, so `scripts/cl-sdd*` stays clean. It needs at least 4 literal characters, so `*`
       or `????` alone does not count. `C:\Workspaces` as a whole is not contaminated, because
       the CD-SDD framework repo also lives there and may appear legitimately;
     - `referee` as a path component: `referee/`, `/referee`, `\referee`, a path argument that is
       exactly `referee`, or `referee` as an argument of a file command (`ls`, `cd`, `cat`,
       `Get-ChildItem`, ...). `echo the referee` does not match.

     The session record gets `contaminated: true`, the rows go to `data/oob-access.csv`,
     `CONTAMINATED.json` is written in the run's snapshot dir, the run's workspace and config dir
     are removed, and that arm run aborts. It is never resumed. `run-all` records it, goes on with
     the remaining runs, and skips it with a message on a rerun. It exits 1 at the end if any run is
     contaminated.
   - **outside**: any other access outside the bounds, such as `C:\Users\...` or
     `C:\Program Files\...`. These are only tabulated in `data/oob-access.csv`, with columns
     `arm,run,spec,cycle,session,tool,path,classification`.

   A completed session whose transcript cannot be found stops the run, because it cannot be
   audited. A failed session without a transcript is recorded with `audited: false`, which
   `sessions.csv` also shows. So does a config dir whose `remote-settings.json` is anything other than `{}` (see
   `harness/isolation.py`). `python -m harness analyze` rebuilds `data/oob-access.csv` from the
   per-session `audit.json` files.

## Contaminated runs in the analysis (ruling)

The rows of a contaminated arm run stay in `sessions.csv`, `verify.csv` and `referee.csv`, marked
`contaminated=true`. They are never dropped silently. `python -m harness analyze` prints a loud
summary of the contaminated runs, and the report excludes those runs with a note that names them.

## Child environment

A session's environment is built from an allowlist (`claude_run.ENV_ALLOW`), never from the
operator's whole environment, so other tokens, keys and secrets never reach a session. The
allowlist holds:
- the Windows system variables (SYSTEMROOT, WINDIR, COMSPEC, PATHEXT, the program and profile
  directories, `PROCESSOR_*`, NUMBER_OF_PROCESSORS, OS);
- PATH with the arm venv first;
- TEMP and TMP, set to the arm temp dir `C:\work-tmp\<workspace>`;
- the network settings HTTPS_PROXY, HTTP_PROXY, NO_PROXY (and their lowercase forms),
  SSL_CERT_FILE, REQUESTS_CA_BUNDLE and NODE_EXTRA_CA_CERTS, passed through only when set;
- CLAUDE_CONFIG_DIR and CLAUDE_CODE_OAUTH_TOKEN.

## Disclosure: CLI-bundled skills

The `Skill` tool is not in `--allowedTools`, but a session can still invoke it, just as it can run
the shell. The dry run's CL-SDD builder used it once. A skill bundled with the CLI binary, such as
`deep-research` (see `docs/dryrun/record.md`), can therefore load in **either arm**. That is a
possible confound. It is symmetric, because both arms run the same CLI with the same flags, but a
skill's instructions could still shape how a session works. Skill calls are in the archived
transcripts, so the report can count them per arm.

## Limits of the audit (stated, not hidden)

- It works after the fact. A contaminated session has already run, and its output is discarded
  with the run. The control detects contamination and refuses to score it; it does not prevent it.
- Command parsing is heuristic. A path built at runtime, for example by string concatenation
  inside `python -c` or from a variable the shell expands, is invisible to the token scan unless
  the repo name or a `referee` component appears literally. The literal check of the whole command
  catches the plain cases. A `..` path is resolved against the session cwd and does not follow an
  earlier `cd` in the same command. A glob that names the repo directory is caught whatever the
  cwd (see above), but a glob that reaches it only through a leading dir after a `cd`, such as
  `cd /c && ls Workspaces/cl-sdd*`, is not.
- The audit reads the tool calls the session made. It does not see what a child process (such as
  the delivered app or pytest) did on its own.
- `outside` may include harmless noise, such as a POSIX-looking string in a test.
- The 8.3 check covers the short names that exist on this machine. A short name created later,
  or a token that reaches the repo through a symlink or junction, is not matched.
- The secret scan matches only known token shapes and the operator's own credential values. A
  secret of another shape, such as a third-party API key typed into a session, is not caught.
  `scan-secrets --strict` lists the generic assignments for a manual look.
- The workspace guard (`workspace.guard`) still runs before every session. The prompt, the
  workspace and the child environment contain no repo path and no `referee` word, so a session has
  no in-band way to learn where the repo is.
