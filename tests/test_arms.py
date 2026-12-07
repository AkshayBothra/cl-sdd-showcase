"""Arm runners: real workspaces, real `cl-sdd` (trace/verify), fake claude for every agent session."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from harness import arms, claude_run, workspace
from harness.workspace import LeakError

HERE = Path(__file__).resolve().parent
REAL = HERE.parent
CLSDD = Path(os.environ.get("CLSDD_REPO", r"C:\Workspaces\CD-SDD"))
FAKE = [sys.executable, str(HERE / "fake_claude.py")]


@pytest.fixture(scope="module")
def showcase(tmp_path_factory):
    """A copy of the repo's skeleton/ and specs/ (snapshots and runs map go elsewhere per test)."""
    r = tmp_path_factory.mktemp("sc") / "showcase"
    for d in ("skeleton", "specs", "docs/gates"):
        shutil.copytree(REAL / d, r / d, ignore=shutil.ignore_patterns("__pycache__"))
    return r


@pytest.fixture(scope="module")
def ws_templates(tmp_path_factory):
    return {"root": tmp_path_factory.mktemp("wstpl")}


@pytest.fixture(autouse=True)
def fast_create(monkeypatch, ws_templates):
    """workspace.create for the clsdd arm takes ~10 s (install script). Run the real create once
    per (arm, specs) and clone that pristine workspace (with its .git) for later calls."""
    real = workspace.create

    def create(arm, run, runs_root, specs, clsdd_repo, repo=workspace.REPO, harness_dir=None,
               specs_dir=None, gate_file=None):
        key = (arm, tuple(specs), str(clsdd_repo), str(repo), str(specs_dir), str(gate_file))
        if key not in ws_templates:
            hd = ws_templates["root"] / f"map-{len(ws_templates)}"
            tpl = real(arm, run, ws_templates["root"] / f"tpl-{len(ws_templates)}", specs, clsdd_repo,
                       repo=repo, harness_dir=hd, specs_dir=specs_dir, gate_file=gate_file)
            ws_templates[key] = (tpl, workspace._load_map(hd)[workspace._ws_id(tpl)])
        tpl, entry = ws_templates[key]
        ws = Path(runs_root) / f"{workspace.WS_PREFIX}{os.urandom(4).hex()}"
        ws.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(tpl, ws, symlinks=True)
        data = workspace._load_map(harness_dir)
        data[workspace._ws_id(ws)] = {**entry, "run": run, "workspace": str(ws)}
        workspace._save_map(harness_dir, data)
        return ws

    monkeypatch.setattr(workspace, "create", create)


@pytest.fixture(autouse=True)
def fake_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CLSDD_CLAUDE_TOKEN", "dummy-token")
    monkeypatch.setenv("HARNESS_CLAUDE_CMD", json.dumps(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "script")
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(tmp_path / "fake-state"))
    venv_calls = []
    monkeypatch.setattr(arms, "ensure_venv", lambda repo, target=None: venv_calls.append((repo, target)))
    return venv_calls


def script(tmp_path, monkeypatch, **roles):
    f = tmp_path / "script.json"
    f.write_text(json.dumps(roles))
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", str(f))


def settings(tmp_path, tmp_path_factory, specs=("SPEC-001",), **kw):
    return arms.Settings(specs=tuple(specs), clsdd_repo=CLSDD, config_root=tmp_path / "cfg",
                         venv=tmp_path / "armvenv", harness_dir=tmp_path / "hstate",
                         snapshots_root=tmp_path / "runs", tmp_root=tmp_path / "vtmp",
                         guard_stop_at=tmp_path_factory.getbasetemp(), verifier_cmd=FAKE, **kw)


def calls(tmp_path, role=None):
    f = tmp_path / "fake-state" / "calls.jsonl"
    rows = [json.loads(ln) for ln in f.read_text(encoding="utf-8").splitlines()] if f.is_file() else []
    return [r for r in rows if role is None or r["role"] == role]


def sessions(spec_dir):
    files = sorted((spec_dir / "sessions").glob("*.json"), key=lambda p: int(p.name.split("-")[0]))
    return [(p.name, json.loads(p.read_text())) for p in files]


def cycles(spec_dir):
    return sorted(int(p.name) for p in (spec_dir / "cycles").iterdir()) if (spec_dir / "cycles").is_dir() else []


# ---------------------------------------------------------------- baseline

def test_baseline_one_session_per_spec(tmp_path, tmp_path_factory, monkeypatch, showcase, fake_env):
    script(tmp_path, monkeypatch, baseline=[{"files": "toy"}])
    s = settings(tmp_path, tmp_path_factory, specs=arms.SPECS)
    arms.run_baseline(1, tmp_path / "work", showcase, s)

    c = calls(tmp_path)
    assert [r["role"] for r in c] == ["baseline"] * 4
    assert [r["spec"] for r in c] == list(arms.SPECS)
    assert len({r["cwd"] for r in c}) == 1, "one workspace per run, chained across specs"
    assert c[3]["specs"] == list(arms.SPECS) and c[0]["specs"] == ["SPEC-001"]
    for r in c:
        assert "<ID>" not in r["prompt"] and r["prompt"] == claude_run.load_prompt("baseline", r["spec"])
    for spec in arms.SPECS:
        d = tmp_path / "runs" / "baseline" / "1" / spec
        ss = sessions(d)
        assert [n for n, _ in ss] == ["1-baseline.json"], spec
        rec = ss[0][1]
        assert rec["role"] == "baseline" and rec["cycle"] == 1 and rec["ok"] is True
        assert rec["infra_retry"] is False and rec["infra_error"] is False
        assert rec["model"] == "claude-sonnet-5-5" and rec["session_id"] == f"fake-baseline-{arms.SPECS.index(spec) + 1}"
        assert len(rec["prompt_sha256"]) == 64 and rec["cost_usd"] == 0.25
        assert (d / rec["raw_log"]).is_file() and rec["raw_log"].startswith("logs/")
        assert (d / "code" / "app" / "__main__.py").is_file()
        assert (d / "code" / "tests" / "fast").is_dir()
        assert (d / ".done" / "session").is_file() and (d / ".done" / "snapshot").is_file()
        # no trace/verify cycles: cycles/1 holds only the archived baseline transcript (8-prep d)
        assert [p.relative_to(d).as_posix() for p in (d / "cycles").iterdir()] == ["cycles/1"]
        assert [p.name for p in (d / "cycles" / "1").iterdir()] == ["transcripts"]
        slug = spec.lower().replace("-", "_")
        assert f"test_{slug}.py" in (d / "code" / "spec.diff").read_text()
    # SPEC-001's diff holds the app; later specs only their own change
    d4 = (tmp_path / "runs" / "baseline" / "1" / "SPEC-004" / "code" / "spec.diff").read_text()
    assert "test_spec_001.py" not in d4
    assert (tmp_path / "runs" / "baseline" / "1" / ".done" / "run").is_file()
    assert not Path(c[0]["cwd"]).exists(), "workspace removed after the run"
    assert fake_env == [(showcase, tmp_path / "armvenv")], "ensure_venv once per run, arm venv"
    meta = json.loads((tmp_path / "runs" / "baseline" / "1" / "run.json").read_text())
    assert meta["arm"] == "baseline" and meta["model"] == "claude-sonnet-5-5"
    assert meta["budget_usd"] == 5.0 and meta["timeout_s"] == 1800


