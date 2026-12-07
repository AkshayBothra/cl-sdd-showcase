"""harness.preconditions on a throwaway git repo (no real smoke session, no real pip)."""
import hashlib
import json
import subprocess
import sys

import pytest

from harness import __main__ as cli
from harness import preconditions as pc

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]


def git(repo, *args):
    subprocess.run([*GIT, "-C", str(repo), *args], check=True, capture_output=True)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "showcase"
    (r / "referee").mkdir(parents=True)
    (r / "specs" / "SPEC-001").mkdir(parents=True)
    (r / "skeleton" / "contracts").mkdir(parents=True)
    (r / "referee" / "test_a.py").write_text("def test_a():\n    pass\n", encoding="utf-8")
    (r / "specs" / "SPEC-001" / "A.md").write_text("spec\n", encoding="utf-8")
    (r / "skeleton" / "contracts" / "api.md").write_text("api\n", encoding="utf-8")
    (r / "specs" / "SHA256SUMS").write_text(
        f"{sha('api' + chr(10))}  skeleton/contracts/api.md\n"
        f"{sha('spec' + chr(10))}  specs/SPEC-001/A.md\n", encoding="utf-8")
    git(tmp_path, "init", "-q", str(r))
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


def freeze(repo):
    text = (repo / "referee" / "test_a.py").read_text(encoding="utf-8")
    (repo / "referee" / "SHA256SUMS").write_text(f"{sha(text)}  referee/test_a.py\n",
                                                  encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "test: frozen referee tests")


@pytest.fixture
def clsdd(tmp_path):
    c = tmp_path / "clsdd"
    c.mkdir()
    git(tmp_path, "init", "-q", str(c))
    (c / "x").write_text("x")
    git(c, "add", "-A")
    git(c, "commit", "-q", "-m", "x")
    return c


def run(repo, clsdd, tmp_path, monkeypatch, smoke_code=0, **kw):
    monkeypatch.setenv("CLSDD_CLAUDE_TOKEN", "dummy-token")
    seen = {}

    def smoke_fn(d):
        seen["smoke"] = d
        d.mkdir(parents=True, exist_ok=True)
        (d / "smoke.json").write_text(json.dumps({
            "isolated": smoke_code == 0, "problems": [] if smoke_code == 0 else ["x"],
            "cost_usd": 0.04, "probe": {"cost_usd": 0.02}, "claude_version": "9"}))
        return smoke_code
    out = tmp_path / "out"
    code = pc.main(repo, clsdd, out, smoke_fn=smoke_fn, runs_roots=(tmp_path / "roots",),
                   freeze=lambda v: (0, "fastapi==1\nuvicorn==2\n"), **kw)
    rec = json.loads((out / "preconditions.json").read_text())
    return code, rec, {c["name"]: c for c in rec["checks"]}, seen


def test_fails_clearly_without_freeze(repo, clsdd, tmp_path, monkeypatch, capsys):
    code, rec, c, _ = run(repo, clsdd, tmp_path, monkeypatch)
    assert code == 1 and not rec["ok"] and rec["failed"] == ["referee_freeze"]
    assert "no referee freeze" in c["referee_freeze"]["detail"]
    assert "FAIL  referee_freeze: no referee freeze" in capsys.readouterr().out


def test_all_pass_after_freeze(repo, clsdd, tmp_path, monkeypatch, capsys):
    freeze(repo)
    code, rec, c, seen = run(repo, clsdd, tmp_path, monkeypatch)
    assert code == 0 and rec["ok"], rec["failed"]
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True,
                          text=True).stdout.strip()
    assert rec["freeze_commit"] == head and len(rec["clsdd_commit"]) == 40
    assert (tmp_path / "out" / "env-freeze.txt").read_text() == "fastapi==1\nuvicorn==2\n"
    assert c["smoke"]["cost_usd"] == 0.06 and seen["smoke"] == tmp_path / "out" / "preconditions-smoke"
    assert "dummy-token" not in (tmp_path / "out" / "preconditions.json").read_text()
    assert "dummy-token" not in capsys.readouterr().out


