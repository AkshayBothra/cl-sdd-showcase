"""Referee sensitivity (negative control; see docs/referee-sensitivity.md). Added AFTER the results.

Every referee result is `pass`, so before the report says "no escaped defects" we measure whether
the referee can fail at all: the mutants `cl-sdd mutate SPEC-004` uses for a final snapshot are
applied one at a time and the frozen referee (plus the restart-persistence check, as the analysis
does) is run against each. A mutant is killed when any returned row is not `pass`.
Nothing here touches runs/, referee/ or specs/."""
from __future__ import annotations

import csv
import re
import secrets
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import analyze, arms, restart
from .env import ARM_VENV, ensure_venv
from .referee import TMP_ROOT, remove_tree, run_stage

STAGE = analyze.FINAL_SPEC
_TIMEOUT_RE = re.compile(r"^(\S+?):(\d+): timeout \(counted as killed\): (.*)$")

@dataclass(frozen=True)
class MutantRec:
    file: str   # repo-relative, '/' separated, as cl-sdd reports it (e.g. app/server.py)
    line: int
    col: int
    op: str
    description: str
    source: str  # the whole mutated file text

# generator(code_dir) -> mutants in cl-sdd order, already capped; stage runner(copy, stage, out)
# -> RefRows; restart checker(copy, stage, out) -> RefRow
Generator = Callable[[Path], "list[MutantRec]"]
StageRunner = Callable[[Path, str, Path], list]
RestartRunner = Callable[[Path, str, Path], object]


# ------------------------------------------------------------------ mutant generation

def clsdd_generator(*, repo: Path, clsdd_repo: Path, python: Path,
                    tmp_root: Path = TMP_ROOT) -> Generator:
    """The mutants `cl-sdd mutate SPEC-004` would use: the same sandbox as analyze.run_mutation,
    CL-SDD's own _select_files and generate_mutants, sort key (file, line, col, op), cap mutate_max."""
    def generate(code_dir: Path) -> list[MutantRec]:
        tools = str(Path(clsdd_repo) / "tools")
        if tools not in sys.path:
            sys.path.insert(0, tools)
        from cl_sdd import mutate as m  # noqa: PLC0415 (path set just above)
        from cl_sdd.config import load_config
        from cl_sdd.spec import load_spec
        base = Path(tmp_root) / f"refsens-gen-{secrets.token_hex(4)}"
        try:
            copy, _env = analyze._build_sandbox(code_dir, repo=repo, clsdd_repo=clsdd_repo,
                                                python=python, base=base)
            cfg = load_config(copy)
            files = m._select_files(cfg, load_spec(copy, STAGE), None)
            found = []
            for rel in files:
                try:
                    gen = m.generate_mutants((copy / rel).read_bytes().decode("utf-8"))
                except (UnicodeDecodeError, SyntaxError, ValueError):
                    continue
                found += [(rel, x) for x in gen]
            found.sort(key=lambda t: (t[0], t[1].lineno, t[1].col, t[1].op))
            return [MutantRec(rel.replace("\\", "/"), x.lineno, x.col, x.op, x.description,
                              x.source) for rel, x in found[:cfg.mutate_max]]
        finally:
            remove_tree(base)
    return generate


# ------------------------------------------------------------------ reproduction check

def timeout_lines(path: Path) -> list[tuple[str, int, str]]:
    """(file, line, description) of every `timeout (counted as killed)` line in a cl-sdd log."""
    if not Path(path).is_file():
        return []
    out = []
    for ln in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = _TIMEOUT_RE.match(ln.strip())
        if m:
            out.append((m.group(1).replace("\\", "/"), int(m.group(2)), m.group(3).strip()))
    return out


def reproduction_notes(mutants: list[MutantRec], logs: list[Path]) -> list[str]:
    """One note per timeout line (in any of `logs`) that is NOT in the generated list."""
    have = {(x.file, x.line, x.description.strip()) for x in mutants}
    notes = []
    for log in logs:
        for f, ln, d in timeout_lines(log):
            if (f, ln, d) not in have:
                notes.append(f"reproduction MISMATCH: {Path(log).name} timeout line {f}:{ln} "
                             f"`{d}` not in the generated mutants")
    return notes


# ------------------------------------------------------------------ one mutant

def evaluate_mutant(code_dir: Path, mut: MutantRec, idx: int, *, run_stage_fn: StageRunner,
                    restart_fn: RestartRunner | None, tmp_root: Path) -> dict:
    """Copy the snapshot code into a temp dir, apply the mutant, run the referee (+ restart check).
    The temp dir is removed on success and on exception. Returns killed / failing_tests /
    app_started (False when any row is an app-start-failure) / notes."""
    base = Path(tmp_root) / f"refsens-{secrets.token_hex(4)}"
    try:
        copy = base / "code"
        shutil.copytree(code_dir, copy, ignore=analyze._IGNORE)
        (copy / mut.file).write_bytes(mut.source.encode("utf-8"))
        out = base / "out" / str(idx)
        rows = list(run_stage_fn(copy, STAGE, out))
        if restart_fn is not None:
            rows.append(restart_fn(copy, STAGE, out))
        bad = [r for r in rows if r.outcome != "pass"]
        start_fail = any(r.outcome == "app-start-failure" for r in rows)
        return {"killed": bool(bad), "failing_tests": len(bad), "app_started": not start_fail,
                "notes": "app did not start" if start_fail else ""}
    finally:
        remove_tree(base)


# ------------------------------------------------------------------ one run, rows

