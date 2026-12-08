"""Referee sensitivity: classification, reproduction check, merge, temp-dir cleanup. Synthetic:
run_stage, the restart check and the mutant generator are injected; no app, no CL-SDD."""
import csv
import json
from pathlib import Path

import pytest

from harness import analyze, referee_sensitivity as rs
from harness.referee import RefRow


def row(outcome="pass"):
    return RefRow("SPEC-004", "t.py::x", "t", "SPEC-004", "AC1", outcome, "spec")


def mut(line=1, desc="`1` -> `2`", src="X = 2\n", file="app/core.py"):
    return rs.MutantRec(file, line, 0, "const", desc, src)


@pytest.fixture
def code(tmp_path):
    d = tmp_path / "snap" / "code"
    (d / "app").mkdir(parents=True)
    (d / "app" / "core.py").write_text("X = 1\n", encoding="utf-8")
    return d


def kw(tmp_path, stage_fn, restart_fn=None):
    return dict(run_stage_fn=stage_fn, restart_fn=restart_fn, tmp_root=tmp_path / "tmp")


def test_killed_survived_and_start_failure(tmp_path, code):
    seen = []

    def stage(copy, stage_id, out):
        src = (copy / "app" / "core.py").read_text()
        seen.append(src)
        return [row()] if src == "X = 1\n" else [row("pass"), row("fail"), row("error")]

    surv = rs.evaluate_mutant(code, mut(src="X = 1\n"), 1, **kw(tmp_path, stage))
    assert surv["killed"] is False and surv["failing_tests"] == 0
    dead = rs.evaluate_mutant(code, mut(), 2, **kw(tmp_path, stage))
    assert dead["killed"] is True and dead["failing_tests"] == 2 and dead["app_started"]
    fail = rs.evaluate_mutant(code, mut(), 3, **kw(tmp_path, lambda c, s, o: [row("app-start-failure")]))
    assert fail["killed"] is True and fail["app_started"] is False
    assert (code / "app" / "core.py").read_text() == "X = 1\n"  # original untouched


def test_restart_check_counts_as_a_row(tmp_path, code):
    res = rs.evaluate_mutant(code, mut(), 1, **kw(tmp_path, lambda c, s, o: [row()],
                                                  lambda c, s, o: row("fail")))
    assert res["killed"] is True and res["failing_tests"] == 1


def test_run_summary_and_survivor_log(tmp_path, code):
    muts = [mut(1, "a", "X = 1\n"), mut(2, "b"), mut(3, "c")]

    def stage(copy, s, o):
        return [row()] if (copy / "app" / "core.py").read_text() == "X = 1\n" else [row("fail")]

    log = tmp_path / "log.txt"
    rows, summ = rs.sensitivity_run("clsdd", 1, code, generator=lambda d: muts, repro_logs=[],
                                    log=log, **kw(tmp_path, stage))
    assert [r["killed"] for r in rows] == [False, True, True]
    assert (summ["mutants"], summ["killed"], summ["kill_rate"]) == (3, 2, 0.6667)
    text = log.read_text()
    assert "app/core.py:1:" in text and "app/core.py:2:" not in text


def test_reproduction_flags_missing_timeout_line(tmp_path):
    lg = tmp_path / "clsdd-1.txt"
    lg.write_text("1/2 mutants killed (2 by timeout)\n"
                  "app/core.py:1: timeout (counted as killed): `1` -> `2`\n"
                  "app/core.py:9: timeout (counted as killed): `and` -> `or`\n"
                  "app/core.py:5: survivor line\n", encoding="utf-8")
    n = rs.reproduction_notes([mut(1)], [lg], 1)
    assert len(n) == 1 and "app/core.py:9" in n[0]
    assert rs.reproduction_notes([mut(1), mut(9, "`and` -> `or`")], [lg], 2) == []


def test_reproduction_never_silent(tmp_path):
    empty = tmp_path / "e.txt"
    empty.write_text("0/1 killed\n")
    assert rs.reproduction_notes([mut()], [tmp_path / "missing.txt"], 1) == [
        "reproduction unverified: no log missing.txt"]
    assert "reproduction: count only" in rs.reproduction_notes([mut()], [empty], 1)[0]
    n = rs.reproduction_notes([mut(), mut(2)], [empty], 3)
    assert "MISMATCH: generated 2 mutants, mutation.csv total is 3" in n[0]
    assert "no total" in rs.reproduction_notes([mut()], [empty], None)[0]


