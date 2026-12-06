import json
import subprocess
from pathlib import Path

import pytest

from harness import workspace
from harness.workspace import LeakError

CLSDD = Path(r"C:\Workspaces\CD-SDD")


@pytest.fixture
def runs(tmp_path):
    return tmp_path / "runs"


def ws_baseline(runs, specs=("SPEC-001",)):
    return workspace.create("baseline", 1, runs, list(specs), CLSDD)


def guard(ws, prompt="build it", runs=None, **kw):
    """Guard with ancestor search limited to below pytest's tmp dir."""
    return workspace.guard(ws, prompt, stop_at=ws.parent.parent, **kw)


def test_baseline_ws_has_no_clsdd(runs):
    ws = ws_baseline(runs, ("SPEC-001", "SPEC-002"))
    assert ws == runs / "baseline-1"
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


def test_meta_outside_workspace(runs):
    ws = ws_baseline(runs)
    meta = json.loads((runs / "baseline-1.meta.json").read_text())
    assert meta["arm"] == "baseline" and meta["run"] == 1 and meta["clsdd_commit"] is None
    assert meta["created_at"] and len(meta["skeleton_sha256"]) == 64
    assert set(meta["specs_sha256"]) == {"SPEC-001"}
    workspace.add_spec(ws, "SPEC-002")
    meta = json.loads((runs / "baseline-1.meta.json").read_text())
    assert set(meta["specs_sha256"]) == {"SPEC-001", "SPEC-002"}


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
    assert ws.name == "baseline-3" and (ws / "app").is_dir()


def test_refuses_existing_workspace(runs):
    ws_baseline(runs)
    with pytest.raises(workspace.WorkspaceError):
        ws_baseline(runs)


def test_clsdd_ws_installed_and_configured(runs):
    ws = workspace.create("clsdd", 1, runs, ["SPEC-001"], CLSDD)
    for n in ("CLAUDE.md", "AGENTS.md", "rules/cl-sdd-rules.md", "tools/cl_sdd/__main__.py",
              "cl-sdd.config.toml"):
        assert (ws / n).exists(), n
    assert not (ws / ".harness-meta.json").exists()
    meta = json.loads((runs / "clsdd-1.meta.json").read_text())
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
    with pytest.raises(LeakError, match="repo path"):
        guard(ws, f"look in {repo}", repo=repo)
    with pytest.raises(LeakError, match="hash"):
        guard(ws, f"sum {h.upper()}", repo=repo)
    (ws / "x.md").write_text(h)
    with pytest.raises(LeakError, match="hash"):
        guard(ws, repo=repo)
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
