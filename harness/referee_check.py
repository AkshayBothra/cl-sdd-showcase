"""Mechanical checks of a referee suite directory (never judges test logic).

python -m harness.referee_check <suite dir> [--python PY] [--json OUT]

Checks: top-level test_*.py (+ optional conftest.py) only; no pytest config files; collection with
the arm venv succeeds with > 0 tests; every test has one `spec` marker in the required specs and an
`ac` marker; every AC of the required specs has >= 1 test; `superseded_by` names a later spec;
no file reads an environment variable other than REFEREE_BASE_URL.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from . import referee
from .env import ARM_VENV, ensure_venv

REPO = Path(__file__).resolve().parent.parent
CLSDD_REPO = Path(os.environ.get("CLSDD_REPO", r"C:\Workspaces\CD-SDD"))
REQUIRED_SPECS = ("SPEC-001", "SPEC-002", "SPEC-004")
ALLOWED_ENV = {"REFEREE_BASE_URL"}
_CONFIG_FILES = ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini")
_JUNK = {"__pycache__", ".pytest_cache"}


def check_structure(suite: Path) -> list[str]:
    problems = []
    for p in sorted(Path(suite).iterdir()):
        if p.name in _JUNK:
            continue
        if p.is_dir():
            problems.append(f"sub-directory {p.name}/ (files must be directly in the suite dir)")
        elif p.name in _CONFIG_FILES:
            problems.append(f"{p.name}: the suite must not carry pytest configuration")
        elif p.name == "conftest.py" or re.fullmatch(r"test_.*\.py", p.name):
            continue
        else:
            problems.append(f"{p.name}: not a test_*.py file or conftest.py")
    if not any(re.fullmatch(r"test_.*\.py", p.name) for p in Path(suite).iterdir()):
        problems.append("no test_*.py file")
    return problems


def _os_aliases(tree: ast.AST) -> tuple[set[str], set[str]]:
    """Local names bound to os.environ / os.getenv by `from os import environ [as x]`."""
    env, get = {"environ"}, {"getenv"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            for a in node.names:
                if a.name == "environ":
                    env.add(a.asname or a.name)
                elif a.name == "getenv":
                    get.add(a.asname or a.name)
    return env, get


def _is_environ(node: ast.AST, names=frozenset({"environ"})) -> bool:
    return (isinstance(node, ast.Attribute) and node.attr == "environ") or \
        (isinstance(node, ast.Name) and node.id in names)


def check_env_use(path: Path) -> list[str]:
    """Env reads other than REFEREE_BASE_URL: os.environ[...]/.get(...), os.getenv(...),
    any other use of os.environ (iteration, copy), `from os import environ/getenv` (aliases
    included: `from os import getenv as g`)."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
    env_names, getenv_names = _os_aliases(tree)
    problems: list[str] = []
    seen_ok: set[int] = set()

    def key_problem(node, key) -> None:
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            if key.value not in ALLOWED_ENV:
                problems.append(f"{path.name}:{node.lineno} reads env {key.value!r}")
        else:
            problems.append(f"{path.name}:{node.lineno} reads env with a non-literal key")

    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and _is_environ(node.value, env_names):
            seen_ok.add(id(node.value))
            key_problem(node, node.slice)
        elif isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr in ("get", "pop", "setdefault") \
                    and _is_environ(f.value, env_names):
                seen_ok.add(id(f.value))
                if node.args:
                    key_problem(node, node.args[0])
                else:
                    problems.append(f"{path.name}:{node.lineno} env call without a key")
            elif (isinstance(f, ast.Attribute) and f.attr == "getenv") or \
                    (isinstance(f, ast.Name) and f.id in getenv_names):
                if node.args:
                    key_problem(node, node.args[0])
                else:
                    problems.append(f"{path.name}:{node.lineno} getenv without a key")
    for node in ast.walk(tree):
        if _is_environ(node, env_names) and id(node) not in seen_ok:
            problems.append(f"{path.name}:{node.lineno} uses os.environ other than a literal "
                            "keyed read")
    return sorted(set(problems))


