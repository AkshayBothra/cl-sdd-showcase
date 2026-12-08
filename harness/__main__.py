"""python -m harness run --arm baseline|clsdd --run N | run-all --n N  (resumable: rerun to resume)
| analyze [--runs runs] [--out data] [--skip-referee]  (referee stages, then data/*.csv)
| serve --arm A --run N --spec S | gate4  (owner acceptance)
| referee-sensitivity [--only ARM-RUN ...] [--max N] [--recheck-reproduction]  (negative control; data/referee-sensitivity*.csv)
| mutation-green [--only ARM-RUN ...]  (exploratory green-subset mutation; data/mutation-green.csv)
| tokens-check [--runs runs]  (raw vs transcript tokens; exit 1 on a mismatch)
| preconditions [--no-smoke]  (plan Task 8 Step 1: runs/preconditions.json; exit 1 on a failure)
| report [--out REPORT.md]  (figures from data/*.csv; exit 1 if the adjudication is incomplete)."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import analyze, arms, isolation
from .workspace import DEFAULT_RUNS_ROOT, LeakError


def _inside(p: Path, root: Path) -> bool:
    p, root = Path(os.path.normcase(str(p))), Path(os.path.normcase(str(root)))
    return p == root or root in p.parents


def dirty_exempt(records_dir: str | None, harness_dir: str | None, repo: Path = arms.REPO) -> bool:
    """A dirty harness tree is allowed only for a dry run: --records-dir AND --harness-dir both
    given and both resolving outside <repo>/runs and <repo>/.harness (where real runs record)."""
    if not records_dir or not harness_dir:
        return False
    repo = Path(repo).resolve()
    real = [repo / d for d in arms.HARNESS_OUTPUTS]
    return not any(_inside(Path(d).resolve(), r) for d in (records_dir, harness_dir) for r in real)


def _preflight(clsdd_repo: Path, real_run: bool = True) -> None:
    """Refuse a run before any agent session if the token is missing, CL-SDD is dirty or a machine
    managed-settings file exists; unless the run is dirty-exempt (dirty_exempt), also refuse a
    dirty harness repo (run outputs ignored)."""
    managed = isolation.managed_settings_problems()
    if managed:
        sys.exit("isolation: " + "; ".join(managed) + " (hooks or user config would reach every "
                 "session); remove it before any run")
    if not os.environ.get("CLSDD_CLAUDE_TOKEN"):
        sys.exit("CLSDD_CLAUDE_TOKEN is not set: run `claude setup-token` and export the token "
                 "as CLSDD_CLAUDE_TOKEN before a real run")
    r = subprocess.run(["git", "-C", str(clsdd_repo), "status", "--porcelain"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"CL-SDD repo {clsdd_repo} is not a git repository: {r.stderr.strip()}")
    if r.stdout.strip():
        sys.exit(f"CL-SDD repo {clsdd_repo} is dirty; commit or stash first:\n{r.stdout}")
    if real_run:
        commit, dirty = arms.harness_state(arms.REPO)
        if dirty or commit is None:
            sys.exit(f"harness repo {arms.REPO} is dirty (or not a git repo); a real run needs a "
                     "committed harness: commit first (only a dry run with --records-dir and "
                     "--harness-dir outside <repo>/runs and <repo>/.harness may run dirty)")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m harness")
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--runs-root", default=str(DEFAULT_RUNS_ROOT),
                        help="where arm workspaces are created (default %(default)s)")
    common.add_argument("--clsdd-repo", default=str(arms.DEFAULT_CLSDD_REPO),
                        help="CL-SDD source repo (default %(default)s)")
    common.add_argument("--specs", nargs="+", default=list(arms.SPECS), metavar="SPEC-###",
                        help="specs to run, in order (default %(default)s)")
    common.add_argument("--specs-dir", default=None,
                        help="spec source, a dir named `specs` (default <repo>/specs)")
    common.add_argument("--records-dir", default=None,
                        help="snapshots and session records (default <repo>/runs)")
    common.add_argument("--harness-dir", default=None,
                        help="dir holding runs-map.json (default <repo>/.harness)")
    common.add_argument("--gate-file", default=None,
                        help="Gate 1 approval table (default <repo>/docs/gates/gate-1.md)")
    r = sub.add_parser("run", parents=[common], help="run (or resume) one arm run")
    r.add_argument("--arm", choices=["baseline", "clsdd"], required=True)
    r.add_argument("--run", type=int, required=True)
    a = sub.add_parser("run-all", parents=[common], help="B1, C1, B2, C2, ... (resumable)")
    a.add_argument("--n", type=int, default=3)
    z = sub.add_parser("analyze", help="run the referee at every stage, then write data/*.csv")
    z.add_argument("--runs", default=str(arms.REPO / "runs"), help="snapshots (default %(default)s)")
    z.add_argument("--out", default=str(arms.REPO / "data"), help="output dir (default %(default)s)")
    z.add_argument("--skip-referee", action="store_true",
                   help="do not run the referee; referee.csv uses results already in <out>")
    z.add_argument("--clsdd-repo", default=str(arms.DEFAULT_CLSDD_REPO),
                   help="CL-SDD source repo for mutation (default %(default)s)")
    z.add_argument("--referee-dir", default=None,
                   help="referee suite with its SHA256SUMS (default <repo>/referee)")
    mg = sub.add_parser("mutation-green", help="EXPLORATORY green-subset mutation: exclude red tests "
                        "(same rule every run), score the rest; writes <out>/mutation-green.csv")
    mg.add_argument("--runs", default=str(arms.REPO / "runs"), help="snapshots (default %(default)s)")
    mg.add_argument("--out", default=str(arms.REPO / "data"),
                    help="data dir; reads mutation.csv, writes mutation-green.csv (default %(default)s)")
    mg.add_argument("--clsdd-repo", default=str(arms.DEFAULT_CLSDD_REPO),
                    help="CL-SDD source repo (default %(default)s)")
    mg.add_argument("--only", nargs="+", default=None, metavar="ARM-RUN",
                    help="run only these (e.g. clsdd-1 clsdd-2); others reuse a green primary row "
                         "or are marked `not run`")
    rs = sub.add_parser("referee-sensitivity", help="negative control (added after the results): "
                        "run the referee on the cl-sdd mutants of each final snapshot; writes "
                        "<out>/referee-sensitivity*.csv")
    rs.add_argument("--runs", default=str(arms.REPO / "runs"), help="snapshots (default %(default)s)")
    rs.add_argument("--out", default=str(arms.REPO / "data"), help="data dir (default %(default)s)")
    rs.add_argument("--clsdd-repo", default=str(arms.DEFAULT_CLSDD_REPO),
                    help="CL-SDD source repo (default %(default)s)")
    rs.add_argument("--only", nargs="+", default=None, metavar="ARM-RUN",
                    help="run only these; rows of the other runs in the CSVs are kept")
    rs.add_argument("--max", type=int, default=None, metavar="N",
                    help="evaluate only the first N mutants per run (smoke; skips the reproduction check)")
    rs.add_argument("--recheck-reproduction", action="store_true",
                    help="only regenerate the mutants and rewrite the reproduction notes of the "
                         "scored runs (no referee run, no mutation run; other columns kept)")
    tc = sub.add_parser("tokens-check", help="compare raw-log and transcript tokens for every "
                        "session that has both; exit 1 on any mismatch")
    tc.add_argument("--runs", default=str(arms.REPO / "runs"), help="snapshots (default %(default)s)")
    q = sub.add_parser("preconditions", help="plan Task 8 Step 1 checks + a fresh smoke run")
    q.add_argument("--clsdd-repo", default=str(arms.DEFAULT_CLSDD_REPO),
                   help="CL-SDD source repo (default %(default)s)")
    q.add_argument("--out", default=str(arms.REPO / "runs"),
                   help="where preconditions.json, env-freeze.txt and the smoke go (default %(default)s)")
    q.add_argument("--no-smoke", action="store_true",
                   help="skip the smoke session (recorded as a failed check)")
    sc = sub.add_parser("scan-secrets", help="scan a dir for secrets before a commit (exit 1 on a hit)")
    sc.add_argument("--strict", action="store_true",
                    help="also print the generic *_TOKEN= / *_KEY= / *SECRET*= / *PASSWORD*= "
                         "assignments, as warnings only")
    sc.add_argument("dir")
    sv = sub.add_parser("serve", help="run a delivered snapshot's app for owner acceptance (Ctrl+C stops; closing the "
                        "console is handled via SIGBREAK, but a hard kill of this process can leave the app "
                        "and its temp dir behind: no Job Object)")
    sv.add_argument("--arm", choices=["baseline", "clsdd"], required=True)
    sv.add_argument("--run", type=int, required=True)
    sv.add_argument("--spec", required=True, metavar="SPEC-###")
    sv.add_argument("--port", type=int, default=None, help="default: a free port")
    sv.add_argument("--runs", default=str(arms.REPO / "runs"), help="snapshots (default %(default)s)")
    g4 = sub.add_parser("gate4", help="print the 9-delivery Gate 4 checklist; create the csv headers")
    g4.add_argument("--runs", default=str(arms.REPO / "runs"), help="snapshots (default %(default)s)")
    g4.add_argument("--data", default=str(arms.REPO / "data"), help="csv dir (default %(default)s)")
    rp = sub.add_parser("report", help="render the report's figures from data/*.csv "
                        "(exit 1 if data/adjudication.csv is incomplete)")
    rp.add_argument("--repo", default=str(arms.REPO),
                    help="repo whose data/ is read (default %(default)s)")
    rp.add_argument("--out", default=None, help="write here (default: print to stdout)")
    args = p.parse_args(argv)
    if args.cmd == "report":
        from . import report
        return report.main(Path(args.repo), Path(args.out) if args.out else None)
    if args.cmd == "serve":
        from . import serve
        return serve.serve(Path(args.runs), args.arm, args.run, args.spec, port=args.port)
    if args.cmd == "gate4":
        from . import serve
        return serve.gate4(Path(args.runs), Path(args.data))
    if args.cmd == "scan-secrets":
        from . import secrets_scan
        return secrets_scan.main((["--strict"] if args.strict else []) + [args.dir])
    if args.cmd == "mutation-green":
        from . import mutation_green
        mutation_green.run(arms.REPO, runs=Path(args.runs), out=Path(args.out),
                           clsdd_repo=Path(args.clsdd_repo), only=args.only)
        return 0
    if args.cmd == "referee-sensitivity":
        from . import referee_sensitivity
        if args.recheck_reproduction:
            if args.max is not None:
                p.error("--recheck-reproduction does not take --max")
            referee_sensitivity.recheck_reproduction(arms.REPO, runs=Path(args.runs),
                                                     out=Path(args.out),
                                                     clsdd_repo=Path(args.clsdd_repo),
                                                     only=args.only)
            return 0
        referee_sensitivity.run(arms.REPO, runs=Path(args.runs), out=Path(args.out),
                                clsdd_repo=Path(args.clsdd_repo), only=args.only, max_n=args.max)
        return 0
    if args.cmd == "tokens-check":
        return analyze.tokens_check(Path(args.runs))
    if args.cmd == "analyze":
        return _analyze(args)
    if args.cmd == "preconditions":
        from . import preconditions
        return preconditions.main(arms.REPO, Path(args.clsdd_repo), Path(args.out),
                                  smoke=not args.no_smoke)

    opt = (lambda v: Path(v).resolve() if v else None)
    settings = arms.Settings(clsdd_repo=Path(args.clsdd_repo), specs=tuple(args.specs),
                             specs_dir=opt(args.specs_dir), snapshots_root=opt(args.records_dir),
                             harness_dir=opt(args.harness_dir), gate_file=opt(args.gate_file))
    runs_root = Path(args.runs_root)
    _preflight(settings.clsdd_repo,
               real_run=not dirty_exempt(args.records_dir, args.harness_dir, arms.REPO))
    try:
        if args.cmd == "run":
            fn = arms.run_baseline if args.arm == "baseline" else arms.run_clsdd
            fn(args.run, runs_root, arms.REPO, settings)
        else:
            if args.n < 1:
                p.error("--n must be >= 1")
            return _run_all(args.n, runs_root, settings)
    except LeakError as e:
        sys.exit(f"LEAK: {e}\nrun aborted before the agent call; not retried")
    except arms.HarnessError as e:
        sys.exit(f"harness error: {e}")
    return 0


def _run_all(n: int, runs_root: Path, settings: arms.Settings) -> int:
    """B1, C1, B2, C2, ...: a contaminated arm run is recorded and skipped, the others go on;
    exit 1 at the end if any run is (or already was) contaminated."""
    contaminated: list[str] = []
    for i in range(1, n + 1):
        for arm, fn in (("baseline", arms.run_baseline), ("clsdd", arms.run_clsdd)):
            marker = arms.contamination_marker(arm, i, arms.REPO, settings)
            if marker:
                print(f"skip {arm} run {i}: marked contaminated ({marker}); never resumed")
                contaminated.append(f"{arm} run {i} (earlier)")
                continue
            try:
                fn(i, runs_root, arms.REPO, settings)
            except arms.ContaminationError as e:
                print(f"CONTAMINATED: {e}\ncontinuing with the remaining runs", file=sys.stderr)
                contaminated.append(f"{arm} run {i}")
    if contaminated:
        print("run-all finished; CONTAMINATED runs (excluded from the report): "
              + ", ".join(contaminated), file=sys.stderr)
        return 1
    return 0


def _analyze(args) -> int:
    runs, out = Path(args.runs), Path(args.out)
    referee_dir = Path(args.referee_dir) if args.referee_dir else None
    try:
        if not args.skip_referee:
            analyze.run_referee_all(arms.REPO, runs=runs, out=out, referee_dir=referee_dir)
        analyze.extract(arms.REPO, runs=runs, out=out, clsdd_repo=Path(args.clsdd_repo),
                        referee_dir=referee_dir)
    except analyze.RefereeError as e:
        sys.exit(f"referee refused: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