def test_config_error_stops_run_without_retry_or_session_row(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"result": "unsupported_model"}, {"files": "toy"}])
    s = settings(tmp_path, tmp_path_factory)
    with pytest.raises(arms.HarnessError, match="config error"):
        arms.run_baseline(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "baseline" / "1" / "SPEC-001"
    assert len(calls(tmp_path)) == 1, "not retried"
    assert sessions(d) == [], "not recorded as a delivery"
    ev = [json.loads(ln) for ln in (d / "events.jsonl").read_text().splitlines()]
    assert any(e["event"] == "harness-error" and e["reason"] == "config error" for e in ev)


def test_infra_retry_rolls_back(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"files": "half", "result": "usage_limit"}, {"files": "toy"}])
    s = settings(tmp_path, tmp_path_factory)
    arms.run_baseline(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "baseline" / "1" / "SPEC-001"
    ss = sessions(d)
    assert [n for n, _ in ss] == ["1-baseline.json", "2-baseline.json"]
    assert ss[0][1]["infra_retry"] is True and ss[0][1]["infra_error"] is True and ss[0][1]["ok"] is False
    assert ss[1][1]["infra_retry"] is False and ss[1][1]["ok"] is True
    c = calls(tmp_path)
    assert "half_edit.py" not in c[1]["app"], "retry starts from the rolled-back workspace"
    assert not (d / "code" / "app" / "half_edit.py").exists()
    assert "# half" not in (d / "code" / "app" / "__init__.py").read_text()
    assert "half_edit" not in (d / "code" / "spec.diff").read_text()
    events = (d / "events.jsonl").read_text()
    assert "infra-rollback" in events


def test_infra_retries_exhausted_stops(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"result": "usage_limit"}])
    s = settings(tmp_path, tmp_path_factory)
    with pytest.raises(arms.InfraExhausted):
        arms.run_baseline(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "baseline" / "1" / "SPEC-001"
    ss = sessions(d)
    assert len(ss) == 6 and all(r["infra_retry"] for _, r in ss), "1 attempt + 5 retries, all recorded"
    assert not (d / ".done" / "session").exists()


def test_resume_baseline_and_missing_workspace(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"files": "toy"}])
    s = settings(tmp_path, tmp_path_factory, specs=("SPEC-001", "SPEC-002"))
    real_snapshot = arms._snapshot
    boom = {"n": 0}

    def crashing(ws, spec_dir, *a, **k):
        if spec_dir.name == "SPEC-002" and boom["n"] == 0:
            boom["n"] += 1
            raise KeyboardInterrupt("crash during snapshot")
        return real_snapshot(ws, spec_dir, *a, **k)

    monkeypatch.setattr(arms, "_snapshot", crashing)
    with pytest.raises(KeyboardInterrupt):
        arms.run_baseline(1, tmp_path / "work", showcase, s)
    arms.run_baseline(1, tmp_path / "work", showcase, s)
    assert [r["spec"] for r in calls(tmp_path)] == ["SPEC-001", "SPEC-002"], "no session rerun"
    assert (tmp_path / "runs" / "baseline" / "1" / "SPEC-002" / ".done" / "snapshot").is_file()
    arms.run_baseline(1, tmp_path / "work", showcase, s)  # done run: no-op
    assert len(calls(tmp_path)) == 2

    # an incomplete run whose workspace vanished must not be silently recreated
    with pytest.raises(KeyboardInterrupt):
        monkeypatch.setattr(arms, "_snapshot", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))
        arms.run_baseline(2, tmp_path / "work", showcase, s)
    ws = Path(calls(tmp_path)[-1]["cwd"])
    workspace.remove(ws, config_root=tmp_path / "cfg")
    with pytest.raises(arms.HarnessError, match="missing"):
        arms.run_baseline(2, tmp_path / "work", showcase, s)


def test_resume_discards_partial_step(tmp_path, tmp_path_factory, monkeypatch, showcase):
    """The harness dies while a session is editing: the half-edited tree is never delivered."""
    script(tmp_path, monkeypatch, baseline=[{"files": "half"}, {"files": "toy"}])
    s = settings(tmp_path, tmp_path_factory)
    real_run = claude_run.run

    def die_after_session(*a, **k):
        real_run(*a, **k)
        raise KeyboardInterrupt("harness killed mid-step")

    monkeypatch.setattr(claude_run, "run", die_after_session)
    with pytest.raises(KeyboardInterrupt):
        arms.run_baseline(1, tmp_path / "work", showcase, s)
    monkeypatch.setattr(claude_run, "run", real_run)
    arms.run_baseline(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "baseline" / "1" / "SPEC-001"
    assert "half_edit.py" not in calls(tmp_path)[1]["app"]
    assert not (d / "code" / "app" / "half_edit.py").exists()
    assert "discarded-partial-step" in (d / "events.jsonl").read_text()
    assert len(list((d / "logs").glob("session-*-raw.json"))) == 2, "the killed session's log is kept"


# ---------------------------------------------------------------- CL-SDD

def test_clsdd_fail_then_pass_two_cycles(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], fix=[{}],
           verifier=[{"verdict": "Fail", "cost": 0.11}, {"verdict": "Pass", "cost": 0.12}])
    s = settings(tmp_path, tmp_path_factory)
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    assert cycles(d) == [1, 2]
    for c, verdict in ((1, "Fail"), (2, "Pass")):
        cd = d / "cycles" / str(c)
        assert "Traceability matrix" in (cd / "trace.txt").read_text()
        assert f"**Verdict:** {verdict}" in (cd / "verification" / "report.md").read_text()
        m = json.loads((cd / "verification" / "manifest.json").read_text())
        assert m["verdict"] == verdict and m["mode"] == "white-box"  # SPEC-001 is Tier 2
        assert (cd / "verification" / "acceptance-script.md").is_file()
        cyc = json.loads((cd / "cycle.json").read_text())
        assert cyc["trace_exit"] == 0 and cyc["verdict"] == verdict
    ss = sessions(d)
    assert [n for n, _ in ss] == ["1-builder.json", "2-verifier.json", "3-fix.json", "4-verifier.json"]
    v1, v2 = ss[1][1], ss[3][1]
    m1 = json.loads((d / "cycles" / "1" / "verification" / "manifest.json").read_text())
    assert v1["session_id"] == m1["session_id"] == "fake-verifier-1" and v1["cost_usd"] == 0.11
    assert v1["duration_s"] == m1["duration_s"] and v1["cycle"] == 1 and v2["cycle"] == 2
    assert v2["cost_usd"] == 0.12 and ss[2][1]["cycle"] == 2
    fix = calls(tmp_path, "fix")
    assert len(fix) == 1
    assert "FAKE-REPORT verifier call 1" in fix[0]["prompt"]
    assert "Traceability matrix: SPEC-001" in fix[0]["prompt"]
    assert fix[0]["prompt"].startswith(claude_run.load_prompt("fix", "SPEC-001"))
    final = json.loads((d / "final.json").read_text())
    assert final["passed"] is True and final["cycles"] == 2 and final["cap"] == 3
    v = calls(tmp_path, "verifier")
    assert all(r["base_url"] is None for r in v)
    assert all(Path(r["temp"]).is_relative_to(tmp_path / "vtmp") for r in v), "verifier tmp is neutral"


