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

# a mutant line as `cl-sdd mutate` prints it: timeouts `file:line: timeout (counted as killed):
# desc`, survivors `file:line: desc`; desc is one of the forms mutate.generate_mutants writes
_DESC = (r"`[^`]*` -> `[^`]*`|removed `not`|guard body `raise \.\.\.` replaced by `pass`")
_MUTANT_LINE_RE = re.compile(
    rf"^(\S+?):(\d+): (timeout \(counted as killed\): )?({_DESC})$")


def _logname(path: Path) -> str:
    """The log as data/<dir>/<file>: data/mutation/clsdd-1.txt and data/mutation-green/clsdd-1.txt
    share a basename, so the directory is always named."""
    p = Path(path)
    return f"{p.parent.name}/{p.name}"


def timeout_lines(path: Path) -> list[tuple[str, int, str]]:
    """(file, line, description) of every `timeout (counted as killed)` line in a cl-sdd log."""
    return [(f, ln, d) for kind, f, ln, d in mutant_lines(path) if kind == "timeout"]


def mutant_lines(path: Path) -> list[tuple[str, str, int, str]]:
    """(kind, file, line, description), kind `timeout` or `survivor`, for every mutant a cl-sdd
    mutate log lists (it lists timeouts and survivors, not the mutants its tests killed)."""
    if not Path(path).is_file():
        return []
    out = []
    for ln in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = _MUTANT_LINE_RE.match(ln.strip())
        if m:
            out.append(("timeout" if m.group(3) else "survivor", m.group(1).replace("\\", "/"),
                        int(m.group(2)), m.group(4).strip()))
    return out


def reproduction_notes(mutants: list[MutantRec], logs: list[Path],
                       expected_total: int | None = None,
                       total_source: str = "mutation.csv") -> list[str]:
    """Never silent, and says what was checked. len(mutants) is compared with `expected_total`
    (from `total_source`). Every mutant line (timeout or survivor) of each log must be in the
    generated list: each one that is not is a MISMATCH note, and a log whose lines all match gets
    a positive note with the counts. A missing log, or one that lists no mutants (a red suite
    stops before mutating), is stated. Logs are named with their directory."""
    have = {(x.file, x.line, x.description.strip()) for x in mutants}
    notes, tail = [], []
    if expected_total is None:
        notes.append(f"reproduction unverified: no total in {total_source}")
    elif expected_total != len(mutants):
        notes.append(f"reproduction MISMATCH: generated {len(mutants)} mutants, "
                     f"{total_source} total is {expected_total}")
    else:
        tail.append(f"reproduction: generated {len(mutants)} mutants, {total_source} total "
                    f"is {expected_total}: count matches")
    for log in logs:
        name = _logname(log)
        if not Path(log).is_file():
            notes.append(f"reproduction unverified: no log {name}")
            continue
        lines = mutant_lines(log)
        if not lines:
            notes.append(f"reproduction: {name} lists no mutants (nothing to match)")
            continue
        bad = [(k, f, ln, d) for k, f, ln, d in lines if (f, ln, d) not in have]
        for k, f, ln, d in bad:
            notes.append(f"reproduction MISMATCH: {name} {k} line {f}:{ln} "
                         f"`{d}` not in the generated mutants")
        n_t = sum(1 for k, *_ in lines if k == "timeout")
        n_s = len(lines) - n_t
        ok = len(lines) - len(bad)
        notes.append(f"reproduction: {ok} of {len(lines)} listed mutants matched "
                     f"({_plural(n_t, 'timeout line')}, {_plural(n_s, 'survivor line')}; {name})")
    return notes + tail


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _expected_total(out: Path, arm: str, run_: int) -> tuple[int | None, str]:
    """The total to compare the generated count with: the primary run's (mutation.csv), else the
    green-subset run's (mutation-green.csv, same generator, code and cap)."""
    for name, label in (("mutation.csv", "mutation.csv"),
                        ("mutation-green.csv", "mutation-green.csv (green-subset run)")):
        tot = next((r.get("total") for r in _read(out / name)
                    if r["arm"] == arm and str(r["run"]) == str(run_)), None)
        if tot not in (None, ""):
            return int(tot), label
    return None, "mutation.csv or mutation-green.csv"


