import json
import re
import stat
import subprocess
from pathlib import Path

import pytest

from harness import workspace
from harness.workspace import LeakError

CLSDD = Path(r"C:\Workspaces\CD-SDD")


@pytest.fixture
def runs(tmp_path):
    return tmp_path / "runs"


@pytest.fixture(autouse=True)
def hdir(tmp_path, monkeypatch):
    """Keep the runs map out of the real repo's .harness."""
    d = tmp_path / "harness-state"
    monkeypatch.setattr(workspace, "_map_file", lambda h=None, _d=d: _d / "runs-map.json")
    return d


def ws_baseline(runs, specs=("SPEC-001",)):
    return workspace.create("baseline", 1, runs, list(specs), CLSDD)


def guard(ws, prompt="build it", **kw):
    """Guard with ancestor search limited to below pytest's tmp dir."""
    return workspace.guard(ws, prompt, stop_at=kw.pop("stop_at", ws.parent.parent), **kw)


def map_entry(ws):
    return json.loads(workspace._map_file(None).read_text())[ws.name[len("expense-svc-"):]]


def test_baseline_ws_has_no_clsdd(runs):
    ws = ws_baseline(runs, ("SPEC-001", "SPEC-002"))
    assert ws.parent == runs and re.fullmatch(r"expense-svc-[0-9a-f]{8}", ws.name)
    assert (ws / "app" / "__init__.py").is_file() and (ws / "contracts" / "api.md").is_file()
    assert (ws / "specs" / "SPEC-001" / "Appendix-B-Feature-Spec.md").is_file()
    assert (ws / "contracts" / "SPEC-002-delta.md").is_file()
    assert (ws / "specs" / "SPEC-002" / "contract-delta.md").is_file()
    assert not (ws / "SPEC-001-delta.md").exists()
    for f in ws.rglob("*"):
        if ".git" in f.relative_to(ws).parts or not f.is_file():
            continue
        assert "cl-sdd" not in f.name.lower() and "cl_sdd" not in f.name.lower(), f
        assert b"cl-sdd" not in f.read_bytes().lower(), f
    for n in ("CLAUDE.md", "AGENTS.md", "rules", "tools", ".harness-meta.json"):
        assert not (ws / n).exists()
    assert subprocess.run(["git", "-C", str(ws), "status", "--porcelain"],
                          capture_output=True, text=True).stdout == ""
    log = subprocess.run(["git", "-C", str(ws), "log", "--oneline"], capture_output=True, text=True)
    assert len(log.stdout.splitlines()) == 1 and "cl-sdd" not in log.stdout.lower()
    guard(ws)


def test_neutral_names_and_map_outside_workspace(runs, tmp_path):
    ws = ws_baseline(runs)
    for bad in ("clsdd", "baseline", "arm", "showcase", "referee"):
        assert bad not in str(ws).replace(str(tmp_path), "")
    assert not list(runs.glob("*.json")) and not (ws / ".harness-meta.json").exists()
    assert str(workspace._map_file(None)).startswith(str(tmp_path / "harness-state"))
    m = map_entry(ws)
    assert m["arm"] == "baseline" and m["run"] == 1 and m["clsdd_commit"] is None
    assert m["created_at"] and len(m["skeleton_sha256"]) == 64
    assert set(m["specs_sha256"]) == {"SPEC-001"}
    assert workspace.DEFAULT_RUNS_ROOT == Path(r"C:\work")
    workspace.add_spec(ws, "SPEC-002")
    assert set(map_entry(ws)["specs_sha256"]) == {"SPEC-001", "SPEC-002"}
    assert ws_baseline(runs).name != ws.name


def test_remove_deletes_ws_and_config_dir(runs, tmp_path):
    ws = ws_baseline(runs)
    cfg = tmp_path / "cfg" / ws.name
    cfg.mkdir(parents=True)
    (cfg / "settings.json").write_text("{}")
    for f in (ws / ".git").rglob("*"):
        if f.is_file():
            f.chmod(stat.S_IREAD)
    workspace.remove(ws, config_root=tmp_path / "cfg")
    assert not ws.exists() and not cfg.exists()


def test_add_spec_chains_and_commits(runs):
    ws = ws_baseline(runs)
    workspace.add_spec(ws, "SPEC-004")
    assert (ws / "specs" / "SPEC-004" / "Appendix-B-Feature-Spec.md").is_file()
    assert (ws / "contracts" / "SPEC-004-delta.md").is_file()
    out = subprocess.run(["git", "-C", str(ws), "status", "--porcelain"],
                         capture_output=True, text=True).stdout
    assert out == ""