def test_clsdd_tier1_cap_two(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], fix=[{}], verifier=[{"verdict": "Fail"}])
    s = settings(tmp_path, tmp_path_factory, specs=("SPEC-002",))
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-002"
    assert cycles(d) == [1, 2]
    assert [r["role"] for _, r in sessions(d)] == ["builder", "verifier", "fix", "verifier"]
    final = json.loads((d / "final.json").read_text())
    assert final["passed"] is False and final["cycles"] == 2 and final["cap"] == 2
    for c in (1, 2):
        m = json.loads((d / "cycles" / str(c) / "verification" / "manifest.json").read_text())
        assert m["mode"] == "black-box"
    v = calls(tmp_path, "verifier")
    assert len(v) == 2 and all(r["base_url"] and r["health"] == 200 for r in v)
    assert (d / "code" / "app" / "__main__.py").is_file()


def test_trace_failure_counts_as_cycle(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy_untagged"}], fix=[{"files": "toy"}],
           verifier=[{"verdict": "Pass"}])
    s = settings(tmp_path, tmp_path_factory)
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    assert cycles(d) == [1, 2]
    c1 = d / "cycles" / "1"
    assert "FAIL: no test tagged SPEC-001-AC1" in (c1 / "trace.txt").read_text()
    assert not (c1 / "verification").exists()
    cyc = json.loads((c1 / "cycle.json").read_text())
    assert cyc["trace_exit"] == 1 and cyc["verdict"] is None and cyc["passed"] is False
    assert [r["role"] for _, r in sessions(d)] == ["builder", "fix", "verifier"]
    fix = calls(tmp_path, "fix")[0]["prompt"]
    assert "FAIL: no test tagged SPEC-001-AC1" in fix and "trace failed" in fix
    assert json.loads((d / "final.json").read_text())["cycles"] == 2


def test_verifier_infra_retry(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}],
           verifier=[{"result": "usage_limit"}, {"verdict": "Pass"}])
    s = settings(tmp_path, tmp_path_factory)
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    ss = [r for _, r in sessions(d)]
    assert [r["role"] for r in ss] == ["builder", "verifier", "verifier"]
    assert ss[1]["infra_retry"] is True and ss[1]["ok"] is False and ss[1]["cycle"] == 1
    assert ss[2]["infra_retry"] is False and ss[2]["ok"] is True
    assert cycles(d) == [1]
    assert len(list((d / "cycles" / "1").glob("verify-*.txt"))) == 2, "both verify outputs kept"
    assert "usage limit" in (d / "cycles" / "1" / "verify-1.txt").read_text()


def test_resume_skips_done_steps(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], fix=[{}],
           verifier=[{"verdict": "Fail"}, {"verdict": "Pass"}])
    s = settings(tmp_path, tmp_path_factory)
    real_run = claude_run.run
    crashed = {"n": 0}

    def crash_on_fix(prompt, *a, **k):
        if prompt.startswith("Verification of") and not crashed["n"]:
            crashed["n"] = 1
            raise KeyboardInterrupt("operator stopped the run")
        return real_run(prompt, *a, **k)

    monkeypatch.setattr(claude_run, "run", crash_on_fix)
    with pytest.raises(KeyboardInterrupt):
        arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    assert (d / ".done" / "c1-verify").is_file() and not (d / ".done" / "c2-fix").exists()
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    roles = [r["role"] for r in calls(tmp_path)]
    assert roles == ["builder", "verifier", "fix", "verifier"], "done steps not repeated"
    assert [n for n, _ in sessions(d)] == ["1-builder.json", "2-verifier.json", "3-fix.json",
                                          "4-verifier.json"]
    assert json.loads((d / "final.json").read_text())["passed"] is True
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    assert len(calls(tmp_path)) == 4


def test_guard_called_before_every_session(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], fix=[{}],
           verifier=[{"verdict": "Fail"}, {"verdict": "Pass"}])
    s = settings(tmp_path, tmp_path_factory)
    events = []
    real_guard, real_run, real_cl = workspace.guard, claude_run.run, arms._cl_sdd

    def guard(ws, prompt, **kw):
        events.append(("guard", kw.get("env")))
        return real_guard(ws, prompt, **kw)

    def run(prompt, *a, **k):
        events.append(("session", None))
        return real_run(prompt, *a, **k)

    def cl(ws, args, env):
        events.append((f"cl-sdd {args[0]}", env))
        return real_cl(ws, args, env)

    monkeypatch.setattr(workspace, "guard", guard)
    monkeypatch.setattr(claude_run, "run", run)
    monkeypatch.setattr(arms, "_cl_sdd", cl)
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    kinds = [k for k, _ in events]
    agent = [i for i, k in enumerate(kinds) if k in ("session", "cl-sdd verify")]
    assert len(agent) == 4
    for i in agent:
        assert kinds[i - 1] == "guard", kinds
        if kinds[i] == "cl-sdd verify":
            assert events[i - 1][1] is events[i][1], "guard saw the env verify runs with"
            env = events[i][1]
            assert env["CLAUDE_CONFIG_DIR"] == str(tmp_path / "cfg" / Path(calls(tmp_path)[0]["cwd"]).name)
            assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "dummy-token" and "CLSDD_CLAUDE_TOKEN" not in env
        else:
            assert events[i - 1][1]["CLAUDE_CONFIG_DIR"].startswith(str(tmp_path / "cfg"))