def _repro_logs(out: Path, arm: str, run_: int) -> list[Path]:
    logs = [out / "mutation" / f"{arm}-{run_}.txt"]
    if arm == "clsdd":
        logs.append(out / "mutation-green" / f"clsdd-{run_}.txt")
    return logs


# ------------------------------------------------------------------ one mutant

def _attempt(code_dir: Path, mut: MutantRec | None, idx: int, *, run_stage_fn: StageRunner,
             restart_fn: RestartRunner | None, tmp_root: Path) -> dict:
    """One referee pass in a fresh temp copy (mutant applied unless `mut` is None: the baseline).
    The temp dir is removed on success and on exception. A restart-check exception after
    run_stage returned non-pass rows keeps those rows (noted); after an all-pass run_stage it
    propagates."""
    base = Path(tmp_root) / f"refsens-{secrets.token_hex(4)}"
    try:
        copy = base / "code"
        shutil.copytree(code_dir, copy, ignore=analyze._IGNORE)
        if mut is not None:
            (copy / mut.file).write_bytes(mut.source.encode("utf-8"))
        out = base / "out" / str(idx)
        rows = list(run_stage_fn(copy, STAGE, out))
        note = ""
        if restart_fn is not None:
            try:
                rows.append(restart_fn(copy, STAGE, out))
            except Exception as e:
                if all(r.outcome == "pass" for r in rows):
                    raise
                note = f"restart check error: {type(e).__name__}: {e}"
        counts: dict[str, int] = {}
        for r in rows:
            counts[r.outcome] = counts.get(r.outcome, 0) + 1
        bad = [r for r in rows if r.outcome != "pass"]
        return {"killed": bool(bad), "failing_tests": len(bad), "counts": counts,
                "only_start_failure": bool(bad) and all(r.outcome == "app-start-failure"
                                                        for r in bad),
                "start_failure": any(r.outcome == "app-start-failure" for r in rows),
                "notes": note}
    finally:
        remove_tree(base)


def evaluate_mutant(code_dir: Path, mut: MutantRec | None, idx: int, *, run_stage_fn: StageRunner,
                    restart_fn: RestartRunner | None, tmp_root: Path,
                    confirm_start_failure: bool = True) -> dict:
    """Killed = any row not `pass` (harness `error` rows included). A mutant whose only non-pass
    outcomes are app-start-failure is rerun once: killed only if the rerun also fails to start,
    otherwise the rerun's result stands (note "start failure not reproduced"). Returns killed /
    failing_tests / app_started / start_failure_confirmed / counts / notes."""
    kw = dict(run_stage_fn=run_stage_fn, restart_fn=restart_fn, tmp_root=tmp_root)
    res = _attempt(code_dir, mut, idx, **kw)
    confirmed = False
    if confirm_start_failure and res["only_start_failure"]:
        try:
            again = _attempt(code_dir, mut, idx, **kw)
        except Exception as e:
            raise RuntimeError(f"rerun failed after a first-attempt app start failure: "
                               f"{type(e).__name__}: {e}") from e
        if again["only_start_failure"]:
            confirmed = True
            res["notes"] = "; ".join(filter(None, [res["notes"], "app did not start (confirmed on rerun)"]))
        else:
            res = {**again, "notes": "; ".join(filter(None, [again["notes"],
                                                             "start failure not reproduced"]))}
    elif res["only_start_failure"]:
        res["notes"] = "; ".join(filter(None, [res["notes"], "app did not start"]))
    return {"killed": res["killed"], "failing_tests": res["failing_tests"],
            "app_started": not res["start_failure"], "start_failure_confirmed": confirmed,
            "counts": res["counts"], "notes": res["notes"]}


# ------------------------------------------------------------------ one run, rows

