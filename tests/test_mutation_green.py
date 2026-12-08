"""Exploratory green-subset mutation: exclusion parsing, iteration, row reuse. Synthetic: the
pytest runner and cl-sdd are injected, no real install and no real runs."""
import csv
import json
import shlex
import tomllib
from pathlib import Path

import pytest

from harness import __main__ as cli
from harness import analyze, mutation_green as mg

HEADER = ("arm,run,total,killed,timeouts,catch_rate,excluded_tests,excluded_files,collected_full,collected_scored,notes")


# ------------------------------------------------------------------ parsing

def test_parse_failed_and_param_ids():
    out = ("FAILED tests/e2e/test_a.py::test_x - assert 1 == 2\n"
           "FAILED tests/unit/test_b.py::test_p[a - b] - boom\n"
           "FAILED tests/unit/test_b.py::test_q[x] - boom\n"
           "FAILED tests/unit/test_b.py::TestC::test_r\n")
    des, ign = mg.parse_exclusions(out)
    assert [t for t, _ in des] == ["tests/e2e/test_a.py::test_x",
                                   "tests/unit/test_b.py::test_p[a - b]",
                                   "tests/unit/test_b.py::test_q[x]",
                                   "tests/unit/test_b.py::TestC::test_r"]
    assert ign == []
    assert des[0][1] == "FAILED tests/e2e/test_a.py::test_x - assert 1 == 2"  # reason line kept


def test_parse_collection_error_is_ignore_and_fixture_error_is_deselect():
    out = ("ERROR tests/integration/adversarial/SPEC-001/test_adversarial.py - import file mismatch\n"
           "ERROR tests/unit/test_c.py::test_needs_fixture - fixture 'x' not found\n")
    des, ign = mg.parse_exclusions(out)
    assert [t for t, _ in ign] == ["tests/integration/adversarial/SPEC-001/test_adversarial.py"]
    assert [t for t, _ in des] == ["tests/unit/test_c.py::test_needs_fixture"]


def test_parse_windows_backslash_paths_keep_param_backslashes():
    out = ("ERROR tests\\integration\\test_w.py - boom\n"
           "FAILED tests\\e2e\\test_v.py::test_p[a\\b] - bad\n")
    des, ign = mg.parse_exclusions(out)
    assert [t for t, _ in ign] == ["tests/integration/test_w.py"]
    assert [t for t, _ in des] == ["tests/e2e/test_v.py::test_p[a\\b]"]


def test_parse_ignores_noise_and_dedupes():
    out = ("______ ERROR collecting tests/x.py ______\n"
           "ERROR collecting tests/x.py\n"  # progress text, not a path
           "FAILED tests/a.py::t - x\nFAILED tests/a.py::t - x\n")
    des, ign = mg.parse_exclusions(out)
    assert [t for t, _ in des] == ["tests/a.py::t"] and ign == []


def test_command_quotes_node_ids_and_keeps_x_q():
    cmd = mg.test_command(["tests/a.py::t[a b]"], ["tests/z.py"], windows=False)
    assert cmd.startswith("python -m pytest tests --deselect ")
    assert cmd.endswith(" -x -q")
    assert shlex.split(cmd) == ["python", "-m", "pytest", "tests", "--deselect", "tests/a.py::t[a b]",
                                "--ignore", "tests/z.py", "-x", "-q"]
    assert mg.test_command([], []) == "python -m pytest tests -x -q"


def test_windows_quoting_is_double_quotes_never_single():
    cmd = mg.test_command(["tests/a.py::t[1]", "tests/a.py::t[a b]", "tests/a.py::plain"],
                          ["tests/z.py"], windows=True)
    assert "'" not in cmd
    assert '--deselect "tests/a.py::t[1]"' in cmd      # brackets: double-quoted
    assert '--deselect "tests/a.py::t[a b]"' in cmd    # space: double-quoted
    assert "--deselect tests/a.py::plain " in cmd      # nothing to protect: bare
    assert "--ignore tests/z.py -x -q" in cmd
    assert mg.quote_arg("a\"b c", windows=True) == '"a\\"b c"'  # list2cmdline escaping kept
    assert "'" in mg.test_command(["tests/a.py::t[a b]"], [], windows=False)


