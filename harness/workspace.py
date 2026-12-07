"""Create, extend and guard the per-arm workspaces."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from .claude_run import CONFIG_ROOT, build_env

REPO = Path(__file__).resolve().parent.parent
DEFAULT_RUNS_ROOT = Path(r"C:\work")
WS_PREFIX = "expense-svc-"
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


def _map_file(harness_dir: Path | None) -> Path:
    return (Path(harness_dir) if harness_dir else REPO / ".harness") / "runs-map.json"


def _ws_id(ws: Path) -> str:
    return Path(ws).name[len(WS_PREFIX):]


def _load_map(harness_dir: Path | None) -> dict:
    f = _map_file(harness_dir)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def _save_map(harness_dir: Path | None, data: dict) -> None:
    f = _map_file(harness_dir)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _specs_dir(repo: Path, specs_dir: Path | None) -> Path:
    return Path(specs_dir) if specs_dir else Path(repo) / "specs"


def _copy_spec(ws: Path, spec_id: str, repo: Path, specs_dir: Path | None = None) -> None:
    src = _specs_dir(repo, specs_dir) / spec_id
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


GATE_H_NAME = "Appendix-H-Traceability-and-Signoff.md"  # as `cl-sdd new-spec` names it
_GATE1_ROW_RE = re.compile(r"^\|\s*`[^`]*`\s*\|\s*`Gate 1[^`]*`\s*\|.*\|\s*$", re.M)


def _gate_file(repo: Path, gate_file: Path | None) -> Path:
    return Path(gate_file) if gate_file else Path(repo) / "docs" / "gates" / "gate-1.md"


def gate1_approval(gate_file: Path, spec_id: str) -> dict[str, str]:
    """The approval row for spec_id in the owner's Gate 1 table (docs/gates/gate-1.md layout:
    | Spec | Version / sha | Decision | Signer | Date |). Raise WorkspaceError unless the row's
    Decision starts with "Approved"."""
    f = Path(gate_file)
    if not f.is_file():
        raise WorkspaceError(f"Gate 1 record {f} not found: no approval for {spec_id}")
    for line in f.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 5 and cells[0].strip("`") == spec_id:
            row = dict(zip(("spec", "version", "decision", "signer", "date"),
                           (c.strip() for c in cells[:5])))
            if not row["decision"].startswith("Approved"):
                raise WorkspaceError(f"{spec_id}: Gate 1 decision in {f} is {row['decision']!r}, "
                                     "not Approved; refusing to build it")
            return row
    raise WorkspaceError(f"{spec_id}: no Gate 1 approval row in {f}; refusing to build it")


def _gate1_record(clsdd_repo: Path, spec_id: str, row: dict[str, str]) -> str:
    """CL-SDD Appendix H from its template, with the Gate 1 row of H.2 filled from the owner's
    approval (the other gates stay Pending)."""
    tpl = (Path(clsdd_repo) / "docs" / "templates" / GATE_H_NAME).read_text(encoding="utf-8")
    text = tpl.replace("{{SPEC_ID}}", spec_id).replace("{{DATE}}", row["date"])
    version = row["version"].replace("`", "").strip()
    signed = (f"| `{spec_id}` | `Gate 1 — Spec` | `{row['decision']}` | `{row['signer']}` | "
              f"`{row['date']}` | `Spec {version}; App. C` | `N/A (recorded by the product owner)` |")
    text, n = _GATE1_ROW_RE.subn(lambda _m: signed, text, count=1)
    if n != 1:
        raise WorkspaceError("CL-SDD Appendix H template: Gate 1 row not found")
    return text


def _write_gate1(ws: Path, spec_id: str, clsdd_repo: Path, row: dict[str, str]) -> None:
    dst = ws / "specs" / spec_id / GATE_H_NAME
    if dst.exists():
        raise WorkspaceError(f"{spec_id}: spec source already has {GATE_H_NAME}")
    with open(dst, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_gate1_record(clsdd_repo, spec_id, row))


def create(arm: Literal["baseline", "clsdd"], run: int, runs_root: Path, specs: list[str],
           clsdd_repo: Path, repo: Path = REPO,
           harness_dir: Path | None = None, specs_dir: Path | None = None,
           gate_file: Path | None = None) -> Path:
    """specs_dir: where spec folders are copied from (default <repo>/specs).
    gate_file: the owner's Gate 1 table (default <repo>/docs/gates/gate-1.md); clsdd only: each
    spec gets the CL-SDD Gate 1 sign-off record (Appendix H) from its Approved row."""
    if arm not in ("baseline", "clsdd"):
        raise WorkspaceError(f"unknown arm {arm!r}")
    runs_root, clsdd_repo = Path(runs_root), Path(clsdd_repo)
    commit = None
    gates = {}
    if arm == "clsdd":
        gates = {s: gate1_approval(_gate_file(repo, gate_file), s) for s in specs}
        if _git(clsdd_repo, "status", "--porcelain").strip():
            raise WorkspaceError(f"clsdd repo {clsdd_repo} is dirty; commit or stash first")
        commit = _git(clsdd_repo, "rev-parse", "HEAD").strip()
    ws = runs_root / f"{WS_PREFIX}{secrets.token_hex(4)}"
    if ws.exists():
        raise WorkspaceError(f"workspace {ws} already exists")
    ws.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(repo / "skeleton", ws, ignore=_IGNORE)
    (ws / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")
    for s in specs:
        _copy_spec(ws, s, repo, specs_dir)
        if s in gates:
            _write_gate1(ws, s, clsdd_repo, gates[s])
    _git(ws, "init", "-q", "-b", "main")
    if arm == "clsdd":
        r = subprocess.run([git_bash(), str(clsdd_repo / "scripts" / "install-cl-sdd.sh"), str(ws)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise WorkspaceError(f"cl-sdd install failed: {r.stdout}{r.stderr}")
        (ws / "cl-sdd.config.toml").write_text(_clsdd_config(clsdd_repo), encoding="utf-8")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", "initial workspace")
    data = _load_map(harness_dir)
    data[_ws_id(ws)] = {
        "arm": arm, "run": run, "workspace": str(ws),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "clsdd_commit": commit, "clsdd_repo": str(clsdd_repo) if arm == "clsdd" else None,
        "skeleton_sha256": _tree_hash(repo / "skeleton"),
        "specs_sha256": {s: _tree_hash(_specs_dir(repo, specs_dir) / s) for s in specs},
    }
    if specs_dir:
        data[_ws_id(ws)]["specs_dir"] = str(specs_dir)
    if arm == "clsdd":
        data[_ws_id(ws)]["gate_file"] = str(_gate_file(repo, gate_file))
        data[_ws_id(ws)]["gate1"] = gates
    _save_map(harness_dir, data)
    return ws


def add_spec(ws: Path, spec_id: str, repo: Path = REPO,
             harness_dir: Path | None = None, specs_dir: Path | None = None,
             arm: str | None = None, clsdd_repo: Path | None = None,
             gate_file: Path | None = None) -> None:
    """arm / clsdd_repo / gate_file default to the runs-map entry (unknown workspace: baseline)."""
    ws = Path(ws)
    entry = _load_map(harness_dir).get(_ws_id(ws), {})
    arm = arm or entry.get("arm") or "baseline"
    row = None
    if arm == "clsdd":
        clsdd_repo = clsdd_repo or (Path(entry["clsdd_repo"]) if entry.get("clsdd_repo") else None)
        if clsdd_repo is None:
            raise WorkspaceError(f"{ws}: clsdd workspace without a known CL-SDD repo")
        gate_file = gate_file or (Path(entry["gate_file"]) if entry.get("gate_file") else None)
        row = gate1_approval(_gate_file(repo, gate_file), spec_id)
    _copy_spec(ws, spec_id, repo, specs_dir)
    if row is not None:
        _write_gate1(ws, spec_id, Path(clsdd_repo), row)
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", f"add {spec_id}")
    data = _load_map(harness_dir)
    entry = data.get(_ws_id(ws))
    if entry is not None:
        entry["specs_sha256"][spec_id] = _tree_hash(_specs_dir(repo, specs_dir) / spec_id)
        if row is not None:
            entry.setdefault("gate1", {})[spec_id] = row
        _save_map(harness_dir, data)


def remove(ws: Path, config_root: Path = CONFIG_ROOT) -> None:
    """Delete the workspace and its per-run config dir (read-only .git files included)."""
    def _rw(func, path, _exc):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    for d in (Path(ws), Path(config_root) / Path(ws).name):
        if d.exists():
            shutil.rmtree(d, onerror=_rw)


def _repo_path_forms(repo: Path) -> dict[str, str]:
    win = str(repo)
    posix = repo.as_posix()
    forms = {"repo path": win, "repo path (forward-slash)": posix,
             "repo path (JSON-escaped)": win.replace("\\", "\\\\")}
    if len(posix) > 2 and posix[1] == ":":
        d = posix[0].lower()
        forms["repo path (Git Bash)"] = f"/{d}{posix[2:]}"
        forms["repo path (WSL)"] = f"/mnt/{d}{posix[2:]}"
    return {k: v.lower() for k, v in forms.items()}


def _same(a: Path, b: Path) -> bool:
    return b.is_file() and a.read_bytes() == b.read_bytes()


def guard(ws: Path, prompt: str, repo: Path = REPO, stop_at: Path | None = None,
          arm: str | None = None, clsdd_repo: Path | None = None,
          harness_dir: Path | None = None, env: dict[str, str] | None = None) -> None:
    """Raise LeakError if the workspace/prompt would leak the referee or ambient CLAUDE config.

    stop_at limits the ancestor search to directories strictly below it (tests only).
    arm / clsdd_repo default to the runs map entry for this workspace; an unknown workspace
    is treated as baseline (fail closed).
    """
    ws = Path(ws).resolve()
    repo = Path(repo).resolve()
    entry = _load_map(harness_dir).get(_ws_id(ws), {})
    arm = arm or entry.get("arm") or "baseline"
    if clsdd_repo is None and entry.get("clsdd_repo"):
        clsdd_repo = Path(entry["clsdd_repo"])
    low_prompt = prompt.lower()

    # 1. referee word, repo path forms, referee hashes: prompt, and names/contents of ws
    needles = {"word 'referee'": "referee", **_repo_path_forms(repo)}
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
    # the child env (default: what claude_run would hand the session) must not reveal the repo path
    child_env = env if env is not None else build_env(repo, "x", Path("x"))
    for k, v in child_env.items():
        for label, n in _repo_path_forms(repo).items():
            if n in v.lower() or n in k.lower():
                raise LeakError(f"child env var {k} contains {label}")
    for f in ws.rglob("*"):
        rel = f.relative_to(ws)
        if ".git" in rel.parts:
            continue
        name = rel.as_posix().lower()
        for label, n in needles.items():
            if n in name:
                raise LeakError(f"workspace path {rel} contains {label}")
        if not f.is_file():
            continue
        # CL-SDD's own framework docs use "referee test" as a concept: exempt only byte-identical copies
        exempt_word = (arm == "clsdd" and clsdd_repo is not None and rel.parts[:2] == ("docs", "framework")
                       and _same(f, Path(clsdd_repo) / rel))
        body = f.read_bytes().decode("latin-1").lower()
        for label, n in needles.items():
            if label == "word 'referee'" and exempt_word:
                continue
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

    # 3. project-level Claude config inside the workspace
    if (ws / "CLAUDE.local.md").exists():
        raise LeakError("workspace contains CLAUDE.local.md")
    dot = ws / ".claude"
    if dot.exists():
        if arm != "clsdd":
            raise LeakError("baseline workspace contains .claude/")
        for f in dot.rglob("*"):
            if not f.is_file():
                continue
            rel = f.relative_to(dot)
            ref = Path(clsdd_repo) / ".claude" / rel if clsdd_repo else None
            if not (len(rel.parts) == 2 and rel.parts[0] == "commands" and ref is not None
                    and _same(f, ref)):
                raise LeakError(f".claude/{rel.as_posix()} is not a pristine CL-SDD command")

    # 4. baseline arm must contain no CL-SDD material
    if arm == "baseline":
        for name in ("CLAUDE.md", "AGENTS.md", "rules", "tools/cl_sdd"):
            if (ws / name).exists():
                raise LeakError(f"baseline workspace contains {name}")
