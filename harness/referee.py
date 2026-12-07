"""Held-out referee: run the black-box referee tests against an arm's delivered code at a stage.

Per stage, for every referee file with tests applicable at that stage: copy the snapshot's
app/ and the seed into a fresh temp dir, start `python -m app --port <free> --db <fresh>
--seed seed/org.json`, poll GET /health for up to 30 s, run that file's applicable tests with
pytest (REFEREE_BASE_URL set, --junitxml), then kill the app's whole process tree and confirm
the port is free. An app that never becomes healthy gives every applicable test of the file the
outcome `app-start-failure`; nothing is dropped.

Applicability: a test applies at stage S if its `spec` marker <= S and no `superseded_by(X)`
marker has X <= S (numeric compare). Stage SPEC-003 adds no behaviour: it runs the applicable
set against the SPEC-003 code and is labelled `stage_kind=regression`.

Before anything runs, referee/SHA256SUMS is checked (sha256 of the content with CRLF folded to
LF, i.e. of the committed blob under `* text=auto eol=lf`); a mismatch, a listed file that is
missing, or a referee .py file that is not listed refuses the run.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import claude_run
from .env import ARM_VENV, ensure_venv

REPO = Path(__file__).resolve().parent.parent
TMP_ROOT = Path(r"C:\work-tmp")
REGRESSION_STAGES = frozenset({"SPEC-003"})
HEALTH_TIMEOUT_S = 30.0
PYTEST_TIMEOUT_S = 900.0
PORT_FREE_TIMEOUT_S = 15.0
COLLECT_TIMEOUT_S = 600.0
OUTCOMES = ("pass", "fail", "error", "skip", "app-start-failure")
_SPEC_RE = re.compile(r"SPEC-(\d{3})")
_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")
_DETAILS_MAX = 6000
_IS_WINDOWS = os.name == "nt"


class RefereeError(Exception):
    """The referee cannot produce trustworthy results (refused; nothing recorded as a result)."""


@dataclass
class RefRow:
    stage: str
    test_id: str        # pytest node id relative to the referee dir, e.g. test_x.py::test_y
    file: str
    spec: str
    ac: str             # `;`-joined when a test carries several ac markers
    outcome: str        # one of OUTCOMES
    stage_kind: str     # spec | regression
    notes: str = ""
    message: str = ""   # junit failure/error/skip message
    details: str = ""   # junit text, or the app's output for app-start-failure


# ------------------------------------------------------------------ hashing and applicability

def spec_num(spec: str, what: str = "spec") -> int:
    m = _SPEC_RE.fullmatch(str(spec or ""))
    if not m:
        raise RefereeError(f"bad {what} {spec!r}: expected SPEC-###")
    return int(m.group(1))


def applicable(markers: dict, stage: str) -> bool:
    s = spec_num(stage, "stage")
    if spec_num(markers["spec"]) > s:
        return False
    return not any(spec_num(x, "superseded_by") <= s for x in markers.get("superseded_by") or [])


def _content_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_sums(referee_dir: Path) -> list[Path]:
    """Check referee/SHA256SUMS; return the listed files (relative to referee_dir)."""
    referee_dir = Path(referee_dir)
    sums = referee_dir / "SHA256SUMS"
    if not sums.is_file():
        raise RefereeError(f"{sums} not found: refusing to run an unverified referee suite")
    listed: dict[Path, str] = {}
    for n, line in enumerate(sums.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            raise RefereeError(f"SHA256SUMS line {n} is malformed: {line!r}")
        name = parts[1].strip().lstrip("*").replace("\\", "/")
        name = name[len("referee/"):] if name.startswith("referee/") else name
        rel = Path(name)
        if rel.is_absolute() or ".." in rel.parts:
            raise RefereeError(f"SHA256SUMS line {n}: path escapes the referee dir: {name!r}")
        listed[rel] = parts[0].lower()
    for rel, want in listed.items():
        f = referee_dir / rel
        if not f.is_file():
            raise RefereeError(f"referee file {rel.as_posix()} listed in SHA256SUMS is missing")
        if _content_sha(f) != want:
            raise RefereeError(f"referee file {rel.as_posix()}: SHA256SUMS mismatch (frozen suite "
                               "changed); refusing to run")
    for f in sorted(referee_dir.rglob("*.py")):
        rel = f.relative_to(referee_dir)
        if "__pycache__" in rel.parts:
            continue
        if rel not in listed:
            raise RefereeError(f"referee file {rel.as_posix()} is not listed in SHA256SUMS")
    return sorted(listed)


def sums_digest(referee_dir: Path) -> str:
    return _content_sha(Path(referee_dir) / "SHA256SUMS")


# ------------------------------------------------------------------ processes

def _base_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("CLSDD_CLAUDE_TOKEN", "PYTHONPATH", "REFEREE_BASE_URL",
                                "REFEREE_MARKERS_OUT")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _popen_kw() -> dict:
    if _IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.2)  # a live localhost listener accepts at once
        if s.connect_ex(("127.0.0.1", port)) == 0:
            return False
    try:
        with socket.socket() as s:
            s.bind(("127.0.0.1", port))
    except OSError:
        return False
    return True


def _wait_port_free(port: int, timeout: float = PORT_FREE_TIMEOUT_S) -> None:
    deadline = time.monotonic() + timeout
    while not _port_free(port):
        if time.monotonic() > deadline:
            raise RefereeError(f"port {port} still in use {timeout}s after killing the app tree; "
                               "the next referee file would not get a fresh app")
        time.sleep(0.2)


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:  # never taskkill a dead pid: Windows may have reused it
        claude_run._kill_tree(proc)  # taskkill /F /T (killpg on POSIX): the whole tree
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        raise RefereeError(f"app process {proc.pid} did not exit after kill") from None


def _wait_healthy(proc: subprocess.Popen, port: int, timeout: float) -> str | None:
    """None when GET /health returns 200; otherwise why the app is not usable."""
    url = f"http://127.0.0.1:{port}/health"
    deadline = time.monotonic() + timeout
    last = "no response"
    while True:
        if proc.poll() is not None:
            return f"app exited with code {proc.returncode} before becoming healthy"
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return None
                last = f"HTTP {r.status}"
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
        except (urllib.error.URLError, OSError) as e:
            last = str(getattr(e, "reason", e))
        if time.monotonic() > deadline:
            return f"app not healthy at {url} after {timeout:g}s (last: {last})"
        time.sleep(0.2)


def run_captured(cmd: list[str], cwd: Path, env: dict, timeout: float) -> tuple[int | None, str]:
    """Run cmd with output to a temp file; on timeout kill the whole tree and return
    (None, output so far). A surviving grandchild holding a pipe cannot block us."""
    import tempfile
    with tempfile.TemporaryFile() as buf:
        p = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=buf,
                             stderr=subprocess.STDOUT, **_popen_kw())
        try:
            code: int | None = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            claude_run._kill_tree(p)
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            code = None
        buf.seek(0)
        return code, buf.read().decode("utf-8", errors="replace")


def remove_tree(path: Path) -> str:
    """rmtree; '' on success, else a warning naming the directory left behind."""
    shutil.rmtree(path, ignore_errors=True)
    if Path(path).exists():
        msg = f"temp dir {path} could not be fully removed"
        print(f"warning: {msg}")
        return msg
    return ""


def _tail(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")[-_DETAILS_MAX:]


# ------------------------------------------------------------------ pytest and junit

def _pytest_cmd(python: Path, ini: Path, rootdir: Path, args: list[str]) -> list[str]:
    return [str(python), "-m", "pytest", *args, "-q", "-p", "no:cacheprovider",
            "-p", "referee_plugin", "-c", str(ini), "--rootdir", str(rootdir)]


def _collect(python: Path, work: Path, ini: Path, files: list[str], env: dict, tmp: Path) -> dict:
    out = tmp / "markers.json"
    env = {**env, "REFEREE_MARKERS_OUT": str(out), "REFEREE_BASE_URL": "http://127.0.0.1:9"}
    code, text = run_captured(_pytest_cmd(python, ini, work, ["--collect-only", *files]), work,
                              env, COLLECT_TIMEOUT_S)
    if code is None:
        raise RefereeError(f"referee collection timed out after {COLLECT_TIMEOUT_S:g}s")
    if code == 5:
        return {}
    if code != 0 or not out.is_file():
        raise RefereeError(f"referee collection failed (pytest exit {code}):\n"
                           + "\n".join(text.strip().splitlines()[-20:]))
    raw = json.loads(out.read_text(encoding="utf-8"))
    tests = {}
    for nodeid, m in raw.items():
        specs = [s for s in m.get("spec") or [] if s is not None]
        if not specs:
            raise RefereeError(f"referee test {nodeid} has no spec marker")
        spec_num(specs[0])
        for x in m.get("superseded_by") or []:
            spec_num(x, "superseded_by")
        acs = list(dict.fromkeys(a for a in m.get("ac") or [] if a))
        tests[nodeid] = {"spec": specs[0], "ac": ";".join(acs),
                         "superseded_by": list(m.get("superseded_by") or [])}
    return tests


def junit_key(nodeid: str) -> tuple[str, str]:
    """(classname, name) as pytest's junitxml writes them for this node id."""
    path, bracket, params = nodeid.partition("[")
    names = path.split("::")
    names[0] = re.sub(r"\.py$", "", names[0].replace("/", "."))
    names[-1] += bracket + params
    return ".".join(names[:-1]), names[-1]