def collect(suite: Path, python: Path, timeout: float = 600.0) -> tuple[dict, str, int | None]:
    """Collect the suite in a scratch copy with the arm venv; (markers by node id, output, exit)."""
    suite = Path(suite).resolve()
    tmp = Path(tempfile.mkdtemp(prefix="refcheck-"))
    try:
        work = tmp / "referee"
        shutil.copytree(suite, work, ignore=shutil.ignore_patterns(*_JUNK, "*.pyc"))
        plugin = tmp / "plugin"
        plugin.mkdir()
        shutil.copyfile(Path(referee.__file__).with_name("referee_plugin.py"),
                        plugin / "referee_plugin.py")
        ini = tmp / "pytest.ini"
        ini.write_text("[pytest]\n", encoding="utf-8")
        out = tmp / "markers.json"
        env = {**referee._base_env(), "PYTHONPATH": str(plugin),
               "REFEREE_MARKERS_OUT": str(out), "REFEREE_BASE_URL": "http://127.0.0.1:9"}
        code, text = referee.run_captured(
            referee._pytest_cmd(Path(python), ini, work, ["--collect-only"]) , work, env, timeout)
        markers = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}
        return markers, text, code
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _ac_norm(v) -> str | None:
    m = re.fullmatch(r"AC0*(\d+)", str(v or "").strip())
    return f"AC{int(m.group(1))}" if m else None


def evaluate(markers: dict, required: dict[str, list[str]]) -> tuple[list[str], dict]:
    """(problems, counts[spec][ac] = number of tests)."""
    problems: list[str] = []
    counts = {s: {ac: 0 for ac in acs} for s, acs in required.items()}
    if not markers:
        problems.append("collected 0 tests")
    for node, m in sorted(markers.items()):
        specs = [s for s in m.get("spec") or [] if s is not None]
        if len(specs) != 1:
            problems.append(f"{node}: needs exactly one spec marker, has {len(specs)}")
            continue
        spec = specs[0]
        if spec not in required:
            problems.append(f"{node}: spec {spec!r} is not one of {sorted(required)}")
            continue
        raw = [a for a in m.get("ac") or [] if a is not None]
        acs = [_ac_norm(a) for a in raw]
        if not raw:
            problems.append(f"{node}: no ac marker")
        for a, n in zip(raw, acs):
            if n is None:
                problems.append(f"{node}: malformed ac marker {a!r}")
            elif n not in counts[spec]:
                problems.append(f"{node}: {spec} has no {n}")
            else:
                counts[spec][n] += 1
        sups = list(m.get("superseded_by") or [])
        if any(x is None for x in sups):  # the runner refuses it (referee.spec_num(None))
            problems.append(f"{node}: bare superseded_by() without a spec id")
        for sup in [x for x in sups if x is not None]:
            try:
                if referee.spec_num(sup, "superseded_by") <= referee.spec_num(spec):
                    problems.append(f"{node}: superseded_by {sup} is not later than {spec}")
            except referee.RefereeError as e:
                problems.append(f"{node}: {e}")
    for s, per in counts.items():
        for ac, n in per.items():
            if n == 0:
                problems.append(f"{s} {ac}: no test")
    return problems, counts


def required_acs(clsdd_repo: Path, repo_root: Path, specs=REQUIRED_SPECS) -> dict[str, list[str]]:
    sys.path.insert(0, str(Path(clsdd_repo) / "tools"))
    from cl_sdd.spec import load_spec  # type: ignore
    return {s: list(load_spec(Path(repo_root), s).acs) for s in specs}


def run_checks(suite: Path, python: Path, required: dict[str, list[str]]) -> dict:
    suite = Path(suite)
    problems = check_structure(suite)
    for f in sorted(suite.glob("*.py")):
        try:
            problems += check_env_use(f)
        except SyntaxError as e:
            problems.append(f"{f.name}: syntax error {e}")
    markers, text, code = collect(suite, python)
    tail = "\n".join(text.strip().splitlines()[-15:])
    if code != 0:
        problems.append(f"collection failed (pytest exit {code}):\n{tail}")
    counts: dict = {}
    if code == 0:
        p, counts = evaluate(markers, required)
        problems += p
    sup = {n: m["superseded_by"] for n, m in markers.items() if m.get("superseded_by")}
    return {"ok": not problems, "problems": problems, "tests": len(markers), "counts": counts,
            "superseded_by": sup, "collect_exit": code, "collect_tail": tail}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m harness.referee_check")
    ap.add_argument("suite")
    ap.add_argument("--python")
    ap.add_argument("--json")
    ap.add_argument("--clsdd-repo", default=str(CLSDD_REPO))
    a = ap.parse_args(argv)
    py = Path(a.python) if a.python else ensure_venv(REPO, ARM_VENV)
    res = run_checks(Path(a.suite), py, required_acs(Path(a.clsdd_repo), REPO))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("ok", "tests", "problems", "counts",
                                          "superseded_by")}, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
