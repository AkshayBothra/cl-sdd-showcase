"""Owner acceptance helpers: `serve` runs a delivered snapshot's app, `gate4` lists the 9 deliveries.

serve copies runs/<arm>/<n>/<SPEC>/code/app (and the seed) into a temp dir and starts it exactly as
the referee and the restart check do (referee._popen_kw, _wait_healthy, _stop); the committed
snapshot is never modified. Ctrl+C kills the process tree and deletes the temp dir."""
from __future__ import annotations

import json
import secrets
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from .env import ARM_VENV, _venv_python
from .referee import (HEALTH_TIMEOUT_S, REPO, _base_env, _free_port, _IGNORE, _popen_kw, _stop,
                      _tail, _wait_healthy, remove_tree)

GATE4_SPECS = ("SPEC-001", "SPEC-002", "SPEC-004")  # SPEC-003 excluded by the plan
GATE4_RUNS = (1, 2, 3)
GATE4_ARM = "clsdd"
IDENTITY_HEADER = "X-User-Id"  # skeleton/contracts/api.md section 4
# data/human-time.csv `task` vocabulary (harness/report.py refuses any other value). Matched
# case-insensitively with whitespace and hyphens ignored.
HUMAN_TASKS = {
    "gate1": "Gate 1 spec approval: shared by both arms (needs spec)",
    "gate4": "Gate 4 acceptance of one CL-SDD delivery: adoption cost (needs spec and run)",
    "adjudication": "classifying referee failures: evaluation cost",
    "referee-review": "reviewing the referee tests: evaluation cost",
    "report-review": "reviewing the report: evaluation cost",
    "other": "anything else (listed, not counted as gate time)",
}

CSV_HEADERS = {"acceptance.csv": "run,spec,decision,minutes,findings",
               "human-time.csv": "date,task,spec,run,minutes"}


def spec_dir(runs: Path, arm: str, run: int, spec: str) -> Path:
    return Path(runs) / arm / str(run) / spec


def acceptance_script(runs: Path, arm: str, run: int, spec: str) -> Path | None:
    """The acceptance script of the highest-numbered cycle that has one, else None."""
    cycles = spec_dir(runs, arm, run, spec) / "cycles"
    nums = sorted((int(p.name) for p in cycles.glob("*") if p.name.isdigit()), reverse=True)
    for n in nums:
        f = cycles / str(n) / "verification" / "acceptance-script.md"
        if f.is_file():
            return f
    return None


def describe_users(seed: Path) -> list[str]:
    try:
        users = json.loads(Path(seed).read_text(encoding="utf-8")).get("users") or []
    except (OSError, ValueError):
        return [f"(seed {seed} unreadable)"]
    out = []
    for u in users:
        role = f"reports to {u['manager_id']}" if u.get("manager_id") else "top of the chain"
        out.append(f"  {u.get('id')}  {u.get('name', '')}  ({role})  "
                   f"approval limit {u.get('approval_limit_usd')} USD")
    return out


def _say(msg: str) -> None:
    print(msg, flush=True)  # the owner may pipe or redirect: never sit in a buffer


def _wait_for_interrupt() -> None:
    while True:
        time.sleep(3600)


