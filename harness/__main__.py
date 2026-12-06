"""python -m harness run --arm baseline|clsdd --run N | run-all --n N  (resumable: rerun to resume)
| analyze [--runs runs] [--out data] [--skip-referee]  (referee stages, then data/*.csv)."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import analyze, arms
from .workspace import DEFAULT_RUNS_ROOT, LeakError


def _preflight(clsdd_repo: Path) -> None:
    """Refuse a real run before any agent session if the token is missing or CL-SDD is dirty."""
    if not os.environ.get("CLSDD_CLAUDE_TOKEN"):
        sys.exit("CLSDD_CLAUDE_TOKEN is not set: run `claude setup-token` and export the token "
                 "as CLSDD_CLAUDE_TOKEN before a real run")
    r = subprocess.run(["git", "-C", str(clsdd_repo), "status", "--porcelain"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"CL-SDD repo {clsdd_repo} is not a git repository: {r.stderr.strip()}")
    if r.stdout.strip():
        sys.exit(f"CL-SDD repo {clsdd_repo} is dirty; commit or stash first:\n{r.stdout}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m harness")
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--runs-root", default=str(DEFAULT_RUNS_ROOT),
                        help="where arm workspaces are created (default %(default)s)")
    common.add_argument("--clsdd-repo", default=str(arms.DEFAULT_CLSDD_REPO),
                        help="CL-SDD source repo (default %(default)s)")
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
    args = p.parse_args(argv)
    if args.cmd == "analyze":
        return _analyze(args)

    settings = arms.Settings(clsdd_repo=Path(args.clsdd_repo))
    runs_root = Path(args.runs_root)
    _preflight(settings.clsdd_repo)
    try:
        if args.cmd == "run":
            fn = arms.run_baseline if args.arm == "baseline" else arms.run_clsdd
            fn(args.run, runs_root, arms.REPO, settings)
        else:
            if args.n < 1:
                p.error("--n must be >= 1")
            for i in range(1, args.n + 1):
                arms.run_baseline(i, runs_root, arms.REPO, settings)
                arms.run_clsdd(i, runs_root, arms.REPO, settings)
    except LeakError as e:
        sys.exit(f"LEAK: {e}\nrun aborted before the agent call; not retried")
    except arms.HarnessError as e:
        sys.exit(f"harness error: {e}")
    return 0


def _analyze(args) -> int:
    runs, out = Path(args.runs), Path(args.out)
    try:
        if not args.skip_referee:
            analyze.run_referee_all(arms.REPO, runs=runs, out=out)
        analyze.extract(arms.REPO, runs=runs, out=out, clsdd_repo=Path(args.clsdd_repo))
    except analyze.RefereeError as e:
        sys.exit(f"referee refused: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
