# Green-subset mutation (exploratory)

`data/mutation.csv` is the pre-registered mutation result. `cl-sdd mutate` refuses to score a run
whose test command is red on the unmutated code, so the three CL-SDD runs have no score there.
That result is unchanged.

`python -m harness mutation-green [--runs] [--out] [--clsdd-repo] [--only ARM-RUN ...]` adds a
second, **exploratory, not pre-registered** measure, written to `data/mutation-green.csv`
(`arm,run,total,killed,timeouts,catch_rate,excluded_tests,excluded_files,notes`). It must be
reported as exploratory and never replace the primary figure.

One rule, the same for every run and both arms:

1. In the same sandbox as the primary path, run `python -m pytest tests -q -p no:cacheprovider -rfE`
   (the pre-registered command without `-x`) on the unmutated code.
2. `FAILED <nodeid>` and `ERROR <nodeid>` (fixture or setup error) add `--deselect <nodeid>`;
   `ERROR <path>` (collection error) adds `--ignore <path>`.
3. Rerun until green, at most 3 reruns after the first run (so at most 4 pytest runs per test run; `MAX_REPEATS`). Still red, or nothing left to
   collect: a note and no score.
4. Score with `cl-sdd mutate SPEC-004` using `[mutate].test_command = python -m pytest tests -x -q`
   plus the exclusions.

`excluded_tests` and `excluded_files` count the exclusions; an already-green run has 0 and 0.
Per-run logs in `data/mutation-green/<arm>-<run>.txt` list every pass, every exclusion and its
reason line. A score from the green subset measures only the tests that remain, so its catch rate
is not comparable with a run scored on its full suite without stating the exclusions.

`--only` runs just the named runs. Others reuse their `mutation.csv` row when the pre-registered
command was green (a score and no note), with 0 exclusions and the note
`pre-registered command green; primary result reused`; any other gets empty values and `not run`.

Quoting and execution: `cl-sdd verify` runs `test_command` with `shell=True` (cmd.exe on Windows,
which ignores single quotes). The exclusion arguments are therefore quoted with
`subprocess.list2cmdline` (plus double quotes around ids holding `[`, `]` and similar) on Windows
and `shlex.quote` on POSIX, and the probe runs the same command string with `shell=True` and the
same environment. Only the flags differ: `-q -p no:cacheprovider -rfE` in the probe, `-x -q` in the
scored command.

Counts: `excluded_tests` is the number of `--deselect` arguments, **not** the number of tests
removed: pytest matches `--deselect` by prefix, so `tests/a.py::test_x` also removes `test_x2` and
`t[1]` removes `t[10]`. Once the command is green the harness runs
`--collect-only -q -p no:cacheprovider` with no exclusions and with the final ones, and records
the node-id counts as `collected_full` and `collected_scored`. The true number removed is
`collected_full - collected_scored`. If a collect run fails (for example a collection error in the
full suite) its column is empty and the note says so; nothing is estimated. Reused rows leave both
columns empty. On Windows cmd.exe would expand a `%` in a node id, so such an id is replaced by its parametrize
base (the id with the trailing `[...]` stripped); the per-run log records the original id and the
reason. Prefix matching then removes every parametrization of that test, which
`collected_full - collected_scored` measures. If the base still contains `%`, the run is refused:
a note and no score.

Long exclusion lists: cmd.exe fails above 8191 characters. If the probe, collect-only or written
command would exceed 7000 characters inline, the exclusion arguments are written one per line,
unquoted, to `mutation-green-args.txt` at the sandbox repo root (`cl-sdd mutate` copies the repo
root), and every command becomes `python -m pytest tests @mutation-green-args.txt <flags>`. The
exclusion set and the `%` rule are identical in both forms; below the threshold the commands are
unchanged. The per-run log states which form was used. A red result with "command line is too
long" is noted explicitly.