def sensitivity_run(arm: str, run_: int, code_dir: Path, *, generator: Generator,
                    run_stage_fn: StageRunner, restart_fn: RestartRunner | None,
                    tmp_root: Path, repro_logs: list[Path], max_n: int | None = None,
                    expected_total: int | None = None, total_source: str = "mutation.csv",
                    log: Path | None = None) -> tuple[list[dict], dict]:
    """(per-mutant rows, summary row) for one final snapshot. The unmutated snapshot goes through
    the same path first; if it is not all-pass the run's mutants are not scored."""
    kw = dict(run_stage_fn=run_stage_fn, restart_fn=restart_fn, tmp_root=tmp_root)
    try:
        base = evaluate_mutant(code_dir, None, 0, confirm_start_failure=False, **kw)
        base_note = ("baseline not clean: " + ", ".join(f"{k}={v}" for k, v in
                                                       sorted(base["counts"].items()))
                     if base["killed"] else "")
    except Exception as e:
        base, base_note = {"killed": True}, f"baseline not clean: referee error: {type(e).__name__}: {e}"
    if base["killed"]:
        summary = {"arm": arm, "run": run_, "baseline_clean": False, "notes": base_note}
        if log is not None:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(f"{arm}-{run_}: {base_note}\n", encoding="utf-8")
        return [], summary
    mutants = generator(code_dir)
    notes: list[str] = []
    if max_n is not None:
        mutants = mutants[:max_n]
        notes.append(f"partial: first {max_n} mutants")
    else:
        notes += reproduction_notes(mutants, repro_logs, expected_total, total_source)
    rows: list[dict] = []
    survivors: list[str] = []
    errors = starts = confirmed = 0
    for i, mut in enumerate(mutants, 1):
        row = {"arm": arm, "run": run_, "index": i, "file": mut.file, "line": mut.line,
               "op": mut.op, "description": mut.description}
        try:
            res = evaluate_mutant(code_dir, mut, i, **kw)
        except Exception as e:  # infrastructure failure: neither killed nor survived
            errors += 1
            row.update(killed="", failing_tests="", notes=f"referee error: {type(e).__name__}: {e}")
        else:
            starts += not res["app_started"]
            confirmed += res["start_failure_confirmed"]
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
               "app_start_failures": starts, "start_failures_confirmed": confirmed,
               "baseline_clean": True, "notes": "; ".join(notes)}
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
    new_sum: list[dict] = []

    def flush(arm: str, run_: int, rows: list[dict], summ: dict) -> None:
        """Write both CSVs now (merge keeps every other run's rows), so a later failure
        can never lose this run's result."""
        key = {(arm, str(run_))}
        analyze._write_csv(out / "referee-sensitivity.csv", "referee-sensitivity.csv",
                           _merge(_read(out / "referee-sensitivity.csv"), rows, key))
        analyze._write_csv(out / "referee-sensitivity-summary.csv",
                           "referee-sensitivity-summary.csv",
                           _merge(_read(out / "referee-sensitivity-summary.csv"), [summ], key))
        new_sum.append(summ)

    for arm, run_, rd in analyze._runs(runs):
        if chosen is not None and f"{arm}-{run_}" not in chosen:
            continue
        final = rd / STAGE
        if not analyze._has_snapshot(final):
            flush(arm, run_, [], {"arm": arm, "run": run_, "notes":
                                  f"no {STAGE} code snapshot (run incomplete): not run"})
            continue
        try:
            expected, source = _expected_total(out, arm, run_)
            rows, summ = sensitivity_run(arm, run_, final / "code", generator=generator,
                                         run_stage_fn=run_stage_fn, restart_fn=restart_fn,
                                         tmp_root=tmp_root, repro_logs=_repro_logs(out, arm, run_),
                                         max_n=max_n, expected_total=expected,
                                         total_source=source,
                                         log=out / "referee-sensitivity" / f"{arm}-{run_}.txt")
        except Exception as e:  # one run's failure must not lose the others
            rows, summ = [], {"arm": arm, "run": run_,
                              "notes": f"run failed: {type(e).__name__}: {e}"}
        flush(arm, run_, rows, summ)
        if summ.get("baseline_clean") is False or "mutants" not in summ:
            print(f"referee-sensitivity: {arm}-{run_}: {summ['notes']}")
        else:
            print(f"referee-sensitivity: {arm}-{run_}: {summ['killed']}/{summ['mutants']} killed")
    return new_sum