def test_referee_changed_after_freeze(repo, clsdd, tmp_path, monkeypatch):
    freeze(repo)
    (repo / "referee" / "test_a.py").write_text("def test_a():\n    assert 0\n")
    git(repo, "commit", "-qam", "edit")
    _, _, c, _ = run(repo, clsdd, tmp_path, monkeypatch)
    assert not c["referee_freeze"]["ok"] and "changed after the freeze" in c["referee_freeze"]["detail"]


def test_referee_uncommitted_change(repo, clsdd, tmp_path, monkeypatch):
    freeze(repo)
    (repo / "referee" / "test_a.py").write_text("x = 1\n")
    _, _, c, _ = run(repo, clsdd, tmp_path, monkeypatch)
    assert not c["referee_freeze"]["ok"] and not c["harness_clean"]["ok"]


def test_freeze_not_ancestor(repo, clsdd, tmp_path, monkeypatch):
    git(repo, "checkout", "-q", "-b", "side")
    freeze(repo)
    git(repo, "checkout", "-q", "-")
    _, _, c, _ = run(repo, clsdd, tmp_path, monkeypatch)
    assert "not an ancestor of HEAD" in c["referee_freeze"]["detail"]


def test_specs_sums_mismatch_and_unlisted(repo, clsdd, tmp_path, monkeypatch):
    freeze(repo)
    (repo / "specs" / "SPEC-001" / "A.md").write_text("changed\n")
    (repo / "specs" / "SPEC-001" / "B.md").write_text("new\n")
    _, _, c, _ = run(repo, clsdd, tmp_path, monkeypatch)
    d = c["specs_sums"]["detail"]
    assert "A.md does not match" in d and "B.md is not listed" in d


def test_dirty_clsdd_token_runs_and_smoke(repo, clsdd, tmp_path, monkeypatch):
    freeze(repo)
    (clsdd / "y").write_text("dirty")
    (tmp_path / "roots" / "expense-svc-12345678").mkdir(parents=True)
    _, rec, c, _ = run(repo, clsdd, tmp_path, monkeypatch, smoke_code=1)
    assert rec["failed"] == ["clsdd_clean", "no_real_runs", "smoke"]
    assert "expense-svc-12345678" in c["no_real_runs"]["detail"]
    monkeypatch.delenv("CLSDD_CLAUDE_TOKEN")
    rec2 = pc.run_checks(repo, clsdd, tmp_path / "o2", smoke_fn=lambda d: pytest.fail("no smoke"),
                         runs_roots=(), freeze=lambda v: (0, "x==1\n"))
    names = {x["name"]: x for x in rec2["checks"]}
    assert not names["token"]["ok"] and "not run" in names["smoke"]["detail"]


def test_real_run_records_detected(repo, clsdd, tmp_path, monkeypatch):
    freeze(repo)
    (repo / ".harness").mkdir()
    (repo / ".harness" / "runs-map.json").write_text('{"ab": {}}')
    (repo / "runs" / "clsdd" / "1").mkdir(parents=True)
    _, _, c, _ = run(repo, clsdd, tmp_path, monkeypatch)
    d = c["no_real_runs"]["detail"]
    assert "runs-map.json" in d and "clsdd" in d


def test_pip_freeze_failure(repo, clsdd, tmp_path, monkeypatch):
    freeze(repo)
    monkeypatch.setenv("CLSDD_CLAUDE_TOKEN", "t")
    rec = pc.run_checks(repo, clsdd, tmp_path / "o", smoke=False, runs_roots=(),
                        freeze=lambda v: (1, "no venv"))
    names = {x["name"]: x for x in rec["checks"]}
    assert not names["env_freeze"]["ok"] and not names["smoke"]["ok"]


def test_cli_wires_preconditions(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(pc, "main", lambda repo, clsdd, out, smoke=True: seen.update(
        repo=repo, clsdd=clsdd, out=out, smoke=smoke) or 1)
    assert cli.main(["preconditions", "--no-smoke", "--out", str(tmp_path / "o")]) == 1
    assert seen["out"] == tmp_path / "o" and seen["smoke"] is False
    assert seen["repo"] == cli.arms.REPO