def test_errors_not_counted_in_rate(tmp_path, code):
    def stage(copy, s, o):
        if (copy / "app" / "core.py").read_text() == "BOOM\n":
            raise RuntimeError("referee exploded")
        return [row()] if (copy / "app" / "core.py").read_text() == "X = 1\n" else [row("fail")]

    rows, summ = rs.sensitivity_run("baseline", 2, code, generator=lambda d: [mut(), mut(2, src="BOOM\n")],
                                    repro_logs=[], **kw(tmp_path, stage))
    assert rows[1]["killed"] == "" and "referee exploded" in rows[1]["notes"]
    assert summ["kill_rate"] == 1.0 and "errored" in summ["notes"]


def test_temp_dirs_removed_on_success_and_exception(tmp_path, code):
    root = tmp_path / "tmp"
    rs.evaluate_mutant(code, mut(), 1, **kw(tmp_path, lambda c, s, o: [row()]))
    assert not root.exists() or not list(root.iterdir())

    def boom(c, s, o):
        (o / "x").mkdir(parents=True)
        raise RuntimeError("x")

    with pytest.raises(RuntimeError):
        rs.evaluate_mutant(code, mut(), 2, **kw(tmp_path, boom))
    assert not list(root.iterdir())


def ORIG_PASS(copy, s, o):
    return [row()] if (copy / "app" / "core.py").read_text() == "X = 1\n" else [row("fail")]


def make_runs(runs, spec="SPEC-004", complete=("baseline/1", "clsdd/1", "clsdd/2")):
    for rel in complete:
        d = runs / rel / spec
        (d / ".done").mkdir(parents=True)
        (d / ".done" / "snapshot").write_text("x")
        (d / "code" / "app").mkdir(parents=True)
        (d / "code" / "app" / "core.py").write_text("X = 1\n")
    (runs / "baseline" / "2" / spec).mkdir(parents=True)  # incomplete


def test_run_merge_preserves_unselected_and_replaces_selected(tmp_path):
    runs, out = tmp_path / "runs", tmp_path / "data"
    make_runs(runs)
    out.mkdir()
    old = [{"arm": "clsdd", "run": 2, "index": 1, "file": "app/old.py", "line": 7, "op": "o",
            "description": "keep", "killed": "true", "failing_tests": 1, "notes": ""},
           {"arm": "clsdd", "run": 1, "index": 1, "file": "app/old.py", "line": 7, "op": "o",
            "description": "stale", "killed": "true", "failing_tests": 1, "notes": ""}]
    analyze._write_csv(out / "referee-sensitivity.csv", "referee-sensitivity.csv", old)
    analyze._write_csv(out / "referee-sensitivity-summary.csv", "referee-sensitivity-summary.csv",
                       [{"arm": "clsdd", "run": 2, "mutants": 9, "killed": 9, "kill_rate": 1.0},
                        {"arm": "clsdd", "run": 1, "mutants": 9, "killed": 9, "kill_rate": 1.0}])
    rs.run(tmp_path, runs=runs, out=out, only=["clsdd-1", "baseline-2"], tmp_root=tmp_path / "tmp",
           generator=lambda d: [mut()], run_stage_fn=ORIG_PASS, restart_fn=False)
    detail = list(csv.DictReader(open(out / "referee-sensitivity.csv", encoding="utf-8")))
    assert [(r["arm"], r["run"], r["description"]) for r in detail] == [
        ("clsdd", "1", "`1` -> `2`"), ("clsdd", "2", "keep")]
    summ = {(r["arm"], r["run"]): r for r in csv.DictReader(
        open(out / "referee-sensitivity-summary.csv", encoding="utf-8"))}
    assert summ[("clsdd", "2")]["mutants"] == "9"  # untouched
    assert summ[("clsdd", "1")]["mutants"] == "1"
    assert "incomplete" in summ[("baseline", "2")]["notes"]
    assert (out / "referee-sensitivity" / "clsdd-1.txt").is_file()
    assert not (out / "referee-sensitivity" / "clsdd-2.txt").exists()


def test_baseline_not_clean_skips_mutants(tmp_path, code):
    called = []
    rows, summ = rs.sensitivity_run(
        "clsdd", 1, code, generator=lambda d: called.append(1) or [mut()], repro_logs=[],
        **kw(tmp_path, lambda c, s, o: [row(), row("fail"), row("error")]))
    assert rows == [] and called == []
    assert summ["baseline_clean"] is False and summ["notes"] == "baseline not clean: error=1, fail=1, pass=1"
    assert "mutants" not in summ and "killed" not in summ


def test_baseline_clean_flag_and_error_row_is_a_kill(tmp_path, code):
    rows, summ = rs.sensitivity_run("clsdd", 1, code, generator=lambda d: [mut()], repro_logs=[],
                                    **kw(tmp_path, lambda c, s, o: [row("error")] if
                                         (c / "app" / "core.py").read_text() != "X = 1\n" else [row()]))
    assert summ["baseline_clean"] is True and rows[0]["killed"] is True