def test_probe_and_written_command_share_one_quoting(tmp_path):
    for win in (True, False):
        run = Script((1, "FAILED tests/t.py::a[x y] - e\nERROR tests/d d.py - m"), (0, "ok"))
        res = mg.find_green_command(run, Path("."), {}, [], windows=win)
        probe = run.calls[1]
        # byte-identical but for the flags: -x -q (written) vs -q -p no:cacheprovider -rfE (probe)
        assert probe.removesuffix(" -q -p no:cacheprovider -rfE") + " -x -q" == res["command"]
        assert res["command"] == mg.test_command(res["deselects"], res["ignores"], win)


# ------------------------------------------------------------------ iteration

class Script:
    """A pytest runner replaying (exit, output) pairs; records the argv of every pass."""
    def __init__(self, *results):
        self.results, self.calls = list(results), []

    def __call__(self, copy, env, args):
        self.calls.append(args)
        return self.results.pop(0)


def test_already_green_has_no_exclusions_and_unchanged_command():
    run = Script((0, "10 passed"))
    log = []
    res = mg.find_green_command(run, Path("."), {}, log)
    assert res["green"] and res["deselects"] == [] and res["ignores"] == []
    assert res["command"] == "python -m pytest tests -x -q"
    assert run.calls[0] == "python -m pytest tests -q -p no:cacheprovider -rfE"
    assert "-x" not in run.calls[0].split()


def test_green_on_second_pass_and_exposed_file():
    run = Script((2, "ERROR tests/a/test_dup.py - import file mismatch\n1 error"),
                 (1, "FAILED tests/b/test_f.py::test_g[1] - assert\n1 failed"),
                 (0, "5 passed"))
    log = []
    res = mg.find_green_command(run, Path("."), {}, log)
    assert res["green"]
    assert res["ignores"] == ["tests/a/test_dup.py"]
    assert res["deselects"] == ["tests/b/test_f.py::test_g[1]"]
    # exclusions accumulate into the next pass
    assert "--ignore" in run.calls[1] and "--deselect" in run.calls[2] and "--ignore" in run.calls[2]
    assert "--deselect" not in run.calls[1]
    assert res["command"].endswith(" -x -q")
    text = "\n".join(log)
    assert "ignore tests/a/test_dup.py" in text and "reason: ERROR tests/a/test_dup.py - import" in text
    assert "deselect tests/b/test_f.py::test_g[1]" in text


def test_stays_red_after_cap_gives_note_and_no_command():
    # every pass exposes a new failure: 1 run + MAX_REPEATS reruns, never green
    run = Script(*[(1, f"FAILED tests/t.py::t{i} - x") for i in range(mg.MAX_REPEATS + 1)])
    res = mg.find_green_command(run, Path("."), {}, [])
    assert not res["green"] and res["command"] is None
    assert len(run.calls) == mg.MAX_REPEATS + 1
    assert "still red" in res["note"] and str(mg.MAX_REPEATS) in res["note"]
    assert len(res["deselects"]) == mg.MAX_REPEATS  # the last round's finds are not applied


def test_red_without_progress_stops_early():
    run = Script((1, "FAILED tests/t.py::a - x"), (1, "FAILED tests/t.py::a - x"))
    res = mg.find_green_command(run, Path("."), {}, [])
    assert not res["green"] and "no new" in res["note"] and len(run.calls) == 2
    run = Script((1, "something unparseable\n1 failed"))
    assert not mg.find_green_command(run, Path("."), {}, [])["green"]


def test_nothing_collected_is_red_with_note():
    run = Script((2, "ERROR tests/only.py - boom"), (5, "no tests ran in 0.01s"))
    res = mg.find_green_command(run, Path("."), {}, [])
    assert not res["green"] and "nothing remains collected" in res["note"]


# ------------------------------------------------------------------ one run (sandbox injected)