def serve(runs: Path, arm: str, run: int, spec: str, *, port: int | None = None,
          python: Path | None = None, seed: Path | None = None, tmp_root: Path | None = None,
          health_timeout: float = HEALTH_TIMEOUT_S, wait=_wait_for_interrupt, out=_say) -> int:
    runs = Path(runs)
    sdir = spec_dir(runs, arm, run, spec)
    code = sdir / "code"
    if not (code / "app").is_dir():
        out(f"no app/ in the snapshot {code}")
        return 2
    seed = Path(seed) if seed else REPO / "skeleton" / "seed" / "org.json"
    if (code / "seed" / "org.json").is_file():
        out(f"warning: ignoring the snapshot's own {code / 'seed' / 'org.json'}; "
            "serving with the referee seed")
    python = Path(python) if python else _venv_python(ARM_VENV)
    port = port or _free_port()
    work = Path(tempfile.mkdtemp(prefix=f"serve-{secrets.token_hex(3)}-", dir=tmp_root))
    proc = None
    old = _install_handlers()
    try:
        try:
            shutil.copytree(code / "app", work / "app", ignore=_IGNORE)
            (work / "seed").mkdir()
            shutil.copyfile(seed, work / "seed" / "org.json")
            (work / "data").mkdir()
            db = work / "data" / "serve.db"
            env = {k: v for k, v in _base_env().items() if k != "PYTHONPATH"}
            log = work / "app.log"
            with open(log, "wb") as f:
                proc = subprocess.Popen([str(python), "-m", "app", "--port", str(port), "--db",
                                         str(db), "--seed", "seed/org.json"], cwd=str(work),
                                        env=env, stdin=subprocess.DEVNULL, stdout=f,
                                        stderr=subprocess.STDOUT, **_popen_kw())
                why = _wait_healthy(proc, port, health_timeout)
                if why is not None:
                    _safe_stop(proc, out)
            if why is not None:
                out(f"app did not become healthy: {why}\n--- app output (tail) ---\n{_tail(log)}")
                return 1
            out(f"Serving {arm} run {run} {spec} at http://127.0.0.1:{port}")
            script = acceptance_script(runs, arm, run, spec)
            out(f"Acceptance script: {script if script else '(none found)'}")
            out(f"Seed in use: {seed}")
            out(f"Identity header: {IDENTITY_HEADER}: <user id>  (every endpoint except GET /health)")
            out("Seed users:")
            for line in describe_users(seed):
                out(line)
            out("Ctrl+C to stop.")
            wait()
            return 0
        except KeyboardInterrupt:
            out("interrupted; stopping the app")
            return 0
    finally:
        try:
            if proc is not None:
                _safe_stop(proc, out)
        finally:
            remove_tree(work)
            _restore_handlers(old)


def _safe_stop(proc, out) -> None:
    try:
        if proc.poll() is None:
            _stop(proc)
    except BaseException as e:  # never let a failed kill skip the temp-dir cleanup
        out(f"warning: could not stop the app (pid {proc.pid}): {e}")


def _raise_interrupt(signum, frame):
    raise KeyboardInterrupt


def _install_handlers() -> dict:
    """SIGBREAK (console close / Ctrl+Break on Windows) and SIGTERM act like Ctrl+C."""
    old = {}
    for name in ("SIGBREAK", "SIGTERM"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            old[sig] = signal.signal(sig, _raise_interrupt)
        except (ValueError, OSError):  # not the main thread
            pass
    return old


def _restore_handlers(old: dict) -> None:
    for sig, h in old.items():
        try:
            signal.signal(sig, h)
        except (ValueError, OSError):
            pass


def serve_command(runs: Path, arm: str, run: int, spec: str) -> str:
    cmd = f"python -m harness serve --arm {arm} --run {run} --spec {spec}"
    if Path(runs).resolve() != (REPO / "runs").resolve():
        cmd += f' --runs "{Path(runs)}"'
    return cmd


def gate4(runs: Path, data: Path, out=print) -> int:
    runs, data = Path(runs), Path(data)
    n = 0
    out("Gate 4 owner acceptance: 9 CL-SDD deliveries (SPEC-003 excluded by the plan)")
    for run in GATE4_RUNS:
        for spec in GATE4_SPECS:
            n += 1
            sdir = spec_dir(runs, GATE4_ARM, run, spec)
            script = acceptance_script(runs, GATE4_ARM, run, spec)
            try:
                fin = json.loads((sdir / "final.json").read_text(encoding="utf-8"))
                verdict = f"final_verdict={fin.get('final_verdict')} passed={fin.get('passed')}"
            except (OSError, ValueError):
                verdict = "final.json missing or unreadable"
            out(f"[ ] {n}. CL-SDD run {run} {spec}")
            out(f"      serve:  {serve_command(runs, GATE4_ARM, run, spec)}")
            out(f"      script: {script if script else '(none found)'}")
            out(f"      verdict: {verdict}")
    out("human-time.csv: one row per task, `minutes` a number. `task` must be one of "
        "(case-insensitive; spaces and hyphens ignored):")
    for task, meaning in HUMAN_TASKS.items():
        out(f"  {task:<15} {meaning}")
    data.mkdir(parents=True, exist_ok=True)
    for name, header in CSV_HEADERS.items():
        p = data / name
        if p.exists():
            out(f"kept existing {p}")
        else:
            p.write_text(header + "\n", encoding="utf-8", newline="\n")
            out(f"created {p}")
    return 0