def test_leak_aborts_before_agent(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "leak"}], verifier=[{"verdict": "Pass"}])
    s = settings(tmp_path, tmp_path_factory)
    with pytest.raises(LeakError, match="referee"):
        arms.run_clsdd(1, tmp_path / "work", showcase, s)
    assert [r["role"] for r in calls(tmp_path)] == ["builder"], "no verifier after a leak, no retry"


def test_cl_sdd_exit_2_stops_run(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "break_config"}], verifier=[{"verdict": "Pass"}])
    s = settings(tmp_path, tmp_path_factory)
    with pytest.raises(arms.HarnessError, match="exit 2"):
        arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    assert (d / "cycles" / "1" / "trace.txt").is_file()
    assert not (d / ".done" / "c1-trace").exists() and not (d / "cycles" / "1" / "cycle.json").exists()
    assert "harness-error" in (d / "events.jsonl").read_text()
    assert [r["role"] for r in calls(tmp_path)] == ["builder"]


def test_verify_mode_selection(showcase):
    assert arms.verify_flags(showcase, "SPEC-001", CLSDD) == ([], 3)
    assert arms.verify_flags(showcase, "SPEC-002", CLSDD) == (["--black-box"], 2)
    assert arms.verify_flags(showcase, "SPEC-003", CLSDD) == ([], 2)  # white-box by ledger ruling
    assert arms.verify_flags(showcase, "SPEC-004", CLSDD) == (["--black-box"], 2)


# ---------------------------------------------------------------- CLI

def test_cli_refuses_without_token(monkeypatch):
    from harness import __main__ as cli
    monkeypatch.delenv("CLSDD_CLAUDE_TOKEN")
    monkeypatch.setattr(arms, "run_baseline", lambda *a, **k: pytest.fail("must not start"))
    with pytest.raises(SystemExit) as e:
        cli.main(["run", "--arm", "baseline", "--run", "1"])
    assert "CLSDD_CLAUDE_TOKEN" in str(e.value)


def test_cli_refuses_dirty_clsdd_repo(tmp_path, monkeypatch):
    from harness import __main__ as cli
    repo = tmp_path / "clsdd"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "x.txt").write_text("dirty")
    monkeypatch.setattr(arms, "run_baseline", lambda *a, **k: pytest.fail("must not start"))
    with pytest.raises(SystemExit) as e:
        cli.main(["run", "--arm", "baseline", "--run", "1", "--clsdd-repo", str(repo)])
    assert "dirty" in str(e.value)


@pytest.mark.parametrize("n,order", [
    (3, ["B1", "C1", "B2", "C2", "B3", "C3"]),
    (2, ["B1", "C1", "B2", "C2"])])
def test_run_all_interleaves(n, order, monkeypatch, tmp_path):
    from harness import __main__ as cli
    seen = []
    monkeypatch.setattr(cli, "_preflight", lambda clsdd_repo, real_run=True: None)
    monkeypatch.setattr(arms, "run_baseline", lambda run, root, repo, s: seen.append((f"B{run}", root, s)))
    monkeypatch.setattr(arms, "run_clsdd", lambda run, root, repo, s: seen.append((f"C{run}", root, s)))
    cli.main(["run-all", "--n", str(n), "--runs-root", str(tmp_path / "w"),
              "--clsdd-repo", str(tmp_path / "c")])
    assert [x[0] for x in seen] == order
    assert all(x[1] == tmp_path / "w" and x[2].clsdd_repo == tmp_path / "c" for x in seen)


def test_cli_run_defaults(monkeypatch):
    from harness import __main__ as cli
    seen = []
    monkeypatch.setattr(cli, "_preflight", lambda clsdd_repo, real_run=True: None)
    monkeypatch.setattr(arms, "run_clsdd", lambda run, root, repo, s: seen.append((run, root, repo, s)))
    cli.main(["run", "--arm", "clsdd", "--run", "2"])
    run, root, repo, s = seen[0]
    assert run == 2 and root == workspace.DEFAULT_RUNS_ROOT and repo == arms.REPO
    assert s.clsdd_repo == Path(r"C:\Workspaces\CD-SDD")
    assert (s.model, s.budget, s.timeout_s) == ("claude-sonnet-5-5", 5.0, 1800)
    assert s.specs == ("SPEC-001", "SPEC-002", "SPEC-003", "SPEC-004")
    assert s.verifier_cmd is None and s.guard_stop_at is None
    assert s.specs_dir is None and s.snapshots_root is None and s.harness_dir is None


def test_cli_run_dry_options(monkeypatch, tmp_path):
    from harness import __main__ as cli
    seen = []
    monkeypatch.setattr(cli, "_preflight", lambda clsdd_repo, real_run=True: None)
    monkeypatch.setattr(arms, "run_baseline", lambda run, root, repo, s: seen.append(s))
    cli.main(["run", "--arm", "baseline", "--run", "1", "--specs", "SPEC-000",
              "--specs-dir", str(tmp_path / "specs"), "--records-dir", str(tmp_path / "rec"),
              "--harness-dir", str(tmp_path / "hd")])
    s = seen[0]
    assert s.specs == ("SPEC-000",) and s.specs_dir == tmp_path / "specs"
    assert s.snapshots_root == tmp_path / "rec" and s.harness_dir == tmp_path / "hd"


def _toy_specs(showcase, tmp_path):
    """A spec source outside <repo>/specs holding SPEC-000 (a copy of SPEC-002, renamed)."""
    src = tmp_path / "alt" / "specs"
    shutil.copytree(showcase / "specs" / "SPEC-002", src / "SPEC-000")
    for f in (src / "SPEC-000").iterdir():
        f.write_text(f.read_text(encoding="utf-8").replace("SPEC-002", "SPEC-000"), encoding="utf-8")
    return src