class CollectScript(Script):
    """Probe passes replayed in order; --collect-only runs answer from the exclusions given:
    12 ids with none, 9 with any (a prefix --deselect removed 3 ids, --ignore a file)."""
    def __call__(self, copy, env, cmd):
        if "--collect-only" in cmd:
            self.calls.append(cmd)
            n = 12 if "--deselect" not in cmd and "--ignore" not in cmd else 9
            return 0, ("\n").join(f"tests/t.py::t{i}" for i in range(n)) + f"\n\n{n} tests collected in 0.1s"
        return super().__call__(copy, env, cmd)


def _fake_sandbox(tmp_path):
    def build(code_dir, *, repo, clsdd_repo, python, base):
        copy = base / "repo"
        copy.mkdir(parents=True)
        (copy / "cl-sdd.config.toml").write_text(
            '[mutate]\ntest_command = "python -m pytest tests -x -q"\nother = 1\n', encoding="utf-8")
        return copy, {"PATH": ""}
    return build


def test_run_mutation_green_writes_command_and_scores(tmp_path, monkeypatch):
    monkeypatch.setattr(analyze, "_build_sandbox", _fake_sandbox(tmp_path))
    seen = {}

    def invoke(copy, env):
        seen["cfg"] = tomllib.loads((copy / "cl-sdd.config.toml").read_text(encoding="utf-8"))
        mj = copy / "specs" / "SPEC-004" / "verification" / "mutation.json"
        mj.parent.mkdir(parents=True)
        mj.write_text(json.dumps({"total": 10, "killed": 7, "timeouts": 1}), encoding="utf-8")
        return 0, "7/10"

    monkeypatch.setattr(analyze, "_invoke_mutate", invoke)
    run = CollectScript((1, "FAILED tests/t.py::a[x y] - e\nERROR tests/dup.py - m"), (0, "ok"))
    log = tmp_path / "log" / "clsdd-1.txt"
    res = mg.run_mutation_green(tmp_path, repo=tmp_path, clsdd_repo=tmp_path, python=Path("py"),
                                tmp_root=tmp_path / "w", log=log, pytest_runner=run)
    assert (res["total"], res["killed"], res["timeouts"]) == (10, 7, 1)
    assert (res["excluded_tests"], res["excluded_files"], res["notes"]) == (1, 1, "")
    # one --deselect argument, but pytest matched by prefix: the true effect is measured
    assert (res["collected_full"], res["collected_scored"]) == (12, 9)
    assert res["collected_full"] - res["collected_scored"] != res["excluded_tests"]
    cmd = seen["cfg"]["mutate"]["test_command"]
    assert shlex.split(cmd) == ["python", "-m", "pytest", "tests", "--deselect", "tests/t.py::a[x y]",
                                "--ignore", "tests/dup.py", "-x", "-q"]
    assert seen["cfg"]["mutate"]["other"] == 1
    text = log.read_text(encoding="utf-8")
    assert "deselect tests/t.py::a[x y]" in text and "7/10" in text
    assert not any((tmp_path / "w").iterdir())


def test_run_mutation_green_red_gives_no_score_and_no_mutate(tmp_path, monkeypatch):
    monkeypatch.setattr(analyze, "_build_sandbox", _fake_sandbox(tmp_path))
    monkeypatch.setattr(analyze, "_invoke_mutate",
                        lambda *a: pytest.fail("cl-sdd mutate must not run on a red subset"))
    run = Script((1, "unparseable"))
    res = mg.run_mutation_green(tmp_path, repo=tmp_path, clsdd_repo=tmp_path, python=Path("py"),
                                tmp_root=tmp_path / "w", pytest_runner=run)
    assert res["total"] is None and "still red" in res["notes"]


# ------------------------------------------------------------------ rows / reuse

def _tree(root: Path, runs):
    for arm, n in runs:
        d = root / arm / str(n) / "SPEC-004"
        (d / ".done").mkdir(parents=True)
        (d / ".done" / "snapshot").write_text("x", encoding="utf-8")
        (d / "code").mkdir()


