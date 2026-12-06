"""Create, extend and guard the per-arm workspaces."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

REPO = Path(__file__).resolve().parent.parent
DEFAULT_RUNS_ROOT = Path(r"C:\clsdd-runs")
_GIT = ["git", "-c", "user.name=harness", "-c", "user.email=harness@localhost"]
_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")
_GITIGNORE = "__pycache__/\n.pytest_cache/\n"

_MCP_ELEMS = "\"--strict-mcp-config\", \"--mcp-config\", '{\"mcpServers\":{}}'"


class LeakError(Exception):
    pass


class WorkspaceError(Exception):
    pass


def git_bash() -> str:
    """Git for Windows bash (plain `bash` on PATH may be the WSL stub)."""
    git = shutil.which("git")
    if git:
        for rel in ("bin/bash.exe", "usr/bin/bash.exe"):
            cand = Path(git).resolve().parent.parent / rel
            if cand.is_file():
                return str(cand)
    return shutil.which("bash") or "bash"


def _git(ws: Path, *args: str) -> str:
    r = subprocess.run([*_GIT, "-C", str(ws), *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise WorkspaceError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def _tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        h.update(f.relative_to(root).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def _meta_path(ws: Path) -> Path:
    return ws.parent / f"{ws.name}.meta.json"


def _copy_spec(ws: Path, spec_id: str, repo: Path) -> None:
    src = repo / "specs" / spec_id
    if not src.is_dir():
        raise WorkspaceError(f"unknown spec {spec_id}")
    dst = ws / "specs" / spec_id
    if dst.exists():
        raise WorkspaceError(f"{spec_id} already in workspace")
    shutil.copytree(src, dst, ignore=_IGNORE)
    delta = src / "contract-delta.md"
    if delta.is_file():
        shutil.copyfile(delta, ws / "contracts" / f"{spec_id}-delta.md")


def _clsdd_config(clsdd_repo: Path) -> str:
    text = (clsdd_repo / "cl-sdd.config.toml").read_text(encoding="utf-8")

    def sub(pattern: str, repl: str, count: int = 1) -> None:
        nonlocal text
        text, n = re.subn(pattern, lambda _m: repl, text, flags=re.M)
        assert n == count, f"config template: {pattern!r} matched {n}x, expected {count}"

    sub(r'^profile = .*$', 'profile = "solo-lite"')
    sub(r'^deliverable = .*$', 'deliverable = ["app"]')
    sub(r'^start = .*$', 'start = "python -m app --port {port} --db {db} --seed seed/org.json"')
    sub(r'^fast_command = .*$', 'fast_command = "python -m pytest tests/fast -q"')
    sub(r'^integration_command = .*$', 'integration_command = "python -m pytest tests/integration -q"')
    sub(r'^e2e_command = .*$', 'e2e_command = "python -m pytest tests/e2e -q"')
    sub(r'^test_command = .*$', 'test_command = "python -m pytest tests -x -q"')
    sub(r'^model = .*$', 'model = "claude-sonnet-5-5"', 2)
    sub(r'^max_budget_usd = .*$', 'max_budget_usd = 5.0', 2)
    sub(r'^timeout_s = .*$', 'timeout_s = 1800', 2)
    text, n = re.subn(r'(Bash\(curl:\*\)")\]',
                      lambda m: m.group(1) + ",\n               " + _MCP_ELEMS + "]", text)
    assert n == 1, "config template: adapter argv tail not found"
    return text


def create(arm: Literal["baseline", "clsdd"], run: int, runs_root: Path, specs: list[str],
           clsdd_repo: Path, repo: Path = REPO) -> Path:
    if arm not in ("baseline", "clsdd"):
        raise WorkspaceError(f"unknown arm {arm!r}")
    runs_root, clsdd_repo = Path(runs_root), Path(clsdd_repo)
    commit = None
    if arm == "clsdd":
        if _git(clsdd_repo, "status", "--porcelain").strip():
            raise WorkspaceError(f"clsdd repo {clsdd_repo} is dirty; commit or stash first")
        commit = _git(clsdd_repo, "rev-parse", "HEAD").strip()
    ws = runs_root / f"{arm}-{run}"
    if ws.exists():
        raise WorkspaceError(f"workspace {ws} already exists")
    ws.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(repo / "skeleton", ws, ignore=_IGNORE)
    (ws / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")
    for s in specs:
        _copy_spec(ws, s, repo)
    _git(ws, "init", "-q", "-b", "main")
    if arm == "clsdd":
        r = subprocess.run([git_bash(), str(clsdd_repo / "scripts" / "install-cl-sdd.sh"), str(ws)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise WorkspaceError(f"cl-sdd install failed: {r.stdout}{r.stderr}")
        (ws / "cl-sdd.config.toml").write_text(_clsdd_config(clsdd_repo), encoding="utf-8")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", "initial workspace")
    _meta_path(ws).write_text(json.dumps({
        "arm": arm, "run": run,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "clsdd_commit": commit,
        "skeleton_sha256": _tree_hash(repo / "skeleton"),
        "specs_sha256": {s: _tree_hash(repo / "specs" / s) for s in specs},
    }, indent=2), encoding="utf-8")
    return ws


def add_spec(ws: Path, spec_id: str, repo: Path = REPO) -> None:
    ws = Path(ws)
    _copy_spec(ws, spec_id, repo)
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", f"add {spec_id}")
    mp = _meta_path(ws)
    if mp.is_file():
        meta = json.loads(mp.read_text(encoding="utf-8"))
        meta["specs_sha256"][spec_id] = _tree_hash(repo / "specs" / spec_id)
        mp.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def guard(ws: Path, prompt: str, repo: Path = REPO, stop_at: Path | None = None) -> None:
    """Raise LeakError if the workspace/prompt would leak the referee or ambient CLAUDE config.

    stop_at limits the ancestor search to directories strictly below it (tests only).
    """
    ws = Path(ws).resolve()
    repo = Path(repo).resolve()
    low_prompt = prompt.lower()

    # 1. referee word, repo path, referee hashes -- in the prompt, and in names/contents of ws
    needles = {"word 'referee'": "referee",
               "repo path": str(repo).lower()}
    needles["repo path (posix)"] = repo.as_posix().lower()
    hashes: list[str] = []
    sums = repo / "referee" / "SHA256SUMS"
    if sums.is_file():
        hashes = [ln.split()[0].lower() for ln in sums.read_text(encoding="utf-8").splitlines()
                  if ln.strip()]
    for label, n in needles.items():
        if n in low_prompt:
            raise LeakError(f"prompt contains {label}")
    for h in hashes:
        if h in low_prompt:
            raise LeakError("prompt contains a referee hash")
    for f in ws.rglob("*"):
        rel = f.relative_to(ws)
        if ".git" in rel.parts:
            continue
        name = rel.as_posix().lower()
        for label, n in needles.items():
            if n in name:
                raise LeakError(f"workspace path {rel} contains {label}")
        if f.is_file():
            body = f.read_bytes().decode("latin-1").lower()
            for label, n in needles.items():
                if label == "word 'referee'" and rel.parts[:2] == ("docs", "framework")                         and not ws.name.startswith("baseline-"):
                    continue  # CL-SDD's own framework doc uses "referee test" as a concept
                if n in body:
                    raise LeakError(f"workspace file {rel} contains {label}")
            for h in hashes:
                if h in body:
                    raise LeakError(f"workspace file {rel} contains a referee hash")

    # 2. ambient rule files / config in any ancestor
    stop = Path(stop_at).resolve() if stop_at else None
    for anc in ws.parents:
        if stop is not None and anc == stop:
            break
        for name in ("CLAUDE.md", "AGENTS.md", ".claude"):
            if (anc / name).exists():
                raise LeakError(f"ancestor {anc} holds {name}; Claude would load it")

    # 3. baseline arm must contain no CL-SDD material
    if ws.name.startswith("baseline-"):
        for name in ("CLAUDE.md", "AGENTS.md", "rules", "tools/cl_sdd"):
            if (ws / name).exists():
                raise LeakError(f"baseline workspace contains {name}")