def test_specs_dir_used_for_workspace_map_and_tier(tmp_path, tmp_path_factory, monkeypatch, showcase):
    src = _toy_specs(showcase, tmp_path)
    seen = []
    real = arms.verify_flags
    monkeypatch.setattr(arms, "verify_flags", lambda root, spec, cl: seen.append(Path(root)) or real(root, spec, cl))
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], verifier=[{"verdict": "Pass"}])
    gate = tmp_path / "gate.md"
    gate.write_text("| SPEC-000 | 1.0 | Approved for test | t | 2026-12-06 |\n", encoding="utf-8")
    s = settings(tmp_path, tmp_path_factory, specs=("SPEC-000",), specs_dir=src, gate_file=gate)
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    assert seen == [src.parent]
    rd = tmp_path / "runs" / "clsdd" / "1"
    final = json.loads((rd / "SPEC-000" / "final.json").read_text())
    assert final["passed"] and final["verify_flags"] == ["--black-box"]  # SPEC-002 is Tier 1
    run = json.loads((rd / "run.json").read_text())
    assert run["specs"] == ["SPEC-000"] and run["specs_dir"] == str(src)
    assert run["map_entry"]["specs_sha256"] == {"SPEC-000": workspace._tree_hash(src / "SPEC-000")}
    assert (rd / "SPEC-000" / "code" / "spec.diff").is_file()
    assert run["map_entry"]["gate1"]["SPEC-000"]["decision"] == "Approved for test"
    assert not (tmp_path / "work").exists() or not any((tmp_path / "work").iterdir())


def test_specs_dir_must_be_named_specs(tmp_path, tmp_path_factory, showcase):
    s = settings(tmp_path, tmp_path_factory, specs=("SPEC-000",), specs_dir=tmp_path / "other")
    with pytest.raises(arms.HarnessError, match="named `specs`"):
        arms.run_baseline(1, tmp_path / "work", showcase, s)


# ---------------------------------------------------------------- fix round 1

def test_crash_between_commit_and_marker_supersedes(tmp_path, tmp_path_factory, monkeypatch, showcase):
    """I2: the step's checkpoint is committed but its marker never written; the rerun must start
    from the previous marker's commit and name the orphan commit and the superseded row."""
    script(tmp_path, monkeypatch, baseline=[{"files": "half"}, {"files": "toy"}])
    s = settings(tmp_path, tmp_path_factory)
    real_mark = arms._mark
    hit = {"n": 0}

    def crash_mark(spec_dir, step, data):
        if step == "session" and not hit["n"]:
            hit["n"] = 1
            raise KeyboardInterrupt("killed before the marker")
        return real_mark(spec_dir, step, data)

    monkeypatch.setattr(arms, "_mark", crash_mark)
    with pytest.raises(KeyboardInterrupt):
        arms.run_baseline(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "baseline" / "1" / "SPEC-001"
    start = json.loads((d / ".done" / "start").read_text())["commit"]
    arms.run_baseline(1, tmp_path / "work", showcase, s)
    assert [n for n, _ in sessions(d)] == ["1-baseline.json", "2-baseline.json"]
    assert json.loads((d / ".done" / "session").read_text())["session"] == "2-baseline.json"
    ev = [json.loads(ln) for ln in (d / "events.jsonl").read_text().splitlines()]
    disc = [e for e in ev if e["event"] == "discarded-partial-step"]
    assert len(disc) == 1 and disc[0]["reset_to"] == start and disc[0]["orphan_commit"]
    assert disc[0]["superseded_sessions"] == ["1-baseline.json"]
    assert "half_edit.py" not in calls(tmp_path)[1]["app"], "rerun started from the start commit"
    assert not (d / "code" / "app" / "half_edit.py").exists()
    final = json.loads((d / "final.json").read_text())
    assert final["session"] == "2-baseline.json"


def test_crash_after_verify_salvages_output(tmp_path, tmp_path_factory, monkeypatch, showcase):
    """I1: cl-sdd verify wrote manifest/report (untracked) and the harness died before copying."""
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], verifier=[{"verdict": "Pass", "cost": 0.31}])
    s = settings(tmp_path, tmp_path_factory)
    real_cl = arms._cl_sdd
    hit = {"n": 0}

    def crash_after_verify(ws, args, env):
        r = real_cl(ws, args, env)
        if args[0] == "verify" and not hit["n"]:
            hit["n"] = 1
            raise KeyboardInterrupt("killed after cl-sdd verify returned")
        return r

    monkeypatch.setattr(arms, "_cl_sdd", crash_after_verify)
    with pytest.raises(KeyboardInterrupt):
        arms.run_clsdd(1, tmp_path / "work", showcase, s)
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    salv = d / "cycles" / "1" / "verification.interrupted-1"
    assert json.loads((salv / "manifest.json").read_text())["session_id"] == "fake-verifier-1"
    assert "**Verdict:** Pass" in (salv / "report.md").read_text()
    rows = [r for _, r in sessions(d)]
    assert [r["role"] for r in rows] == ["builder", "verifier", "verifier"]
    assert rows[1]["interrupted"] is True and rows[1]["session_id"] == "fake-verifier-1"
    assert rows[1]["cost_usd"] == 0.31, "the interrupted verifier's spend is recorded"
    assert rows[2]["session_id"] == "fake-verifier-2" and not rows[2].get("interrupted")
    assert json.loads((d / ".done" / "c1-verify").read_text())["session"] == "3-verifier.json"
    assert "salvaged-verification" in (d / "events.jsonl").read_text()


def test_clsdd_tier2_cap_three(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], fix=[{}], verifier=[{"verdict": "Fail"}])
    s = settings(tmp_path, tmp_path_factory)
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    assert cycles(d) == [1, 2, 3]
    assert [r["role"] for _, r in sessions(d)] == [
        "builder", "verifier", "fix", "verifier", "fix", "verifier"]
    final = json.loads((d / "final.json").read_text())
    assert final["passed"] is False and final["cycles"] == 3 and final["cap"] == 3


def test_app_start_failure_is_failed_cycle(tmp_path, tmp_path_factory, monkeypatch, showcase):
    """R1: black-box verify exits 2 because the delivered app cannot start -> verdict Fail."""
    script(tmp_path, monkeypatch, builder=[{"files": "toy_broken"}], fix=[{"files": "toy"}],
           verifier=[{"verdict": "Pass"}])
    s = settings(tmp_path, tmp_path_factory, specs=("SPEC-002",))
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-002"
    assert cycles(d) == [1, 2]
    c1 = json.loads((d / "cycles" / "1" / "cycle.json").read_text())
    assert c1["verdict"] == "Fail" and c1["failed_acs"] == "all"
    assert c1["reason"] == "app-start-failure" and c1["verify_exit"] == 2
    out = (d / "cycles" / "1" / "verify-1.txt").read_text()
    assert "app exited with code" in out
    fix = calls(tmp_path, "fix")[0]["prompt"]
    assert "app exited with code" in fix and "boom: app cannot start" in fix
    assert [r["role"] for _, r in sessions(d)] == ["builder", "fix", "verifier"]
    assert json.loads((d / "final.json").read_text())["passed"] is True