PRIMARY = ("arm,run,total,killed,timeouts,catch_rate,notes\n"
           "baseline,1,50,49,2,0.98,\n"
           "baseline,2,,,,,cl-sdd mutate exit 2: FAILED x\n"
           "clsdd,1,,,,,cl-sdd mutate exit 2: ERROR y\n")


def test_unselected_reuse_green_primary_or_not_run(tmp_path):
    runs = tmp_path / "runs"
    _tree(runs, [("baseline", 1), ("baseline", 2), ("clsdd", 1), ("clsdd", 2)])
    prim = tmp_path / "mutation.csv"
    prim.write_text(PRIMARY, encoding="utf-8")
    called = []

    def runner(arm, run, code_dir):
        called.append((arm, run))
        return {"total": 8, "killed": 6, "timeouts": 0, "excluded_tests": 2, "excluded_files": 1,
                "notes": ""}

    rows = {(r["arm"], r["run"]): r
            for r in mg.mutation_green_rows(runs, prim, runner, only=["clsdd-1"])}
    assert called == [("clsdd", 1)]
    b1 = rows[("baseline", 1)]
    assert (b1["total"], b1["killed"], b1["timeouts"], b1["catch_rate"]) == ("50", "49", "2", "0.98")
    assert (b1["excluded_tests"], b1["excluded_files"], b1["notes"]) == (0, 0, mg.REUSE_NOTE)
    for k in (("baseline", 2), ("clsdd", 2)):  # red primary / absent primary: nothing copied
        assert rows[k]["notes"] == "not run" and not rows[k].get("total")
    c1 = rows[("clsdd", 1)]
    assert (c1["total"], c1["catch_rate"], c1["excluded_tests"], c1["excluded_files"]) == (8, 0.75, 2, 1)


def test_run_writes_csv_with_schema_and_leaves_primary_alone(tmp_path):
    runs, out = tmp_path / "runs", tmp_path / "data"
    _tree(runs, [("baseline", 1), ("clsdd", 1)])
    out.mkdir()
    (out / "mutation.csv").write_text(PRIMARY, encoding="utf-8")
    mg.run(tmp_path, runs=runs, out=out, only=["clsdd-1"], runner=lambda a, r, c: {
        "total": None, "killed": None, "timeouts": None, "excluded_tests": 3, "excluded_files": 0,
        "notes": "still red after 3 exclusion rounds"})
    text = (out / "mutation-green.csv").read_text(encoding="utf-8")
    assert text.splitlines()[0] == HEADER
    rows = {(r["arm"], r["run"]): r for r in csv.DictReader(text.splitlines())}
    assert rows[("clsdd", "1")]["excluded_tests"] == "3" and rows[("clsdd", "1")]["total"] == ""
    assert rows[("baseline", "1")]["notes"] == mg.REUSE_NOTE
    assert (out / "mutation.csv").read_text(encoding="utf-8") == PRIMARY


def test_cli_registers_mutation_green(tmp_path, monkeypatch):
    got = {}
    monkeypatch.setattr(mg, "run", lambda repo, **kw: got.update(kw))
    assert cli.main(["mutation-green", "--runs", str(tmp_path), "--out", str(tmp_path),
                     "--only", "clsdd-1", "clsdd-3"]) == 0
    assert got["only"] == ["clsdd-1", "clsdd-3"] and got["out"] == tmp_path


def test_default_runner_runs_the_command_string_through_a_shell(tmp_path):
    code, out = mg._default_runner()(tmp_path, dict(__import__("os").environ), "echo hello-shell")
    assert code == 0 and "hello-shell" in out


def test_collect_error_on_full_leaves_count_empty_with_note_and_scored_still_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(analyze, "_build_sandbox", _fake_sandbox(tmp_path))

    def invoke(copy, env):
        mj = copy / "specs" / "SPEC-004" / "verification" / "mutation.json"
        mj.parent.mkdir(parents=True)
        mj.write_text(json.dumps({"total": 4, "killed": 2, "timeouts": 0}), encoding="utf-8")
        return 0, "ok"

    class S(CollectScript):
        def __call__(self, copy, env, cmd):
            if "--collect-only" in cmd and "--ignore" not in cmd:
                return 2, "ERROR tests/dup.py - boom\n1 error"
            return super().__call__(copy, env, cmd)

    monkeypatch.setattr(analyze, "_invoke_mutate", invoke)
    res = mg.run_mutation_green(tmp_path, repo=tmp_path, clsdd_repo=tmp_path, python=Path("py"),
                                tmp_root=tmp_path / "w",
                                pytest_runner=S((2, "ERROR tests/dup.py - m"), (0, "ok")))
    assert res["collected_full"] is None and res["collected_scored"] == 9
    assert "collected_full unavailable" in res["notes"] and res["total"] == 4


