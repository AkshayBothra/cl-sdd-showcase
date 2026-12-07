"""Restart-persistence check (owner decision C2): one extra scored test per referee stage.

contracts/api.md section 1: `--db` "If it exists, its data is kept: expenses and their history
survive a restart with the same `--db`." SPEC-001's acceptance criteria have no persistence
criterion, so the row carries spec SPEC-001 and an empty ac (docs/restart-persistence.md).

Per stage, against the snapshot's app/ (start command of api.md section 1, cwd = a fresh copy):
  1. start the app on a fresh DB with the seed;
  2. POST /expenses as a seeded submitter (X-User-Id, api.md section 4) -> 201; from stage
     SPEC-002 on, POST /expenses/{id}/approve as the submitter's manager -> 200, status
     "approved" (SPEC-002 delta D6; 10.00 USD is below SPEC-004's two-approval threshold);
  3. GET /expenses/{id} as the submitter (the state before the restart); stop the app; the
     --db file (absent before the first start) must now exist and be non-empty;
  4. restart it on the SAME DB;
  5. GET /expenses/{id} again: the same Expense object, same status -> pass.
Outcome: pass | fail (a step's response was not as the contract says, or the object changed)
| app-start-failure (the first start never became healthy) | error (no usable seed users).
"""
from __future__ import annotations

import json
import secrets
import shutil
import subprocess
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

from .referee import (HEALTH_TIMEOUT_S, RefRow, _base_env, _free_port, _IGNORE, _popen_kw, _stop,
                      _tail, _wait_healthy, _wait_port_free, remove_tree, spec_num)

NODE_ID = "harness::restart_persistence"
SPEC, AC = "SPEC-001", ""
AMOUNT = "10.00"
APPROVE_FROM = 2  # SPEC-002 adds approvals
EXPENSE = {"amount": AMOUNT, "currency": "USD", "category": "supplies",
           "description": "restart persistence check"}


class StepFailed(Exception):
    pass


def pick_users(seed: dict) -> tuple[str, str] | None:
    """(submitter, approver): the first seeded user whose manager may approve AMOUNT USD
    (approval_limit_usd >= AMOUNT); employees who manage nobody first, then seed order."""
    users = {u.get("id"): u for u in seed.get("users") or [] if isinstance(u, dict)}
    managers = {u.get("manager_id") for u in users.values()}
    for u in sorted(users.values(), key=lambda u: u.get("id") in managers):
        mgr = users.get(u.get("manager_id"))
        try:
            if mgr and Decimal(str(mgr.get("approval_limit_usd"))) >= Decimal(AMOUNT):
                return u["id"], mgr["id"]
        except ArithmeticError:
            continue
    return None


def _call(base: str, method: str, path: str, user: str, body: dict | None = None) -> tuple[int, object]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"X-User-Id": user, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except (urllib.error.URLError, OSError) as e:
        raise StepFailed(f"{method} {path}: no response ({getattr(e, 'reason', e)})") from None
    try:
        return status, json.loads(raw.decode("utf-8")) if raw else None
    except ValueError:
        return status, raw[:300].decode("utf-8", errors="replace")


def _expect(what: str, got: tuple[int, object], status: int) -> object:
    if got[0] != status:
        raise StepFailed(f"{what}: expected {status}, got {got[0]} {str(got[1])[:300]}")
    return got[1]