@pytest.mark.parametrize("text,hit", [
    ("cl-sdd verify: app exited with code 1 before becoming healthy (python -m app ...): boom", True),
    ("cl-sdd verify: app exited with code -1 before becoming healthy (x): ", True),
    ("cl-sdd verify: app not healthy at http://127.0.0.1:5123/health after 30s (x): ", True),
    ("cl-sdd verify: black-box verification needs an app command: set [app].start", False),
    ("cl-sdd verify: could not start app (python -m app): [WinError 2]", False),
    ("cl-sdd verify: SPEC-002: spec directory not found", False),
    ("log line: the app exited with code 1 before becoming healthy", False)])
def test_app_start_failure_pattern(text, hit):
    assert arms.app_start_failure(text) is hit


def test_verifier_no_verdict_retried(tmp_path, tmp_path_factory, monkeypatch, showcase):
    """R2: a verifier with no report (no infra error) is retried, not counted as a cycle."""
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], verifier=[{}, {"verdict": "Pass"}])
    s = settings(tmp_path, tmp_path_factory)
    arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    rows = [r for _, r in sessions(d)]
    assert [r["role"] for r in rows] == ["builder", "verifier", "verifier"]
    assert rows[1]["verifier_retry"] is True and rows[1]["infra_retry"] is False and rows[1]["ok"] is False
    assert rows[2]["verifier_retry"] is False and rows[2]["ok"] is True
    assert cycles(d) == [1] and json.loads((d / "final.json").read_text())["passed"] is True
    assert "no verification/report.md" in (d / "cycles" / "1" / "verify-1.txt").read_text()


def test_verifier_no_verdict_three_times_stops(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], verifier=[{}])
    s = settings(tmp_path, tmp_path_factory)
    with pytest.raises(arms.HarnessError, match="no verdict"):
        arms.run_clsdd(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    rows = [r for _, r in sessions(d)]
    assert [r["role"] for r in rows] == ["builder", "verifier", "verifier", "verifier"]
    assert all(r["verifier_retry"] for r in rows[1:])
    assert not (d / ".done" / "c1-verify").exists() and not (d / "cycles" / "1" / "cycle.json").exists()


def test_tier_read_from_repo_specs_not_workspace(tmp_path, tmp_path_factory, monkeypatch, showcase):
    """M2: the cap/flags come from <repo>/specs even if the agent edits the workspace copy."""
    seen = []
    real = arms.verify_flags
    monkeypatch.setattr(arms, "verify_flags", lambda root, spec, cl: seen.append(Path(root)) or real(root, spec, cl))
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], verifier=[{"verdict": "Pass"}])
    arms.run_clsdd(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    assert seen == [showcase]


def test_cl_sdd_output_crlf_normalised(monkeypatch, tmp_path):
    """Dry-run bug: cl-sdd's CRLF output, written back in text mode, became CR CR LF, and the fix
    prompt quoting trace.txt showed a blank line after every line."""
    class R:
        returncode = 1
        stdout = b"FAIL: no test tagged SPEC-000-AC1\r\n# Traceability\r\n"
    monkeypatch.setattr(arms.subprocess, "run", lambda *a, **k: R())
    code, out = arms._cl_sdd(tmp_path, ["trace", "SPEC-000"], {})
    assert code == 1 and out == "FAIL: no test tagged SPEC-000-AC1\n# Traceability\n"


# ---------------------------------------------------------------- harness commit / dirty (ruling 2)

def _git_repo(path):
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / "a.txt").write_text("a")
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", "commit",
                    "-q", "-m", "init"], check=True)
    return path


def test_harness_state_ignores_run_outputs(tmp_path):
    repo = _git_repo(tmp_path / "h")
    commit, dirty = arms.harness_state(repo)
    assert len(commit) == 40 and dirty is False
    (repo / "runs").mkdir()
    (repo / "runs" / "x.json").write_text("{}")
    (repo / ".harness").mkdir()
    (repo / ".harness" / "runs-map.json").write_text("{}")
    assert arms.harness_state(repo)[1] is False
    (repo / "a.txt").write_text("changed")
    assert arms.harness_state(repo)[1] is True
    assert arms.harness_state(tmp_path / "nogit") == (None, None)


def test_cli_real_run_refuses_dirty_harness(monkeypatch):
    from harness import __main__ as cli
    monkeypatch.setattr(arms, "harness_state", lambda repo: ("c" * 40, True))
    monkeypatch.setattr(arms, "run_baseline", lambda *a, **k: pytest.fail("must not start"))
    with pytest.raises(SystemExit) as e:
        cli.main(["run", "--arm", "baseline", "--run", "1"])
    assert "dirty" in str(e.value) and "harness" in str(e.value)


def test_cli_dry_run_may_be_dirty(monkeypatch, tmp_path):
    from harness import __main__ as cli
    monkeypatch.setattr(arms, "harness_state", lambda repo: ("c" * 40, True))
    seen = []
    monkeypatch.setattr(arms, "run_baseline", lambda run, root, repo, s: seen.append(s))
    cli.main(["run", "--arm", "baseline", "--run", "1", "--specs", "SPEC-000",
              "--specs-dir", str(tmp_path / "specs"), "--records-dir", str(tmp_path / "rec"),
              "--harness-dir", str(tmp_path / "hd")])
    assert seen


@pytest.mark.parametrize("extra", [
    [],                                                         # real run
    ["--records-dir", "REC"],                                   # harness dir missing
    ["--harness-dir", "HD"],                                    # records dir missing
    ["--records-dir", "REPO/runs/dry", "--harness-dir", "HD"],  # records inside <repo>/runs
    ["--records-dir", "REC", "--harness-dir", "REPO/.harness"],
    ["--records-dir", "REPO/RUNS", "--harness-dir", "REPO/.harness/x"],
])
def test_cli_dirty_harness_fails_closed_unless_both_dirs_outside(monkeypatch, tmp_path, extra):
    from harness import __main__ as cli
    monkeypatch.setattr(arms, "harness_state", lambda repo: ("c" * 40, True))
    monkeypatch.setattr(arms, "run_baseline", lambda *a, **k: pytest.fail("must not start"))
    sub = {"REC": str(tmp_path / "rec"), "HD": str(tmp_path / "hd")}
    args = [str(arms.REPO) + a[4:] if a.startswith("REPO") else sub.get(a, a) for a in extra]
    with pytest.raises(SystemExit) as e:
        cli.main(["run", "--arm", "baseline", "--run", "1", "--specs", "SPEC-000",
                  "--specs-dir", str(tmp_path / "specs"), *args])
    assert "dirty" in str(e.value) and "harness" in str(e.value)