def test_start_failure_confirmed_and_not_reproduced(tmp_path, code):
    calls = []

    def always(c, s, o):
        calls.append(1)
        return [row("app-start-failure")]

    res = rs.evaluate_mutant(code, mut(), 1, **kw(tmp_path, always))
    assert len(calls) == 2 and res["killed"] and res["start_failure_confirmed"]
    assert not res["app_started"]

    seq = iter([[row("app-start-failure")], [row()]])
    res = rs.evaluate_mutant(code, mut(), 1, **kw(tmp_path, lambda c, s, o: next(seq)))
    assert res["killed"] is False and "start failure not reproduced" in res["notes"]
    assert not res["start_failure_confirmed"]

    calls.clear()  # mixed failures are not rerun
    res = rs.evaluate_mutant(code, mut(), 1, **kw(tmp_path, lambda c, s, o: calls.append(1) or
                                                  [row("app-start-failure"), row("fail")]))
    assert len(calls) == 1 and res["killed"]


def test_summary_counts_confirmed_starts(tmp_path, code):
    def stage(c, s, o):
        return [row()] if (c / "app" / "core.py").read_text() == "X = 1\n" else [row("app-start-failure")]
    _, summ = rs.sensitivity_run("clsdd", 1, code, generator=lambda d: [mut(), mut(2)],
                                 repro_logs=[], **kw(tmp_path, stage))
    assert (summ["app_start_failures"], summ["start_failures_confirmed"]) == (2, 2)


def test_restart_exception_rules(tmp_path, code):
    def boom(c, s, o):
        raise RuntimeError("restart broke")

    res = rs.evaluate_mutant(code, mut(), 1, **kw(tmp_path, lambda c, s, o: [row("fail")], boom))
    assert res["killed"] and "restart check error" in res["notes"]
    with pytest.raises(RuntimeError):
        rs.evaluate_mutant(code, mut(), 1, **kw(tmp_path, lambda c, s, o: [row()], boom))


def test_max_notes_partial(tmp_path, code):
    _, summ = rs.sensitivity_run("clsdd", 1, code, generator=lambda d: [mut(), mut(2), mut(3)],
                                 repro_logs=[], max_n=2, **kw(tmp_path, ORIG_PASS))
    assert summ["mutants"] == 2 and "partial: first 2 mutants" in summ["notes"]


def test_run_survives_unclean_baseline_and_writes_every_run(tmp_path):
    runs, out = tmp_path / "runs", tmp_path / "data"
    make_runs(runs)
    (runs / "clsdd" / "1" / "SPEC-004" / "code" / "app" / "core.py").write_text("X = 9\n")  # bad baseline
    out.mkdir()

    def stage(c, s, o):
        src = (c / "app" / "core.py").read_text()
        return [row("fail")] if src in ("X = 9\n", "X = 2\n") else [row()]

    summ = rs.run(tmp_path, runs=runs, out=out, tmp_root=tmp_path / "tmp",
                  generator=lambda d: [mut()], run_stage_fn=stage, restart_fn=False)
    rows = list(csv.DictReader(open(out / "referee-sensitivity.csv", encoding="utf-8")))
    sm = {(r["arm"], r["run"]): r for r in csv.DictReader(
        open(out / "referee-sensitivity-summary.csv", encoding="utf-8"))}
    assert sm[("clsdd", "1")]["baseline_clean"] == "false"
    assert sm[("clsdd", "1")]["notes"].startswith("baseline not clean")
    assert sm[("clsdd", "2")]["killed"] == "1" and sm[("baseline", "1")]["baseline_clean"] == "true"
    assert {(r["arm"], r["run"]) for r in rows} == {("baseline", "1"), ("clsdd", "2")}
    assert len(summ) == 4


def test_run_exception_becomes_noted_row_and_keeps_others(tmp_path):
    runs, out = tmp_path / "runs", tmp_path / "data"
    make_runs(runs)
    out.mkdir()

    def gen(d):
        if "baseline" in d.parts[-5:]:
            raise RuntimeError("generator died")
        return [mut()]

    rs.run(tmp_path, runs=runs, out=out, tmp_root=tmp_path / "tmp", generator=gen,
           run_stage_fn=ORIG_PASS, restart_fn=False)
    sm = {(r["arm"], r["run"]): r for r in csv.DictReader(
        open(out / "referee-sensitivity-summary.csv", encoding="utf-8"))}
    assert "run failed: RuntimeError: generator died" in sm[("baseline", "1")]["notes"]
    assert sm[("clsdd", "1")]["mutants"] == "1" and sm[("clsdd", "2")]["mutants"] == "1"
