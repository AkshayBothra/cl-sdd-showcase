"""python -m harness preconditions: plan Task 8 Step 1, a script check that fails loudly.

Checks (each recorded, none skipped silently):
  referee_freeze   the commit that added referee/SHA256SUMS is an ancestor of HEAD, referee/ is
                   unchanged since it (committed and working tree), and SHA256SUMS matches
  specs_sums       specs/SHA256SUMS matches, and lists every file under specs/
  clsdd_clean      the CD-SDD working tree is clean; its HEAD commit is recorded
  token            CLSDD_CLAUDE_TOKEN is set (presence only: the value is never read out)
  no_real_runs     no real-run workspace (expense-svc-*) under C:\\clsdd-runs or the runs root,
                   and no recorded real run in <repo>/runs or <repo>/.harness/runs-map.json
  harness_clean    the harness repo is committed (run outputs ignored)
  managed_settings no machine managed-settings.json (harness.isolation)
  env_freeze       `pip freeze` of the arm venv C:\\work-env, written to <out>/env-freeze.txt
  smoke            a fresh harness.smoke run (isolated init event, remote-settings {} or absent,
                   memory probe NONE); evidence in <out>/preconditions-smoke/
Everything goes to <out>/preconditions.json (default <repo>/runs). Exit 1 on any failure.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import arms, claude_run, isolation
from .env import ARM_VENV, _venv_python, ensure_venv
from .referee import RefereeError, verify_sums
from .workspace import DEFAULT_RUNS_ROOT, WS_PREFIX

PLAN_RUNS_ROOT = Path(r"C:\clsdd-runs")  # the plan's runs root; DEFAULT_RUNS_ROOT is the code's
FREEZE_FILE = "referee/SHA256SUMS"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def _check(name: str, ok: bool, detail: str, **data) -> dict:
    return {"name": name, "ok": bool(ok), "detail": detail, **data}


def check_referee_freeze(repo: Path) -> dict:
    r = _git(repo, "log", "--all", "--diff-filter=A", "--format=%H", "--", FREEZE_FILE)
    commits = r.stdout.split()
    if r.returncode != 0 or not commits:
        return _check("referee_freeze", False,
                      f"no referee freeze: no commit adds {FREEZE_FILE} (the owner-approved freeze "
                      "step has not happened); real runs must not start", freeze_commit=None)
    freeze = commits[-1]  # the oldest commit that added it
    if _git(repo, "merge-base", "--is-ancestor", freeze, "HEAD").returncode != 0:
        return _check("referee_freeze", False, f"freeze commit {freeze} is not an ancestor of HEAD",
                      freeze_commit=freeze)
    if len(commits) > 1:
        return _check("referee_freeze", False, f"{FREEZE_FILE} was added more than once "
                      f"({commits}); which freeze is meant is ambiguous", freeze_commit=freeze)
    changed = _git(repo, "diff", "--name-only", freeze, "HEAD", "--", "referee").stdout.split()
    if changed:
        return _check("referee_freeze", False, f"referee/ changed after the freeze commit {freeze}: "
                      f"{changed}", freeze_commit=freeze)
    local = _git(repo, "status", "--porcelain", "--", "referee").stdout.strip()
    if local:
        return _check("referee_freeze", False, f"referee/ has uncommitted changes:\n{local}",
                      freeze_commit=freeze)
    try:
        listed = verify_sums(Path(repo) / "referee")
    except RefereeError as e:
        return _check("referee_freeze", False, f"SHA256SUMS: {e}", freeze_commit=freeze)
    return _check("referee_freeze", True, f"freeze commit {freeze} is an ancestor of HEAD; "
                  f"{len(listed)} files match SHA256SUMS", freeze_commit=freeze)


def _content_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def check_specs_sums(repo: Path) -> dict:
    repo = Path(repo)
    sums = repo / "specs" / "SHA256SUMS"
    if not sums.is_file():
        return _check("specs_sums", False, f"{sums} not found")
    problems, listed = [], set()
    for n, line in enumerate(sums.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            problems.append(f"line {n} malformed")
            continue
        rel = parts[1].strip().lstrip("*").replace("\\", "/")
        listed.add(rel)
        f = repo / rel
        if not f.is_file():
            problems.append(f"{rel} listed but missing")
        elif _content_sha(f) != parts[0].lower():
            problems.append(f"{rel} does not match")
    for f in sorted((repo / "specs").rglob("*")):
        rel = f.relative_to(repo).as_posix()
        if f.is_file() and rel != "specs/SHA256SUMS" and "__pycache__" not in rel \
                and rel not in listed:
            problems.append(f"{rel} is not listed")
    if problems:
        return _check("specs_sums", False, "; ".join(problems))
    return _check("specs_sums", True, f"{len(listed)} files match specs/SHA256SUMS")


def check_clsdd_clean(clsdd_repo: Path) -> dict:
    st = _git(clsdd_repo, "status", "--porcelain")
    head = _git(clsdd_repo, "rev-parse", "HEAD")
    if st.returncode != 0 or head.returncode != 0:
        return _check("clsdd_clean", False, f"{clsdd_repo} is not a git repository",
                      clsdd_commit=None)
    commit = head.stdout.strip()
    if st.stdout.strip():
        return _check("clsdd_clean", False, f"{clsdd_repo} is dirty:\n{st.stdout.strip()}",
                      clsdd_commit=commit)
    return _check("clsdd_clean", True, f"{clsdd_repo} clean at {commit}", clsdd_commit=commit)


def check_token() -> dict:
    present = bool(os.environ.get("CLSDD_CLAUDE_TOKEN"))
    return _check("token", present, "CLSDD_CLAUDE_TOKEN is set" if present
                  else "CLSDD_CLAUDE_TOKEN is not set")


def check_no_real_runs(repo: Path, roots: tuple[Path, ...]) -> dict:
    found = []
    for root in roots:
        if Path(root).is_dir():
            found += [str(p) for p in Path(root).iterdir()
                      if p.is_dir() and p.name.startswith(WS_PREFIX)]
    for arm in ("baseline", "clsdd"):
        d = Path(repo) / "runs" / arm
        if d.is_dir() and any(d.iterdir()):
            found.append(str(d))
    m = Path(repo) / ".harness" / "runs-map.json"
    if m.is_file():
        try:
            entries = json.loads(m.read_text(encoding="utf-8"))
        except ValueError:
            entries = {"?": "unreadable"}
        if entries:
            found.append(f"{m} ({len(entries)} entries)")
    if found:
        return _check("no_real_runs", False, f"real-run folders or records exist: {found}")
    return _check("no_real_runs", True, "no real-run folders under "
                  + ", ".join(str(r) for r in roots) + "; no runs/<arm> or runs-map entries")


def check_harness_clean(repo: Path) -> dict:
    commit, dirty = arms.harness_state(repo)
    if commit is None:
        return _check("harness_clean", False, f"{repo} is not a git repository",
                      harness_commit=None)
    if dirty:
        st = _git(repo, "status", "--porcelain", "--", ".",
                  *[f":(exclude){d}" for d in arms.HARNESS_OUTPUTS]).stdout.strip()
        return _check("harness_clean", False, f"harness repo is dirty:\n{st}",
                      harness_commit=commit)
    return _check("harness_clean", True, f"clean at {commit}", harness_commit=commit)


def check_managed_settings() -> dict:
    p = isolation.managed_settings_problems()
    paths = [str(x) for x in isolation.managed_settings_paths()]
    return _check("managed_settings", not p, "; ".join(p) if p else f"none at {paths}")


def check_env_freeze(repo: Path, out: Path, venv: Path = ARM_VENV,
                     freeze: Callable[[Path], tuple[int, str]] | None = None) -> dict:
    def default(v: Path) -> tuple[int, str]:
        ensure_venv(repo, v)
        r = subprocess.run([str(_venv_python(v)), "-m", "pip", "freeze"], capture_output=True,
                           text=True)
        return r.returncode, r.stdout if r.returncode == 0 else r.stderr
    code, text = (freeze or default)(Path(venv))
    if code != 0 or not text.strip():
        return _check("env_freeze", False, f"pip freeze of {venv} failed (exit {code}): "
                      f"{text.strip()[-300:]}")
    f = Path(out) / "env-freeze.txt"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    return _check("env_freeze", True, f"{len(text.splitlines())} packages -> {f}",
                  file=str(f))


def check_smoke(out: Path, smoke_fn: Callable[[Path], int]) -> dict:
    sdir = Path(out) / "preconditions-smoke"
    if not os.environ.get("CLSDD_CLAUDE_TOKEN"):
        return _check("smoke", False, "not run: CLSDD_CLAUDE_TOKEN is not set")
    try:
        code = smoke_fn(sdir)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
    verdict = {}
    if (sdir / "smoke.json").is_file():
        verdict = json.loads((sdir / "smoke.json").read_text(encoding="utf-8"))
    cost = [verdict.get("cost_usd"), (verdict.get("probe") or {}).get("cost_usd")]
    total = round(sum(c for c in cost if isinstance(c, (int, float))), 4) if any(
        isinstance(c, (int, float)) for c in cost) else None
    ok = code == 0 and verdict.get("isolated") is True
    detail = (f"isolated (exit 0), cost {total} USD" if ok else
              f"smoke exit {code}: {verdict.get('problems') or 'no verdict written'}")
    return _check("smoke", ok, detail, exit_code=code, cost_usd=total,
                  claude_version=verdict.get("claude_version"), evidence=str(sdir))


def _default_smoke(sdir: Path) -> int:
    from . import smoke
    return smoke.main(["--out", str(sdir)])


def run_checks(repo: Path, clsdd_repo: Path, out: Path, *, smoke: bool = True,
               smoke_fn: Callable[[Path], int] | None = None,
               runs_roots: tuple[Path, ...] = (PLAN_RUNS_ROOT, DEFAULT_RUNS_ROOT),
               venv: Path = ARM_VENV,
               freeze: Callable[[Path], tuple[int, str]] | None = None) -> dict:
    checks = [check_referee_freeze(repo), check_specs_sums(repo), check_clsdd_clean(clsdd_repo),
              check_token(), check_no_real_runs(repo, runs_roots), check_harness_clean(repo),
              check_managed_settings(), check_env_freeze(repo, out, venv, freeze)]
    checks.append(check_smoke(out, smoke_fn or _default_smoke) if smoke else
                  _check("smoke", False, "not run (--no-smoke): a real run needs a fresh smoke"))
    pick = {k: c[k] for c in checks for k in ("freeze_commit", "clsdd_commit", "harness_commit")
            if k in c}
    return {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "ok": all(c["ok"] for c in checks), "failed": [c["name"] for c in checks if not c["ok"]],
            "clsdd_repo": str(clsdd_repo), **pick, "claude_version": claude_run.cli_version(),
            "checks": checks}


def main(repo: Path, clsdd_repo: Path, out: Path, smoke: bool = True, **kw) -> int:
    rec = run_checks(repo, clsdd_repo, out, smoke=smoke, **kw)
    out.mkdir(parents=True, exist_ok=True)
    (out / "preconditions.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    for c in rec["checks"]:
        print(f"{'PASS' if c['ok'] else 'FAIL'}  {c['name']}: {c['detail']}")
    print(f"preconditions {'OK' if rec['ok'] else 'FAILED: ' + ', '.join(rec['failed'])} "
          f"-> {out / 'preconditions.json'}")
    return 0 if rec["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(arms.REPO, arms.DEFAULT_CLSDD_REPO, arms.REPO / "runs"))