# ------------------------------------------------------------------ reproduction check only

def _is_repro_note(note: str) -> bool:
    return note.startswith("reproduction")


def recheck_reproduction(repo: Path = arms.REPO, runs: Path | None = None,
                         out: Path | None = None, *, clsdd_repo: Path = arms.DEFAULT_CLSDD_REPO,
                         only: list[str] | None = None, python: Path | None = None,
                         tmp_root: Path = TMP_ROOT,
                         generator: Generator | None = None) -> list[dict]:
    """Recompute only the reproduction notes of scored runs: regenerate the mutants (no referee,
    no mutation run), check them against the per-mutant rows already in referee-sensitivity.csv
    (refuse if they differ: the notes would describe other mutants), and replace the
    `reproduction...` notes in the summary CSV and the per-run log. Every other column, row and
    note is kept as it was. Runs without a full scored result (baseline not clean, partial
    `--max`, failed) are left untouched."""
    repo = Path(repo)
    runs = Path(runs) if runs else repo / "runs"
    out = Path(out) if out else repo / "data"
    chosen = None if not only else {o.strip() for o in only}
    if generator is None:
        py = Path(python) if python else ensure_venv(repo, ARM_VENV)
        generator = clsdd_generator(repo=repo, clsdd_repo=Path(clsdd_repo), python=py,
                                    tmp_root=tmp_root)
    summary = _read(out / "referee-sensitivity-summary.csv")
    per_mutant = _read(out / "referee-sensitivity.csv")
    dirs = {(arm, str(run_)): rd for arm, run_, rd in analyze._runs(runs)}
    changed = []
    for s in summary:
        key = (s["arm"], str(s["run"]))
        if chosen is not None and f"{key[0]}-{key[1]}" not in chosen:
            continue
        old = [n for n in (s.get("notes") or "").split("; ") if n]
        if (s.get("baseline_clean") or "").strip().lower() != "true" or not s.get("mutants") \
                or any(n.startswith("partial:") for n in old) or key not in dirs:
            print(f"referee-sensitivity recheck: {key[0]}-{key[1]}: no full scored result, skipped")
            continue
        mutants = generator(dirs[key] / STAGE / "code")
        scored = [(r["file"], str(r["line"]), r["op"], r["description"])
                  for r in sorted((r for r in per_mutant if (r["arm"], str(r["run"])) == key),
                                  key=lambda r: int(r["index"]))]
        regen = [(m.file, str(m.line), m.op, m.description) for m in mutants]
        if regen != scored:
            raise RuntimeError(f"{key[0]}-{key[1]}: regenerated mutants differ from the scored "
                               f"rows in referee-sensitivity.csv ({len(regen)} vs {len(scored)}); "
                               "notes not rewritten")
        expected, source = _expected_total(out, key[0], key[1])
        repro = reproduction_notes(mutants, _repro_logs(out, key[0], key[1]), expected, source)
        s["notes"] = "; ".join(repro + [n for n in old if not _is_repro_note(n)])
        log = out / "referee-sensitivity" / f"{key[0]}-{key[1]}.txt"
        if log.is_file():
            lines = log.read_text(encoding="utf-8").splitlines()
            kept = [ln for ln in lines[1:] if not _is_repro_note(ln)]
            log.write_text("\n".join(lines[:1] + repro + kept) + "\n", encoding="utf-8")
        changed.append(s)
        print(f"referee-sensitivity recheck: {key[0]}-{key[1]}: {s['notes']}")
    analyze._write_csv(out / "referee-sensitivity-summary.csv", "referee-sensitivity-summary.csv",
                       summary)
    return changed