def check(code_dir: Path, stage: str, out: Path, *, python: Path, seed: Path,
          tmp_root: Path, health_timeout: float = HEALTH_TIMEOUT_S,
          stage_kind: str = "spec") -> RefRow:
    """Run the check; write <out>/restart-persistence.log (app output and steps)."""
    out.mkdir(parents=True, exist_ok=True)
    log = out / "restart-persistence.log"
    steps: list[str] = []

    def row(outcome: str, notes: str = "", message: str = "") -> RefRow:
        log.write_text("\n".join(steps) + "\n", encoding="utf-8")
        details = _tail(log)
        return RefRow(stage, NODE_ID, "harness", SPEC, AC, outcome, stage_kind, notes,
                      message, details)

    approve = spec_num(stage, "stage") >= APPROVE_FROM
    try:
        users = pick_users(json.loads(Path(seed).read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        users, steps = None, [f"seed unreadable: {e}"]
    if users is None:
        return row("error", "no seeded user whose manager may approve "
                   f"{AMOUNT} USD in {seed}: check not run")
    submitter, approver = users
    if not (Path(code_dir) / "app").is_dir():
        return row("app-start-failure", f"no app/ in the code snapshot {code_dir}")
    work = Path(tmp_root) / f"restart-{secrets.token_hex(4)}"
    work.mkdir(parents=True)
    try:
        shutil.copytree(Path(code_dir) / "app", work / "app", ignore=_IGNORE)
        (work / "seed").mkdir()
        shutil.copyfile(seed, work / "seed" / "org.json")
        (work / "data").mkdir()
        db = work / "data" / "restart.db"
        env = {k: v for k, v in _base_env().items() if k != "PYTHONPATH"}

        def start(n: int):
            port = _free_port()
            f = open(work / f"app-{n}.log", "wb")
            proc = subprocess.Popen([str(python), "-m", "app", "--port", str(port), "--db",
                                     str(db), "--seed", "seed/org.json"], cwd=str(work), env=env,
                                    stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                    **_popen_kw())
            return proc, port, f

        def stop(proc, port, f):
            try:
                _stop(proc)
            finally:
                f.close()
            _wait_port_free(port)
            steps.append(f"--- app output (port {port}) ---")
            steps.append((work / f"app-{proc_n[proc]}.log").read_text(encoding="utf-8",
                                                                         errors="replace")[-3000:])

        proc_n: dict = {}
        proc, port, f = start(1)
        proc_n[proc] = 1
        try:
            why = _wait_healthy(proc, port, health_timeout)
            if why is not None:
                stop(proc, port, f)
                return row("app-start-failure", why)
            base = f"http://127.0.0.1:{port}"
            try:
                created = _expect("POST /expenses", _call(base, "POST", "/expenses", submitter,
                                                          EXPENSE), 201)
                eid = created.get("id") if isinstance(created, dict) else None
                if not isinstance(eid, int) or isinstance(eid, bool):
                    raise StepFailed(f"POST /expenses: no integer id in {str(created)[:300]}")
                steps.append(f"created expense {eid} as {submitter}")
                if approve:
                    got = _expect(f"POST /expenses/{eid}/approve",
                                  _call(base, "POST", f"/expenses/{eid}/approve", approver, {}), 200)
                    if not isinstance(got, dict) or got.get("status") != "approved":
                        raise StepFailed(f"approve by {approver}: status is not approved: "
                                         f"{str(got)[:300]}")
                    steps.append(f"approved expense {eid} as {approver}")
                before = _expect(f"GET /expenses/{eid} before restart",
                                 _call(base, "GET", f"/expenses/{eid}", submitter), 200)
                want = "approved" if approve else "pending"
                if not isinstance(before, dict) or before.get("status") != want:
                    raise StepFailed(f"GET before restart: status is not {want}: {str(before)[:300]}")
            except StepFailed as e:
                steps.append(str(e))
                stop(proc, port, f)
                return row("fail", "before the restart", str(e))
        except BaseException:
            if proc.poll() is None:
                _stop(proc)
            raise
        stop(proc, port, f)
        # the DB did not exist before the first start: the app must have created and written it
        if not db.is_file() or db.stat().st_size == 0:
            msg = (f"--db {db} is {'empty' if db.is_file() else 'missing'} after the expense was "
                   "stored: the app does not keep its data in the --db file")
            steps.append(msg)
            return row("fail", "app did not use --db", msg)
        steps.append(f"stopped; {db.name} holds {db.stat().st_size} bytes; restarting on the same DB")
        proc, port, f = start(2)
        proc_n[proc] = 2
        try:
            why = _wait_healthy(proc, port, health_timeout)
            if why is not None:
                stop(proc, port, f)
                return row("fail", "app did not restart on the same DB", why)
            try:
                after = _expect(f"GET /expenses/{eid} after restart",
                                _call(f"http://127.0.0.1:{port}", "GET", f"/expenses/{eid}",
                                      submitter), 200)
            except StepFailed as e:
                steps.append(str(e))
                stop(proc, port, f)
                return row("fail", "expense not found after the restart", str(e))
        except BaseException:
            if proc.poll() is None:
                _stop(proc)
            raise
        stop(proc, port, f)
        if after != before:
            msg = f"expense changed across the restart: before {before} after {after}"
            steps.append(msg)
            return row("fail", "state not persisted", msg[:2000])
        steps.append(f"expense {eid} identical after the restart (status {before.get('status')})")
        return row("pass")
    finally:
        left = remove_tree(work)
        if left:
            steps.append(left)