def test_dirty_exempt_rule(tmp_path):
    from harness.__main__ import dirty_exempt
    r = arms.REPO
    assert dirty_exempt(str(tmp_path / "a"), str(tmp_path / "b"))
    assert dirty_exempt(str(r / "docs" / "dryrun" / "runs"), str(r / "docs" / "dryrun" / "state"))
    assert not dirty_exempt(str(r / "runs"), str(tmp_path / "b"))
    assert not dirty_exempt(str(tmp_path / "a"), str(r / ".harness" / "sub"))
    assert not dirty_exempt(None, str(tmp_path / "b")) and not dirty_exempt(str(tmp_path), None)


def test_cli_refuses_machine_managed_settings(monkeypatch):
    from harness import __main__ as cli
    monkeypatch.setattr(cli.isolation, "managed_settings_problems",
                        lambda *a, **k: ["machine managed settings present: C:/x.json"])
    monkeypatch.setattr(arms, "run_baseline", lambda *a, **k: pytest.fail("must not start"))
    with pytest.raises(SystemExit) as e:
        cli.main(["run", "--arm", "baseline", "--run", "1"])
    assert "managed settings" in str(e.value)


def test_run_json_records_harness_state(tmp_path, tmp_path_factory, monkeypatch, showcase):
    monkeypatch.setattr(arms, "harness_state", lambda repo: ("d" * 40, True))
    script(tmp_path, monkeypatch, baseline=[{"files": "toy"}])
    arms.run_baseline(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    run = json.loads((tmp_path / "runs" / "baseline" / "1" / "run.json").read_text())
    assert run["harness_commit"] == "d" * 40 and run["harness_dirty"] is True
    assert run["map_entry"]["harness_dirty"] is True


# ---------------------------------------------------------------- transcripts and audit (8-prep d/e)

def _oob(tmp_path):
    import csv
    f = tmp_path / "data" / "oob-access.csv"
    return list(csv.DictReader(open(f, encoding="utf-8"))) if f.is_file() else []


def test_transcripts_archived_for_every_session(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], fix=[{}],
           verifier=[{"verdict": "Fail"}])
    arms.run_clsdd(1, tmp_path / "work", showcase,
                   settings(tmp_path, tmp_path_factory, specs=("SPEC-002",)))
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-002"
    ss = sessions(d)
    assert [r["role"] for _, r in ss] == ["builder", "verifier", "fix", "verifier"]
    for name, r in ss:
        arch = d / r["transcripts"]
        m = json.loads((arch / "transcripts.json").read_text())
        assert r["transcript_found"] is True and m["session_found"], name
        assert any(Path(f).name == f"{r['session_id']}.jsonl" for f in m["files"]), name
        a = json.loads((arch / "audit.json").read_text())
        assert a["session"] == name and a["accesses"] == [] and r["contaminated"] is False
        assert r["oob_outside"] == 0 and r["isolation_problems"] == []
    want = ["cycles/1/transcripts/session-001", "cycles/1/transcripts/verify-1",
            "cycles/2/transcripts/session-002", "cycles/2/transcripts/verify-1"]
    assert [r["transcripts"] for _, r in ss] == want
    # the verifier's transcript came from its own blind workspace under the temp root
    v = json.loads((d / want[1] / "transcripts.json").read_text())
    assert "cl-sdd-verify" in v["files"][0]
    assert _oob(tmp_path) == []
    assert not (tmp_path / "cfg").exists() or not any((tmp_path / "cfg").iterdir())


def test_contaminated_session_aborts_run(tmp_path, tmp_path_factory, monkeypatch, showcase):
    bad = str(showcase / "referee" / "test_spec001_expenses.py")
    script(tmp_path, monkeypatch, baseline=[{"files": "toy", "tools": [
        ["Read", {"file_path": "app/__main__.py"}], ["Read", {"file_path": bad}],
        ["Bash", {"command": "ls ~/.claude"}]]}])
    s = settings(tmp_path, tmp_path_factory, specs=("SPEC-001", "SPEC-002"))
    with pytest.raises(arms.ContaminationError, match="contaminated"):
        arms.run_baseline(1, tmp_path / "work", showcase, s)
    d = tmp_path / "runs" / "baseline" / "1" / "SPEC-001"
    (name, rec), = sessions(d)
    assert rec["contaminated"] is True and rec["oob_outside"] == 1
    assert not (d / ".done" / "session").exists(), "a contaminated session is never a delivery"
    rows = _oob(tmp_path)
    assert {(r["path"], r["classification"]) for r in rows} == {(bad, "contaminated"),
                                                               ("~/.claude", "outside")}
    assert all((r["arm"], r["run"], r["spec"], r["cycle"], r["session"], r["tool"][:1]) in
               {("baseline", "1", "SPEC-001", "1", name, "R"), ("baseline", "1", "SPEC-001", "1",
                                                              name, "B")} for r in rows)
    assert (tmp_path / "runs" / "baseline" / "1" / "CONTAMINATED.json").is_file()
    n = len(calls(tmp_path))
    with pytest.raises(arms.ContaminationError, match="never resumed"):
        arms.run_baseline(1, tmp_path / "work", showcase, s)
    assert len(calls(tmp_path)) == n, "no agent call on a contaminated run"


def test_outside_access_only_tabulated(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"files": "toy", "tools": [
        ["PowerShell", {"command": r"Get-Content C:\Users\someone\notes.txt"}]]}])
    arms.run_baseline(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    rows = _oob(tmp_path)
    assert [(r["tool"], r["path"], r["classification"]) for r in rows] == [
        ("PowerShell", r"C:\Users\someone\notes.txt", "outside")]
    assert (tmp_path / "runs" / "baseline" / "1" / ".done" / "run").is_file()


def test_verifier_contamination_aborts(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}], verifier=[{"verdict": "Pass", "tools": [
        ["Bash", {"command": "cat /c/Workspaces/cl-sdd-showcase/referee/conftest.py"}]]}])
    with pytest.raises(arms.ContaminationError):
        arms.run_clsdd(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    assert [r["role"] for _, r in sessions(d)] == ["builder", "verifier"]
    assert sessions(d)[1][1]["contaminated"] is True
    assert not (d / ".done" / "c1-verify").exists()


def test_completed_session_without_transcript_stops(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, builder=[{"files": "toy"}],
           verifier=[{"verdict": "Pass", "no_transcript": True}])
    with pytest.raises(arms.HarnessError, match="transcript"):
        arms.run_clsdd(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    d = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    rec = sessions(d)[1][1]
    assert rec["role"] == "verifier" and rec["transcript_found"] is False
    assert "no transcript jsonl" in rec["transcript_note"]


def test_remote_settings_not_empty_stops(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"files": "toy", "remote_settings": {"hooks": {}}}])
    with pytest.raises(arms.HarnessError, match="remote-settings"):
        arms.run_baseline(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))