def test_runs_root_with_spaces(tmp_path):
    root = tmp_path / "runs root with spaces"
    ws = workspace.create("baseline", 3, root, ["SPEC-001"], CLSDD)
    assert re.fullmatch(r"expense-svc-[0-9a-f]{8}", ws.name) and (ws / "app").is_dir()


def test_refuses_existing_workspace(runs, monkeypatch):
    monkeypatch.setattr(workspace.secrets, "token_hex", lambda n: "deadbeef")
    ws_baseline(runs)
    with pytest.raises(workspace.WorkspaceError):
        ws_baseline(runs)


def test_clsdd_ws_installed_and_configured(runs):
    ws = workspace.create("clsdd", 1, runs, ["SPEC-001"], CLSDD)
    for n in ("CLAUDE.md", "AGENTS.md", "rules/cl-sdd-rules.md", "tools/cl_sdd/__main__.py",
              "cl-sdd.config.toml"):
        assert (ws / n).exists(), n
    assert not (ws / ".harness-meta.json").exists()
    meta = map_entry(ws)
    head = subprocess.run(["git", "-C", str(CLSDD), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    assert meta["clsdd_commit"] == head
    import sys
    sys.path.insert(0, str(CLSDD / "tools"))
    from cl_sdd.config import load_config
    cfg = load_config(ws)
    assert cfg.profile == "solo-lite" and cfg.deliverable == ["app"]
    assert cfg.app_start == "python -m app --port {port} --db {db} --seed seed/org.json"
    assert cfg.test_commands == {"fast": "python -m pytest tests/fast -q",
                                 "integration": "python -m pytest tests/integration -q",
                                 "e2e": "python -m pytest tests/e2e -q"}
    assert cfg.mutate_test_command == "python -m pytest tests -x -q"
    for role in ("builder", "verifier"):
        a = cfg.agents[role]
        assert (a.model, a.max_budget_usd, a.timeout_s) == ("claude-sonnet-5-5", 5.0, 1800)
    argv = cfg.adapters["claude-code"]
    i = argv.index("--mcp-config")
    assert argv[i + 1] == '{"mcpServers":{}}' and "--strict-mcp-config" in argv
    r = subprocess.run([workspace.git_bash(), "scripts/cl-sdd", "trace", "SPEC-001"], cwd=ws,
                       capture_output=True, text=True)
    assert r.returncode in (0, 1), r.stdout + r.stderr
    status = subprocess.run(["git", "-C", str(ws), "status", "--porcelain"],
                            capture_output=True, text=True).stdout
    assert status.strip() == ""
    guard(ws)
    assert (ws / ".claude" / "commands" / "cl-sdd-build.md").is_file()


def test_clsdd_dot_claude_must_be_pristine_commands(runs):
    ws = workspace.create("clsdd", 1, runs, ["SPEC-001"], CLSDD)
    guard(ws)
    cmd = ws / ".claude" / "commands" / "cl-sdd-build.md"
    original = cmd.read_bytes()
    cmd.write_bytes(original + b"\nextra")
    with pytest.raises(LeakError, match="cl-sdd-build.md"):
        guard(ws)
    cmd.write_bytes(original)
    (ws / ".claude" / "commands" / "other.md").write_text("x")
    with pytest.raises(LeakError, match="other.md"):
        guard(ws)
    (ws / ".claude" / "commands" / "other.md").unlink()
    for name in ("settings.json", "settings.local.json"):
        (ws / ".claude" / name).write_text("{}")
        with pytest.raises(LeakError, match=name):
            guard(ws)
        (ws / ".claude" / name).unlink()
    (ws / ".claude" / "agents").mkdir()
    (ws / ".claude" / "agents" / "a.md").write_text("x")
    with pytest.raises(LeakError, match="agents"):
        guard(ws)
    (ws / ".claude" / "agents" / "a.md").unlink()
    (ws / "CLAUDE.local.md").write_text("x")
    with pytest.raises(LeakError, match="CLAUDE.local.md"):
        guard(ws)
    (ws / "CLAUDE.local.md").unlink()
    guard(ws)


def test_clsdd_framework_doc_exempt_only_if_identical(runs):
    ws = workspace.create("clsdd", 1, runs, ["SPEC-001"], CLSDD)
    doc = next((ws / "docs" / "framework").glob("*.md"))
    assert b"referee" in doc.read_bytes().lower()
    guard(ws)  # pristine copy: exempt
    doc.write_bytes(doc.read_bytes() + b"\nmore")
    with pytest.raises(LeakError, match="referee"):
        guard(ws)


def test_baseline_forbids_dot_claude_and_local_md(runs):
    ws = ws_baseline(runs)
    (ws / "CLAUDE.local.md").write_text("x")
    with pytest.raises(LeakError, match="CLAUDE.local.md"):
        guard(ws)
    (ws / "CLAUDE.local.md").unlink()
    (ws / ".claude").mkdir()
    with pytest.raises(LeakError, match=r"\.claude"):
        guard(ws)
    (ws / ".claude").rmdir()
    (ws / ".claude").mkdir()
    (ws / ".claude" / "settings.json").write_text("{}")
    with pytest.raises(LeakError, match=r"\.claude"):
        guard(ws)


def test_clsdd_refuses_dirty_repo(runs, tmp_path):
    repo = tmp_path / "fake-clsdd"
    subprocess.run(["git", "clone", "-q", str(CLSDD), str(repo)], check=True)
    (repo / "dirty.txt").write_text("x")
    with pytest.raises(workspace.WorkspaceError, match="dirty"):
        workspace.create("clsdd", 1, runs, ["SPEC-001"], repo)


def test_guard_ancestor_claude_md(runs, tmp_path):
    ws = ws_baseline(runs)
    (tmp_path / "CLAUDE.md").write_text("x")
    with pytest.raises(LeakError, match="CLAUDE.md"):
        workspace.guard(ws, "build", stop_at=tmp_path.parent)


def test_guard_ancestor_dot_claude_dir_and_agents(runs, tmp_path):
    ws = ws_baseline(runs)
    (runs / ".claude").mkdir()
    with pytest.raises(LeakError, match=r"\.claude"):
        workspace.guard(ws, "build", stop_at=tmp_path)
    (runs / ".claude").rmdir()
    (runs / "AGENTS.md").write_text("x")
    with pytest.raises(LeakError, match="AGENTS.md"):
        workspace.guard(ws, "build", stop_at=tmp_path)


def test_guard_default_mode_catches_claude_md_parent(runs, tmp_path):
    ws = ws_baseline(runs)
    (tmp_path / "CLAUDE.md").write_text("x")
    # default stop_at (walk to the filesystem root); nearest ancestor is reported first
    with pytest.raises(LeakError, match="CLAUDE.md") as e:
        workspace.guard(ws, "build")
    assert str(tmp_path) in str(e.value)


def test_guard_real_default_rejects_temp(runs):
    # pytest tmp_path lives under %TEMP% -> C:\Users\<user>, which holds .claude/
    if not (Path.home() / ".claude").exists():
        pytest.skip("no ~/.claude on this machine")
    ws = ws_baseline(runs)
    with pytest.raises(LeakError, match=r"\.claude"):
        workspace.guard(ws, "build")


def test_guard_referee_leak(runs):
    ws = ws_baseline(runs)
    guard(ws)
    with pytest.raises(LeakError, match="referee"):
        guard(ws, "also see REFEREE tests")
    (ws / "notes.txt").write_text("the Referee knows")
    with pytest.raises(LeakError, match="referee"):
        guard(ws)
    (ws / "notes.txt").unlink()
    (ws / "referee_out").mkdir()
    (ws / "referee_out" / "x.txt").write_text("")
    with pytest.raises(LeakError, match="referee"):
        guard(ws)


def test_guard_repo_path_and_hash(runs, tmp_path):
    ws = ws_baseline(runs)
    repo = tmp_path / "showcase"
    (repo / "referee").mkdir(parents=True)
    h = "ab" * 32
    (repo / "referee" / "SHA256SUMS").write_text(f"{h}  referee/test_x.py\n")
    win = str(repo)
    forms = [win, win.upper(), repo.as_posix(), win.replace("\\", "\\\\"),
             "/" + win[0].lower() + repo.as_posix()[2:]]
    for f in forms:
        with pytest.raises(LeakError, match="repo path"):
            guard(ws, f"look in {f}", repo=repo)
    with pytest.raises(LeakError, match="hash"):
        guard(ws, f"sum {h.upper()}", repo=repo)
    (ws / "x.md").write_text(h)
    with pytest.raises(LeakError, match="hash"):
        guard(ws, repo=repo)
    (ws / "x.md").write_text(win.replace("\\", "/"))
    with pytest.raises(LeakError, match="repo path"):
        guard(ws, repo=repo)
    (ws / "x.md").unlink()
    guard(ws, repo=tmp_path / "other")  # missing SHA256SUMS = no hashes to check


def test_guard_baseline_forbidden_files(runs):
    ws = ws_baseline(runs)
    for name, mk in (("CLAUDE.md", "f"), ("AGENTS.md", "f"), ("rules", "d"), ("tools/cl_sdd", "d")):
        p = ws / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.mkdir() if mk == "d" else p.write_text("x")
        with pytest.raises(LeakError):
            guard(ws)
        if mk == "d":
            p.rmdir()
        else:
            p.unlink()
    guard(ws)


def test_guard_flags_repo_path_in_child_env(runs):
    ws = ws_baseline(runs)
    guard(ws, env={"PATH": r"C:\work-env\Scripts;C:\Windows"})
    for bad in (str(workspace.REPO / ".venv" / "Scripts"), workspace.REPO.as_posix(),
                "/c/Workspaces/cl-sdd-showcase/x"):
        with pytest.raises(LeakError, match="child env var PATH"):
            guard(ws, env={"PATH": bad})
    with pytest.raises(LeakError, match="child env var FOO"):
        guard(ws, env={"FOO": str(workspace.REPO)})


def test_specs_dir_source(runs, tmp_path):
    src = tmp_path / "alt" / "specs" / "SPEC-000"
    src.mkdir(parents=True)
    (src / "Appendix-A-Intake.md").write_text("toy\n")
    (src / "contract-delta.md").write_text("delta\n")
    ws = workspace.create("baseline", 1, runs, ["SPEC-000"], CLSDD, specs_dir=src.parent)
    assert (ws / "specs" / "SPEC-000" / "Appendix-A-Intake.md").read_text() == "toy\n"
    assert (ws / "contracts" / "SPEC-000-delta.md").is_file()
    e = map_entry(ws)
    assert e["specs_dir"] == str(src.parent) and set(e["specs_sha256"]) == {"SPEC-000"}
    with pytest.raises(workspace.WorkspaceError, match="unknown spec"):
        workspace.add_spec(ws, "SPEC-001", specs_dir=src.parent)  # not in that source
    workspace.add_spec(ws, "SPEC-001")  # default source still the repo specs
    assert (ws / "specs" / "SPEC-001").is_dir()


# ---------------------------------------------------------------- Gate 1 record (controller ruling)

REPO = Path(__file__).resolve().parent.parent


def _gate_row(spec):
    for ln in (REPO / "docs" / "gates" / "gate-1.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if ln.startswith("|") and cells[0] == spec:
            return cells


def test_clsdd_ws_has_gate1_record_from_gate_file(runs):
    ws = workspace.create("clsdd", 1, runs, ["SPEC-001"], CLSDD)
    rec = (ws / "specs" / "SPEC-001" / workspace.GATE_H_NAME).read_text(encoding="utf-8")
    _, version, decision, signer, date = _gate_row("SPEC-001")[:5]
    sha = version.split("`")[1]
    g1 = next(ln for ln in rec.splitlines() if "`Gate 1" in ln)
    for v in (decision, signer, date, sha, "SPEC-001"):
        assert v in g1, v
    assert "Pending" not in g1 and "`Gate 2 — Build` | `Pending`" in rec
    assert "{{" not in rec
    # the frozen spec files are untouched
    for f in (REPO / "specs" / "SPEC-001").iterdir():
        assert (ws / "specs" / "SPEC-001" / f.name).read_bytes() == f.read_bytes()
    assert map_entry(ws)["gate1"]["SPEC-001"]["decision"] == decision
    guard(ws)
    workspace.add_spec(ws, "SPEC-002")  # arm, CL-SDD repo and gate file from the runs map
    assert (ws / "specs" / "SPEC-002" / workspace.GATE_H_NAME).is_file()
    assert "SPEC-002" in map_entry(ws)["gate1"]
    guard(ws)


def test_baseline_ws_has_no_gate1_record(runs):
    ws = ws_baseline(runs)
    workspace.add_spec(ws, "SPEC-002")
    assert not list(ws.rglob(workspace.GATE_H_NAME))


@pytest.mark.parametrize("table", [
    "| Spec | Version / sha | Decision | Signer | Date |\n| SPEC-002 | 1.0 | Approved | o | d |\n",
    "| SPEC-001 | 1.0 | Rejected | o | d |\n",
    None])
def test_clsdd_refuses_without_gate1_approval(runs, tmp_path, table):
    gate = tmp_path / "gate.md"
    if table is not None:
        gate.write_text(table, encoding="utf-8")
    with pytest.raises(workspace.WorkspaceError, match="Gate 1"):
        workspace.create("clsdd", 1, runs, ["SPEC-001"], CLSDD, gate_file=gate)
    assert not runs.exists() or not any(runs.iterdir())  # refused before any workspace exists


def test_add_spec_refuses_without_gate1_approval(runs, tmp_path):
    gate = tmp_path / "gate.md"
    gate.write_text("| SPEC-001 | 1.0 | Approved | o | 2026-12-06 |\n", encoding="utf-8")
    ws = workspace.create("clsdd", 1, runs, ["SPEC-001"], CLSDD, gate_file=gate)
    with pytest.raises(workspace.WorkspaceError, match="no Gate 1 approval"):
        workspace.add_spec(ws, "SPEC-002")
    assert not (ws / "specs" / "SPEC-002").exists()