def sensitivity_run(arm: str, run_: int, code_dir: Path, *, generator: Generator,
                    run_stage_fn: StageRunner, restart_fn: RestartRunner | None,
                    tmp_root: Path, repro_logs: list[Path], max_n: int | None = None,
                    log: Path | None = None) -> tuple[list[dict], dict]:
    """(per-mutant rows, summary row) for one final snapshot."""
    mutants = generator(code_dir)
    if max_n is not None:
        mutants = mutants[:max_n]
    notes = reproduction_notes(mutants, repro_logs) if max_n is None else []
    rows: list[dict] = []
    survivors: list[str] = []
    errors = starts = 0
    for i, mut in enumerate(mutants, 1):
        row = {"arm": arm, "run": run_, "index": i, "file": mut.file, "line": mut.line,
               "op": mut.op, "description": mut.description}
        try:
            res = evaluate_mutant(code_dir, mut, i, run_stage_fn=run_stage_fn,
                                  restart_fn=restart_fn, tmp_root=tmp_root)
        except Exception as e:  # infrastructure failure: neither killed nor survived
            errors += 1
            row.update(killed="", failing_tests="", notes=f"referee error: {type(e).__name__}: {e}")
        else:
            starts += not res["app_started"]
            row.update(killed=res["killed"], failing_tests=res["failing_tests"],
                       notes=res["notes"])
            if not res["killed"]:
                survivors.append(f"{mut.file}:{mut.line}: {mut.op}: {mut.description}")
        rows.append(row)
    evaluated = len(mutants) - errors
    killed = sum(1 for r in rows if r["killed"] is True)
    if errors:
        notes.append(f"{errors} mutant(s) errored in the referee (not counted in kill_rate)")
    summary = {"arm": arm, "run": run_, "mutants": len(mutants), "killed": killed,
               "kill_rate": round(killed / evaluated, 4) if evaluated else "",
               "app_start_failures": starts, "notes": "; ".join(notes)}
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        head = [f"{arm}-{run_}: {killed}/{len(mutants)} killed; {len(survivors)} survived"]
        log.write_text("\n".join(head + notes + survivors) + "\n", encoding="utf-8")
    return rows, summary


# ------------------------------------------------------------------ merge and write

def _read(path: Path) -> list[dict]:
    if not Path(path).is_file():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _merge(existing: list[dict], new: list[dict], selected: set[tuple[str, str]]) -> list[dict]:
    kept = [r for r in existing if (r["arm"], str(r["run"])) not in selected]
    def key(r):
        return (r["arm"], int(r["run"]), int(r.get("index") or 0))
    return sorted(kept + new, key=key)


def run(repo: Path = arms.REPO, runs: Path | None = None, out: Path | None = None, *,
        clsdd_repo: Path = arms.DEFAULT_CLSDD_REPO, only: list[str] | None = None,
        max_n: int | None = None, python: Path | None = None, tmp_root: Path = TMP_ROOT,
        generator: Generator | None = None, run_stage_fn: StageRunner | None = None,
        restart_fn: RestartRunner | None | bool = True) -> list[dict]:
    """Rows for the selected runs replace their old rows; rows of other runs are preserved."""
    repo = Path(repo)
    runs = Path(runs) if runs else repo / "runs"
    out = Path(out) if out else repo / "data"
    chosen = None if not only else {o.strip() for o in only}
    real = generator is None or run_stage_fn is None
    py = (Path(python) if python else ensure_venv(repo, ARM_VENV)) if real else Path(python or ".")
    if generator is None:
        generator = clsdd_generator(repo=repo, clsdd_repo=Path(clsdd_repo), python=py,
                                    tmp_root=tmp_root)
    if run_stage_fn is None:
        run_stage_fn = lambda copy, stage, o: run_stage(copy, stage, o, repo=repo, python=py,  # noqa: E731
                                                        tmp_root=tmp_root)
    if restart_fn is True:
        restart_fn = lambda copy, stage, o: restart.check(  # noqa: E731
            copy, stage, o, python=py, seed=repo / "skeleton" / "seed" / "org.json",
            tmp_root=tmp_root, stage_kind="spec")
    elif restart_fn is False:
        restart_fn = None
    new_rows: list[dict] = []
    new_sum: list[dict] = []
    selected: set[tuple[str, str]] = set()
    for arm, run_, rd in analyze._runs(runs):
        if chosen is not None and f"{arm}-{run_}" not in chosen:
            continue
        selected.add((arm, str(run_)))
        final = rd / STAGE
        if not analyze._has_snapshot(final):
            new_sum.append({"arm": arm, "run": run_, "notes":
                            f"no {STAGE} code snapshot (run incomplete): not run"})
            continue
        logs = [out / "mutation" / f"{arm}-{run_}.txt"]
        if arm == "clsdd":
            logs.append(out / "mutation-green" / f"clsdd-{run_}.txt")
        rows, summ = sensitivity_run(arm, run_, final / "code", generator=generator,
                                     run_stage_fn=run_stage_fn, restart_fn=restart_fn,
                                     tmp_root=tmp_root, repro_logs=logs, max_n=max_n,
                                     log=out / "referee-sensitivity" / f"{arm}-{run_}.txt")
        new_rows += rows
        new_sum += [summ]
        print(f"referee-sensitivity: {arm}-{run_}: {summ['killed']}/{summ['mutants']} killed")
    analyze._write_csv(out / "referee-sensitivity.csv", "referee-sensitivity.csv",
                       _merge(_read(out / "referee-sensitivity.csv"), new_rows, selected))
    analyze._write_csv(out / "referee-sensitivity-summary.csv", "referee-sensitivity-summary.csv",
                       _merge(_read(out / "referee-sensitivity-summary.csv"), new_sum, selected))
    return new_sum