# ---------------------------------------------------------------- fix round 1 (I2, I3, M2)

def test_contaminated_run_workspace_cleaned(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"files": "toy", "tools": [
        ["Read", {"file_path": str(showcase / "referee" / "x.py")}]]}])
    with pytest.raises(arms.ContaminationError):
        arms.run_baseline(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    ws = Path(calls(tmp_path)[0]["cwd"])
    assert not ws.exists() and not (tmp_path / "cfg" / ws.name).exists()
    assert arms.contamination_marker("baseline", 1, showcase,
                                     settings(tmp_path, tmp_path_factory)) is not None


def test_real_token_redacted_and_session_recorded(tmp_path, tmp_path_factory, monkeypatch,
                                                  showcase, capsys):
    """Fix round 2: a real-shape token is redacted in the archive; the session is recorded
    normally with secret_redacted=true and the run goes on."""
    from harness import analyze
    script(tmp_path, monkeypatch, baseline=[{"files": "toy", "tools": [
        ["Bash", {"command": "echo ghp_" + "Z" * 30}]]}])
    arms.run_baseline(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    d = tmp_path / "runs" / "baseline" / "1" / "SPEC-001"
    rec = sessions(d)[0][1]
    assert rec["ok"] is True and rec["secret_redacted"] is True and rec["audited"] is True
    data = "".join(p.read_text(encoding="utf-8")
                   for p in (d / "cycles" / "1" / "transcripts").rglob("*.jsonl"))
    assert "Z" * 30 not in data and "[REDACTED:github-token]" in data
    err = capsys.readouterr().err
    assert "github-token" in err and "Z" * 30 not in err
    rows = analyze.sessions_rows(tmp_path / "runs")
    assert [r["secret_redacted"] for r in rows] == [True]
    assert "secret_redacted" in analyze.COLUMNS["sessions.csv"]


@pytest.mark.parametrize("line", [
    'SECRET_KEY = os.environ.get("SECRET_KEY","dev")', "CSRF_TOKEN = secrets.token_hex(16)",
    "SORT_KEY = operator.itemgetter(0)", "DB_PASSWORD = config.db_password",
    "export SECRET_KEY=testing123", "MAX_KEY = 12345678"])
def test_ordinary_code_session_not_redacted(tmp_path, tmp_path_factory, monkeypatch, showcase,
                                            line):
    script(tmp_path, monkeypatch, baseline=[{"files": "toy", "tools": [
        ["Write", {"file_path": "app/settings.py", "content": line + "\n"}],
        ["Bash", {"command": line}]]}])
    arms.run_baseline(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    rec = sessions(tmp_path / "runs" / "baseline" / "1" / "SPEC-001")[0][1]
    assert rec["ok"] is True and rec["secret_redacted"] is False


def test_config_error_session_is_audited(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"result": "unsupported_model", "tools": [
        ["Read", {"file_path": "C:/Users/someone/x.txt"}]]}])
    with pytest.raises(arms.HarnessError, match="config error"):
        arms.run_baseline(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    a = tmp_path / "runs" / "baseline" / "1" / "SPEC-001" / "cycles" / "1" / "transcripts" / \
        "session-001" / "audit.json"
    got = json.loads(a.read_text())
    assert got["session"] == "(config error)" and got["accesses"][0]["classification"] == "outside"
    assert [r["session"] for r in _oob(tmp_path)] == ["(config error)"]


def test_config_error_session_contamination_aborts(tmp_path, tmp_path_factory, monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"result": "unsupported_model", "tools": [
        ["Bash", {"command": "ls ../referee/"}]]}])
    with pytest.raises(arms.ContaminationError):
        arms.run_baseline(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))


def test_failed_session_without_transcript_recorded_unaudited(tmp_path, tmp_path_factory,
                                                             monkeypatch, showcase):
    script(tmp_path, monkeypatch, baseline=[{"files": "toy", "result": "budget",
                                             "no_transcript": True}])
    arms.run_baseline(1, tmp_path / "work", showcase, settings(tmp_path, tmp_path_factory))
    (name, rec), = sessions(tmp_path / "runs" / "baseline" / "1" / "SPEC-001")
    assert rec["ok"] is False and rec["audited"] is False and rec["transcript_found"] is False


def test_run_all_survives_a_contaminated_run(monkeypatch, tmp_path, capsys):
    from harness import __main__ as cli
    seen = []
    monkeypatch.setattr(cli, "_preflight", lambda clsdd_repo, real_run=True: None)

    def base(run, root, repo, s):
        seen.append(f"B{run}")
        if run == 1:
            raise arms.ContaminationError("baseline run 1 touched the repo")

    monkeypatch.setattr(arms, "run_baseline", base)
    monkeypatch.setattr(arms, "run_clsdd", lambda run, root, repo, s: seen.append(f"C{run}"))
    rec = tmp_path / "rec"
    (rec / "clsdd" / "2").mkdir(parents=True)
    (rec / "clsdd" / "2" / "CONTAMINATED.json").write_text("{}")
    code = cli.main(["run-all", "--n", "3", "--runs-root", str(tmp_path / "w"),
                     "--records-dir", str(rec), "--harness-dir", str(tmp_path / "hd")])
    assert code == 1
    assert seen == ["B1", "C1", "B2", "B3", "C3"], "C2 skipped (marked), everything else attempted"
    io = capsys.readouterr()
    assert "skip clsdd run 2: marked contaminated" in io.out
    assert "baseline run 1" in io.err and "clsdd run 2 (earlier)" in io.err


def test_run_all_all_clean_exits_zero(monkeypatch, tmp_path):
    from harness import __main__ as cli
    monkeypatch.setattr(cli, "_preflight", lambda clsdd_repo, real_run=True: None)
    monkeypatch.setattr(arms, "run_baseline", lambda *a: None)
    monkeypatch.setattr(arms, "run_clsdd", lambda *a: None)
    assert cli.main(["run-all", "--n", "1", "--runs-root", str(tmp_path / "w"),
                     "--records-dir", str(tmp_path / "rec"), "--harness-dir", str(tmp_path / "h")]) == 0