_RANK = {"failure": 3, "error": 2, "skipped": 1}
_OUTCOME = {"failure": "fail", "error": "error", "skipped": "skip"}


def parse_junit(path: Path) -> dict[tuple[str, str], tuple[str, str, str]]:
    """{(classname, name): (outcome, message, details)}; a test case with several result
    elements (e.g. a failure plus a teardown error) takes the worst: fail > error > skip."""
    found: dict[tuple[str, str], tuple[int, str, str, str]] = {}
    for tc in ET.parse(path).getroot().iter("testcase"):
        key = (tc.get("classname", ""), tc.get("name", ""))
        best = found.get(key, (0, "pass", "", ""))
        for child in tc:
            rank = _RANK.get(child.tag)
            if rank and rank > best[0]:
                best = (rank, _OUTCOME[child.tag], child.get("message") or "",
                        (child.text or "")[-_DETAILS_MAX:])
        found[key] = best
    return {k: v[1:] for k, v in found.items()}


# ------------------------------------------------------------------ the stage

def run_stage(code_dir: Path, stage: str, out: Path, *, repo: Path = REPO,
              referee_dir: Path | None = None, python: Path | None = None,
              seed: Path | None = None, tmp_root: Path = TMP_ROOT,
              health_timeout: float = HEALTH_TIMEOUT_S,
              pytest_timeout: float = PYTEST_TIMEOUT_S) -> list[RefRow]:
    """Run the referee tests applicable at `stage` against `code_dir` (a snapshot's code/).
    Writes rows.json, meta.json, junit-<file>.xml, pytest-<file>.txt, app-<file>.log to `out`."""
    spec_num(stage, "stage")
    repo = Path(repo).resolve()
    # absolute: pytest and the app run with other cwds (a relative out/ lost the junit report)
    referee_dir = Path(referee_dir).resolve() if referee_dir else repo / "referee"
    listed = verify_sums(referee_dir)
    python = Path(python) if python else ensure_venv(repo, ARM_VENV)
    seed = Path(seed).resolve() if seed else repo / "skeleton" / "seed" / "org.json"
    code_dir, out = Path(code_dir).resolve(), Path(out).resolve()
    kind = "regression" if stage in REGRESSION_STAGES else "spec"
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tmp_root) / f"referee-{secrets.token_hex(4)}"
    tmp.mkdir(parents=True)
    rows: list[RefRow] = []
    try:
        work = tmp / "referee"
        for rel in listed:
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(referee_dir / rel, work / rel)
        ini = tmp / "pytest.ini"
        ini.write_text("[pytest]\n", encoding="utf-8")
        plugin = tmp / "plugin"
        plugin.mkdir()
        shutil.copyfile(Path(__file__).with_name("referee_plugin.py"), plugin / "referee_plugin.py")
        env = {**_base_env(), "PYTHONPATH": str(plugin)}
        is_test = [r for r in listed if re.fullmatch(r"test_.*\.py|.*_test\.py", r.name)]
        nested = [r.as_posix() for r in is_test if len(r.parts) != 1]
        if nested:
            raise RefereeError("referee test files must be top-level in referee/: "
                               + ", ".join(nested))
        files = sorted(r.as_posix() for r in is_test)
        tests = _collect(python, work, ini, files, env, tmp) if files else {}
        if not tests:
            raise RefereeError(f"referee suite {referee_dir} collected zero tests: refusing to "
                               "record an empty result")
        by_file: dict[str, list[str]] = {}
        for nodeid, m in tests.items():
            if applicable(m, stage):
                by_file.setdefault(nodeid.split("::")[0], []).append(nodeid)
        for i, (fname, nodeids) in enumerate(sorted(by_file.items())):
            stem = Path(fname).stem
            rows += _run_file(code_dir, seed, python, work, ini, env, tmp / f"app-{i}", out, stem,
                              nodeids, tests, stage, kind, health_timeout, pytest_timeout)
    finally:
        leftover = remove_tree(tmp)
    (out / "rows.json").write_text(json.dumps([asdict(r) for r in rows], indent=1),
                                   encoding="utf-8")
    (out / "meta.json").write_text(json.dumps({
        "stage": stage, "stage_kind": kind, "code_dir": str(code_dir), "python": str(python),
        "referee_sums_sha256": sums_digest(referee_dir), "tests": len(rows),
        "tmp_not_removed": leftover or None,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=2),
        encoding="utf-8")
    return rows


def _run_file(code_dir: Path, seed: Path, python: Path, work: Path, ini: Path, env: dict,
              run_dir: Path, out: Path, stem: str, nodeids: list[str], tests: dict, stage: str,
              kind: str, health_timeout: float, pytest_timeout: float) -> list[RefRow]:
    def row(nodeid: str, outcome: str, notes: str = "", message: str = "", details: str = "") -> RefRow:
        m = tests[nodeid]
        return RefRow(stage, nodeid, nodeid.split("::")[0], m["spec"], m["ac"], outcome, kind,
                      notes, message, details)

    app_log = out / f"app-{stem}.log"
    if not (code_dir / "app").is_dir():
        app_log.write_text(f"no app/ in {code_dir}\n", encoding="utf-8")
        return [row(n, "app-start-failure", f"no app/ in the code snapshot {code_dir}")
                for n in nodeids]
    shutil.copytree(code_dir / "app", run_dir / "app", ignore=_IGNORE)
    (run_dir / "seed").mkdir()
    shutil.copyfile(seed, run_dir / "seed" / "org.json")
    (run_dir / "data").mkdir()
    db = run_dir / "data" / "referee.db"  # fresh per file: the dir is new
    port = _free_port()
    app_env = {k: v for k, v in env.items() if k != "PYTHONPATH"}
    with open(app_log, "wb") as logf:
        proc = subprocess.Popen([str(python), "-m", "app", "--port", str(port), "--db", str(db),
                                 "--seed", "seed/org.json"], cwd=str(run_dir), env=app_env,
                                stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                                **_popen_kw())
        died = None
        try:
            why = _wait_healthy(proc, port, health_timeout)
            if why is None:
                rows = _run_pytest(python, work, ini, env, port, out, stem, nodeids, row,
                                   pytest_timeout)
                if proc.poll() is not None:
                    died = f"app exited with code {proc.returncode} during the run"
        finally:
            _stop(proc)
    _wait_port_free(port)
    if why is not None:
        details = _tail(app_log)
        return [row(n, "app-start-failure", why, details=details) for n in nodeids]
    if died:
        for r in rows:
            r.notes = "; ".join(filter(None, [r.notes, died]))
    return rows


def _run_pytest(python, work, ini, env, port, out, stem, nodeids, row, timeout) -> list[RefRow]:
    junit = out / f"junit-{stem}.xml"
    if junit.exists():
        junit.unlink()
    log = out / f"pytest-{stem}.txt"
    cmd = _pytest_cmd(python, ini, work, [*nodeids, "--junitxml", str(junit)])
    with open(log, "wb") as f:
        p = subprocess.Popen(cmd, cwd=str(work), env={**env, "REFEREE_BASE_URL":
                                                      f"http://127.0.0.1:{port}"},
                             stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                             **_popen_kw())
        try:
            code = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            claude_run._kill_tree(p)
            p.wait(timeout=10)
            return [row(n, "error", f"pytest timed out after {timeout:g}s (tree killed)",
                        details=_tail(log)) for n in nodeids]
    if not junit.is_file():
        return [row(n, "error", f"no junit report (pytest exit {code})", details=_tail(log))
                for n in nodeids]
    try:
        results = parse_junit(junit)
    except ET.ParseError as e:
        return [row(n, "error", f"junit report unreadable ({e}; pytest exit {code})",
                    details=_tail(log)) for n in nodeids]
    rows = []
    for n in nodeids:
        res = results.get(junit_key(n))
        if res is None:
            rows.append(row(n, "error", f"not in the junit report (pytest exit {code})",
                            details=_tail(log)))
        else:
            rows.append(row(n, res[0], message=res[1], details=res[2]))
    return rows