def test_windows_percent_refused_and_run_gets_note_no_score(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        mg.quote_arg("tests/a.py::t[50%]", windows=True)
    monkeypatch.setattr(analyze, "_build_sandbox", _fake_sandbox(tmp_path))
    monkeypatch.setattr(analyze, "_invoke_mutate", lambda *a: pytest.fail("no mutate"))
    run = Script((1, "FAILED tests/t.py::a%x - e"), (0, "ok"))  # '%' in the base itself
    res = mg.run_mutation_green(tmp_path, repo=tmp_path, clsdd_repo=tmp_path, python=Path("py"),
                                tmp_root=tmp_path / "w", pytest_runner=run, windows=True)
    assert res["total"] is None and "refused" in res["notes"]


def test_collected_counts_land_in_csv_and_reused_rows_are_empty(tmp_path):
    runs, out = tmp_path / "runs", tmp_path / "data"
    _tree(runs, [("baseline", 1), ("clsdd", 1)])
    out.mkdir()
    (out / "mutation.csv").write_text(PRIMARY, encoding="utf-8")
    mg.run(tmp_path, runs=runs, out=out, only=["clsdd-1"], runner=lambda a, r, c: {
        "total": 8, "killed": 6, "timeouts": 0, "excluded_tests": 1, "excluded_files": 0,
        "collected_full": 12, "collected_scored": 9, "notes": ""})
    rows = {(r["arm"], r["run"]): r for r in csv.DictReader(
        (out / "mutation-green.csv").read_text(encoding="utf-8").splitlines())}
    assert (rows[("clsdd", "1")]["collected_full"], rows[("clsdd", "1")]["collected_scored"]) == ("12", "9")
    assert rows[("baseline", "1")]["collected_full"] == rows[("baseline", "1")]["collected_scored"] == ""
    assert rows[("baseline", "1")]["notes"] == mg.REUSE_NOTE


NL = chr(10)
PCT = "tests/integration/adversarial/SPEC-001/test_adv.py::test_SPEC_001_AC6_bad_ids"


def test_percent_id_is_replaced_by_its_parametrize_base_and_logged():
    run = Script((1, f"FAILED {PCT}[%201] - e\nFAILED {PCT}[%2F] - e"), (0, "ok"))
    log = []
    res = mg.find_green_command(run, Path("."), {}, log, windows=True)
    assert res["green"] and res["deselects"] == [PCT]          # deduped to one base
    assert "%" not in res["command"] and f"--deselect {PCT} " in res["command"]
    text = "\n".join(log)
    assert f"substitute {PCT}[%201]" in text and f"with parametrize base {PCT}" in text
    assert "cmd.exe would expand '%'" in text and "reason: FAILED" in text
    assert text.count(f"deselect {PCT}\n") == 1               # one real deselect line


def test_percent_base_dedupes_against_an_existing_deselect_and_posix_is_untouched():
    run = Script((1, f"FAILED {PCT} - e\nFAILED {PCT}[%1] - e"), (0, "ok"))
    res = mg.find_green_command(run, Path("."), {}, [], windows=True)
    assert res["deselects"] == [PCT]
    run = Script((1, f"FAILED {PCT}[%1] - e"), (0, "ok"))
    res = mg.find_green_command(run, Path("."), {}, [], windows=False)
    assert res["deselects"] == [PCT + "[%1]"]


def test_percent_in_base_still_refuses_with_note_and_no_score(tmp_path, monkeypatch):
    monkeypatch.setattr(analyze, "_build_sandbox", _fake_sandbox(tmp_path))
    monkeypatch.setattr(analyze, "_invoke_mutate", lambda *a: pytest.fail("no mutate"))
    run = Script((1, "FAILED tests/t%x.py::a[1] - e"), (0, "ok"))
    res = mg.run_mutation_green(tmp_path, repo=tmp_path, clsdd_repo=tmp_path, python=Path("py"),
                                tmp_root=tmp_path / "w", pytest_runner=run, windows=True)
    assert res["total"] is None and "refused" in res["notes"]


# ------------------------------------------------------------------ args file (long commands)

def _many(n):
    return [f"tests/integration/adversarial/SPEC-001/test_adv.py::test_case_{i}[a b]" for i in range(n)]


def test_below_threshold_command_is_unchanged_and_no_file(tmp_path):
    des = _many(3)
    assert not mg.uses_args_file(des, [], windows=True)
    cmd = mg.test_command(des, ["tests/z.py"], windows=True, copy=tmp_path)
    assert cmd == mg.command_string(des, ["tests/z.py"], mg.FINAL_FLAGS, True)
    assert "@" not in cmd and '--deselect "tests/integration' in cmd
    assert not (tmp_path / mg.ARGS_FILE).exists()


def test_above_threshold_switches_to_args_file_with_one_argument_per_line(tmp_path):
    des = _many(120)
    assert len(mg._inline_command(des, [], mg.FINAL_FLAGS, True)) > mg.MAX_CMD_CHARS
    cmd = mg.test_command(des, ["tests/my dir/z.py"], windows=True, copy=tmp_path)
    assert cmd == "python -m pytest tests @mutation-green-args.txt -x -q"
    lines = (tmp_path / mg.ARGS_FILE).read_text(encoding="utf-8").split("\n")
    assert lines[-1] == ""
    lines = lines[:-1]
    assert lines[:4] == ["--deselect", des[0], "--deselect", des[1]]
    assert "tests/my dir/z.py" in lines and lines[-2:] == ["--ignore", "tests/my dir/z.py"]
    assert len(lines) == 2 * 121 and not any(l.startswith(("'", '"')) for l in lines)


def test_probe_collect_and_written_command_use_the_same_file(tmp_path):
    seen = []

    def run(copy, env, cmd):
        seen.append((cmd, (copy / mg.ARGS_FILE).read_text(encoding="utf-8")
                     if (copy / mg.ARGS_FILE).exists() else None))
        if "--collect-only" in cmd:
            return 0, "tests/t.py::a" + NL + "1 tests collected"
        return (1, "".join(f"FAILED {d} - x" + "\n" for d in _many(120))) if len(seen) == 1 else (0, "ok")

    log = []
    res = mg.find_green_command(run, tmp_path, {}, log, windows=True)
    assert res["green"] and res["args_file"] and len(res["deselects"]) == 120
    n, _ = mg.count_collected(run, tmp_path, {}, res["deselects"], res["ignores"], True, )
    cmds = [c for c, _ in seen]
    assert cmds[0] == "python -m pytest tests -q -p no:cacheprovider -rfE"      # nothing yet: inline
    assert cmds[1] == "python -m pytest tests @mutation-green-args.txt -q -p no:cacheprovider -rfE"
    assert cmds[2] == ("python -m pytest tests @mutation-green-args.txt --collect-only -q "
                       "-p no:cacheprovider")
    assert res["command"] == "python -m pytest tests @mutation-green-args.txt -x -q"
    assert seen[1][1] == seen[2][1] == (tmp_path / mg.ARGS_FILE).read_text(encoding="utf-8")
    assert "(args file)" in "".join(log)


def test_args_file_form_keeps_percent_refusal(tmp_path):
    des = _many(120) + ["tests/t.py::a%x"]
    with pytest.raises(ValueError):
        mg.command_string(des, [], mg.FINAL_FLAGS, True, tmp_path)


def test_too_long_red_result_is_noted():
    run = Script((1, "The command line is too long."))
    res = mg.find_green_command(run, Path("."), {}, [])
    assert not res["green"] and "too long" in res["note"]
