"""Resumable runners for the baseline and CL-SDD arms.

Snapshot layout (under <snapshots_root>/<arm>/<run>/, default <repo>/runs):
  run.json                        workspace id, runs-map entry, model/budget/timeout, specs
  .done/run                       the whole run is complete (workspace removed)
  <ID>/.done/<step>               JSON marker per completed step; a rerun skips these steps.
                                  `commit` = checkpoint after the step, `seq` = order, `session` =
                                  the counted session row, `sessions_count` = rows existing then
  <ID>/sessions/<k>-<role>.json   one record per agent session attempt (infra retries included)
  <ID>/logs/                      claude_run prompt / raw JSON / session.json per session
  <ID>/cycles/<c>/                CL-SDD only: trace.txt, verify-<a>.txt, verification/, cycle.json
  <ID>/cycles/<c>/transcripts/    every session's transcript jsonl, archived before the config
                                  dir is recreated: session-NNN/ (builder, fix, baseline; cycle 1
                                  for baseline) and verify-<a>/ (the verifier inside cl-sdd
                                  verify), each with transcripts.json and audit.json
  CONTAMINATED.json               the out-of-bounds audit found a contaminated session: the run
                                  is aborted and never resumed
  <ID>/code/                      app/, tests/ and spec.diff (git diff <spec start>..HEAD)
  <ID>/final.json                 outcome of the spec (sessions, cycles, verdict)
  <ID>/events.jsonl               append-only log: rollbacks, discarded partial steps, harness errors
A session row not named by any marker is either an infra/verifier retry (flagged in the row),
an `interrupted: true` verifier row salvaged from an uncommitted manifest, or superseded: written
by a step that was interrupted and rerun (listed in that discarded-partial-step event).
Nothing recorded is ever overwritten: session files are created exclusively, and a cycle file
left by an interrupted step is renamed (<name>.interrupted-<n>) before the step reruns.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import audit as oob
from . import claude_run, isolation, secrets_scan, workspace
from .claude_run import CONFIG_ROOT
from .env import ARM_VENV, ensure_venv
from .workspace import LeakError

REPO = Path(__file__).resolve().parent.parent
SPECS = ("SPEC-001", "SPEC-002", "SPEC-003", "SPEC-004")
DEFAULT_CLSDD_REPO = Path(r"C:\Workspaces\CD-SDD")
# Temp root for `cl-sdd verify`: its blind workspace (the verifier's cwd) is created by
# tempfile, i.e. under %TEMP% in the user's home by default, whose ancestors hold ~/.claude
# (Claude would load ~/.claude/CLAUDE.md as an ancestor memory file). Keep it neutral.
TMP_ROOT = Path(r"C:\work-tmp")
# Ledger ruling "T2 SPEC-003 verify mode" (.superpowers/sdd/.../progress.md): SPEC-003 is Tier 1
# but is verified white-box, because its criteria are about the test suite, which a black-box
# verifier cannot see.
WHITE_BOX_SPECS = frozenset({"SPEC-003"})
CYCLE_CAP = {1: 2, 2: 3, 3: 3}
VERIFIER_RETRIES = 2  # controller ruling R2: a verify with no verdict is retried twice, then stop  # Global Constraints: Tier 1 -> 2 verify cycles, Tier 2 -> 3
_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")


class HarnessError(Exception):
    """The run cannot continue without a human (recorded, never retried automatically)."""


class InfraExhausted(HarnessError):
    pass


class ContaminationError(HarnessError):
    """A session touched the showcase repo or a referee path: the arm run is aborted."""


@dataclass(frozen=True)
class Settings:
    specs: tuple[str, ...] = SPECS
    clsdd_repo: Path = DEFAULT_CLSDD_REPO
    model: str = "claude-sonnet-5-5"   # Global Constraints, identical in both arms
    budget: float = 5.0
    timeout_s: int = 1800
    config_root: Path = CONFIG_ROOT
    venv: Path = ARM_VENV
    harness_dir: Path | None = None       # runs map dir; default <repo>/.harness
    snapshots_root: Path | None = None    # default <repo>/runs
    specs_dir: Path | None = None         # spec source, a dir named `specs`; default <repo>/specs
    gate_file: Path | None = None         # owner's Gate 1 table; default <repo>/docs/gates/gate-1.md
    tmp_root: Path = TMP_ROOT
    data_dir: Path | None = None          # oob-access.csv; default <snapshots_root>/../data
    max_infra_retries: int = 5
    # test-only hooks; production leaves both None
    guard_stop_at: Path | None = None     # limit guard's ancestor search (pytest tmp lives in ~)
    verifier_cmd: list[str] | None = field(default=None)  # replaces "claude" in the verifier adapter


@dataclass
class _Ctx:
    arm: str
    run: int
    repo: Path
    s: Settings
    ws: Path
    run_dir: Path

    @property
    def harness_dir(self) -> Path:
        return Path(self.s.harness_dir) if self.s.harness_dir else self.repo / ".harness"

    @property
    def specs_dir(self) -> Path:
        return Path(self.s.specs_dir) if self.s.specs_dir else self.repo / "specs"

    @property
    def data_dir(self) -> Path:
        if self.s.data_dir:
            return Path(self.s.data_dir)
        return Path(self.s.snapshots_root).parent / "data" if self.s.snapshots_root \
            else self.repo / "data"

    def guard_kw(self) -> dict:
        return {"repo": self.repo, "stop_at": self.s.guard_stop_at, "arm": self.arm,
                "clsdd_repo": self.s.clsdd_repo if self.arm == "clsdd" else None,
                "harness_dir": self.harness_dir}


# ------------------------------------------------------------------ small helpers

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _event(spec_dir: Path, kind: str, **data) -> None:
    spec_dir.mkdir(parents=True, exist_ok=True)
    with open(spec_dir / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": _now(), "event": kind, **data}) + "\n")


def _done(spec_dir: Path, step: str) -> dict | None:
    f = spec_dir / ".done" / step
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def _session_rows(spec_dir: Path) -> list[tuple[int, str, dict]]:
    sdir = spec_dir / "sessions"
    rows = [(int(f.name.split("-")[0]), f.name, json.loads(f.read_text(encoding="utf-8")))
            for f in sdir.glob("*.json")] if sdir.is_dir() else []
    return sorted(rows)


def _mark(spec_dir: Path, step: str, data: dict) -> dict:
    """Write .done/<step>. `seq` orders the markers; `sessions_count` is the number of session
    rows that existed when the step completed. A marker's `session` names the counted row;
    rows numbered above the last marker's `sessions_count` that no later marker names were
    written by an interrupted step and are superseded (listed in a discarded-partial-step
    event, never deleted)."""
    d = spec_dir / ".done"
    d.mkdir(parents=True, exist_ok=True)
    seq = 1 + max((json.loads(f.read_text(encoding="utf-8")).get("seq", 0) for f in d.iterdir()
                   if f.is_file()), default=0)
    data = {**data, "seq": seq, "sessions_count": len(_session_rows(spec_dir))}
    (d / step).write_text(json.dumps({**data, "at": _now()}, indent=2), encoding="utf-8")
    return data


def _last_marker(spec_dir: Path) -> dict | None:
    d = spec_dir / ".done"
    markers = [json.loads(f.read_text(encoding="utf-8")) for f in d.iterdir()
               if f.is_file()] if d.is_dir() else []
    return max(markers, key=lambda m: m.get("seq", 0), default=None)


def _preserve(path: Path) -> None:
    """Rename a file/dir left by an interrupted step instead of overwriting it."""
    if not path.exists():
        return
    n = 1
    while (alt := path.with_name(f"{path.name}.interrupted-{n}")).exists():
        n += 1
    path.rename(alt)


def _write_new(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8") as f:  # exclusive: never overwrite a record
        f.write(text)


def _git(ws: Path, *args: str) -> str:
    return workspace._git(ws, *args)


def _head(ws: Path) -> str:
    return _git(ws, "rev-parse", "HEAD").strip()


def _commit(ws: Path) -> str:
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "--allow-empty", "-m", "checkpoint")
    return _head(ws)


def _rollback(ws: Path, commit: str) -> None:
    _git(ws, "reset", "-q", "--hard", commit)
    _git(ws, "clean", "-q", "-fd")


def _ensure_clean(ctx: _Ctx, spec_dir: Path, step: str) -> str:
    """Return the commit the step starts from: the commit of the last completed step's marker.
    A dirty tree, or a HEAD past that commit (a crash between a step's checkpoint commit and its
    marker), is an interrupted step: reset to the marker's commit, as for an infra rollback, and
    record the orphan commit and the superseded session rows in events.jsonl."""
    last = _last_marker(spec_dir)
    head = _head(ctx.ws)
    expected = last.get("commit") if last else None
    target = expected or head
    status = _git(ctx.ws, "status", "--porcelain")
    orphan = head if head != target else None
    if status.strip() or orphan:
        known = last.get("sessions_count", 0) if last else 0
        superseded = [name for k, name, r in _session_rows(spec_dir)
                      if k > known and not (r.get("infra_retry") or r.get("verifier_retry")
                                            or r.get("interrupted"))]
        _event(spec_dir, "discarded-partial-step", step=step, reset_to=target,
               orphan_commit=orphan, status=status, superseded_sessions=superseded)
        _rollback(ctx.ws, target)
    return target


def _token() -> str:
    token = os.environ.get("CLSDD_CLAUDE_TOKEN")
    if not token:
        sys.exit("CLSDD_CLAUDE_TOKEN is not set: export a Claude OAuth token before a real run")
    return token


def _session_env(ctx: _Ctx, fresh: bool = False) -> dict[str, str]:
    """The env claude_run.run gives a session in this workspace (same config dir and venv)."""
    cfg = Path(ctx.s.config_root) / ctx.ws.name
    if fresh:
        cfg = claude_run._fresh_config_dir(ctx.s.config_root, ctx.ws.name)
    return claude_run.build_env(ctx.repo, _token(), cfg, ctx.s.venv, _tmp(ctx))


def _tmp(ctx: _Ctx) -> Path:
    """The arm temp dir every session and cl-sdd call gets as TEMP/TMP."""
    tmp = Path(ctx.s.tmp_root) / ctx.ws.name
    tmp.mkdir(parents=True, exist_ok=True)
    return tmp


def _check_ancestors(path: Path, stop_at: Path | None) -> None:
    """Same rule as workspace.guard section 2, for the verifier's temp workspace root."""
    stop = Path(stop_at).resolve() if stop_at else None
    for anc in [Path(path).resolve(), *Path(path).resolve().parents]:
        if stop is not None and anc == stop:
            break
        for name in ("CLAUDE.md", "AGENTS.md", ".claude"):
            if (anc / name).exists():
                raise LeakError(f"ancestor {anc} of the verifier temp root holds {name}")


def _cl_sdd(ws: Path, args: list[str], env: dict[str, str]) -> tuple[int, str]:
    """Run the workspace's installed cl-sdd with Git Bash; stdout and stderr interleaved."""
    r = subprocess.run([workspace.git_bash(), "scripts/cl-sdd", *args], cwd=str(ws), env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    # LF only: the text is written back in text mode (CRLF on Windows) and quoted in fix prompts
    return r.returncode, r.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")


def _load_spec(clsdd_repo: Path):
    tools = str(Path(clsdd_repo) / "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    from cl_sdd.spec import load_spec
    return load_spec


def verify_flags(root: Path, spec_id: str, clsdd_repo: Path = DEFAULT_CLSDD_REPO) -> tuple[list[str], int]:
    """(`cl-sdd verify` flags, cycle cap) from the spec's Risk Tier."""
    spec = _load_spec(clsdd_repo)(Path(root), spec_id)
    m = re.match(r"\s*Tier\s*(\d)", spec.tier)
    if not m or int(m.group(1)) not in CYCLE_CAP:
        raise HarnessError(f"{spec_id}: unrecognised Risk Tier {spec.tier!r}")
    tier = int(m.group(1))
    black_box = tier == 1 and spec_id not in WHITE_BOX_SPECS
    return (["--black-box"] if black_box else []), CYCLE_CAP[tier]


# ------------------------------------------------------------------ records

_APP_START_RE = re.compile(
    r"^cl-sdd verify: app (?:exited with code -?\d+ before becoming healthy"
    r"|not healthy at http://\S+ after [\d.]+s)", re.M)


def app_start_failure(output: str) -> bool:
    """True if `cl-sdd verify --black-box` exited 2 because the delivered app did not start or
    never became healthy (cl_sdd.appctl.AppError raised by running_app)."""
    return bool(_APP_START_RE.search(output))


def _record(spec_dir: Path, role: str, cycle: int, **fields) -> str:
    sdir = spec_dir / "sessions"
    sdir.mkdir(parents=True, exist_ok=True)
    k = len(list(sdir.glob("*.json"))) + 1
    name = f"{k}-{role}.json"
    _write_new(sdir / name, json.dumps({"role": role, "cycle": cycle, **fields}, indent=2))
    return name


# ------------------------------------------------------------------ transcript audit

def _audit(ctx: _Ctx, archive: Path, manifest: dict, cfg: Path) -> tuple[dict, list]:
    """Audit an archived transcript; (session-record fields, accesses)."""
    files = [archive / f for f in manifest["files"]]
    allowed = [ctx.ws, Path(ctx.s.venv), Path(ctx.s.tmp_root), Path(cfg)]
    accesses = oob.audit_files(files, ctx.repo, allowed, ctx.ws)
    fields = {"transcripts": archive.as_posix(), "transcript_files": len(files),
              "transcript_found": bool(manifest.get("session_found")),
              "transcript_note": manifest.get("note"),
              "audited": bool(files),  # False: no transcript, nothing could be audited
              "contaminated": any(a.classification == "contaminated" for a in accesses),
              "oob_outside": sum(a.classification == "outside" for a in accesses),
              "isolation_problems": isolation.remote_settings_problems(cfg)}
    return fields, accesses


def _append_oob(path: Path, rows: list[dict]) -> None:
    import csv
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.is_file()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=oob.COLUMNS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerows(rows)


def _after_audit(ctx: _Ctx, spec_dir: Path, step: str, cycle: int, name: str, archive: Path,
                 fields: dict, accesses: list, completed: bool) -> None:
    """Write audit.json and the oob-access.csv rows for a recorded session; then fail closed:
    contamination aborts the run (CONTAMINATED.json blocks any resume), a non-empty
    remote-settings.json or a completed session without its transcript stops it."""
    rows = [{"arm": ctx.arm, "run": ctx.run, "spec": spec_dir.name, "cycle": cycle,
             "session": name, "tool": a.tool, "path": a.path,
             "classification": a.classification} for a in accesses]
    (archive / "audit.json").write_text(json.dumps({
        "session": name, "cycle": cycle, "step": step, "cwd": str(ctx.ws),
        "allowed": [str(ctx.ws), str(ctx.s.venv), str(ctx.s.tmp_root),
                    str(Path(ctx.s.config_root) / ctx.ws.name)],
        "accesses": rows}, indent=2), encoding="utf-8")
    if rows:
        _append_oob(ctx.data_dir / "oob-access.csv", rows)
    if fields["contaminated"]:
        bad = [r["path"] for r in rows if r["classification"] == "contaminated"]
        _event(spec_dir, "contaminated", step=step, session=name, paths=bad[:20])
        ctx.run_dir.mkdir(parents=True, exist_ok=True)
        (ctx.run_dir / "CONTAMINATED.json").write_text(json.dumps({
            "at": _now(), "spec": spec_dir.name, "step": step, "session": name,
            "paths": bad}, indent=2), encoding="utf-8")
        raise ContaminationError(f"{ctx.arm} run {ctx.run} {spec_dir.name} {step}: session {name} "
                                 f"accessed the showcase repo or a referee path ({bad[:3]}); the "
                                 "run is aborted and marked contaminated (data/oob-access.csv)")
    if fields["isolation_problems"]:
        _event(spec_dir, "harness-error", step=step, reason="isolation",
               problems=fields["isolation_problems"])
        raise HarnessError(f"{spec_dir.name} {step}: isolation broken after session {name}: "
                           f"{fields['isolation_problems']}")
    if completed and not fields["transcript_found"]:
        _event(spec_dir, "harness-error", step=step, reason="transcript missing",
               note=fields["transcript_note"])
        raise HarnessError(f"{spec_dir.name} {step}: session {name} completed but its transcript "
                           f"was not found ({fields['transcript_note']}); it cannot be audited")


def _agent_step(ctx: _Ctx, spec_dir: Path, step: str, role: str, cycle: int, prompt: str) -> dict:
    base = _ensure_clean(ctx, spec_dir, step)
    sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    for attempt in range(1, ctx.s.max_infra_retries + 2):
        env = _session_env(ctx)
        workspace.guard(ctx.ws, prompt, env=env, **ctx.guard_kw())
        tdir = spec_dir / "cycles" / str(cycle) / "transcripts"
        _check_ancestors(_tmp(ctx), ctx.s.guard_stop_at)
        try:
            res = claude_run.run(prompt, ctx.ws, ctx.s.model, ctx.s.budget, ctx.s.timeout_s,
                                 spec_dir / "logs", repo=ctx.repo,
                                 config_root=ctx.s.config_root, venv=ctx.s.venv,
                                 transcript_dir=tdir, tmp_dir=_tmp(ctx))
        except secrets_scan.SecretFound as e:
            _event(spec_dir, "harness-error", step=step, reason="secret in transcript",
                   detail=str(e))
            raise HarnessError(f"{spec_dir.name} {step}: {e}") from None
        archive = tdir / res.raw_path.name[:-len("-raw.json")]
        fields, accesses = _audit(ctx, archive, res.transcripts, res.cfg_dir)
        fields["transcripts"] = archive.relative_to(spec_dir).as_posix()
        if res.config_error:  # not a delivery or a cycle: no session row, an event only
            _after_audit(ctx, spec_dir, step, cycle, "(config error)", archive, fields, accesses,
                         completed=False)  # whatever transcript exists is still audited
            _event(spec_dir, "harness-error", step=step, reason="config error",
                   result=res.result_text[:300])
            raise HarnessError(f"{spec_dir.name} {step}: the CLI cannot run this session "
                               f"(config error, not retried): {res.result_text[:300]}")
        name = _record(spec_dir, role, cycle, ok=res.ok, exit_code=res.exit_code,
                       infra_error=res.infra_error, infra_retry=res.infra_error,
                       cost_usd=res.cost_usd, duration_s=round(res.duration_s, 2),
                       num_turns=res.num_turns, session_id=res.session_id, prompt_sha256=sha,
                       model=ctx.s.model, raw_log=res.raw_path.relative_to(spec_dir).as_posix(),
                       attempt=attempt, **fields)
        _after_audit(ctx, spec_dir, step, cycle, name, archive, fields, accesses,
                     completed=res.ok)
        if res.infra_error:
            _event(spec_dir, "infra-rollback", step=step, session=name, attempt=attempt,
                   reset_to=base, result=res.result_text[:300])
            _rollback(ctx.ws, base)
            continue
        commit = _commit(ctx.ws)
        return _mark(spec_dir, step, {"session": name, "ok": res.ok, "commit": commit})
    _event(spec_dir, "harness-error", step=step, reason="infra retries exhausted")
    raise InfraExhausted(f"{spec_dir.name} {step}: infra error on {ctx.s.max_infra_retries + 1} "
                         "attempts; rerun the same command to resume")


def _trace_step(ctx: _Ctx, spec_dir: Path, spec: str, c: int) -> dict:
    step = f"c{c}-trace"
    _ensure_clean(ctx, spec_dir, step)
    cdir = spec_dir / "cycles" / str(c)
    cdir.mkdir(parents=True, exist_ok=True)
    code, out = _cl_sdd(ctx.ws, ["trace", spec], _session_env(ctx))
    _preserve(cdir / "trace.txt")
    _write_new(cdir / "trace.txt", out)
    if code not in (0, 1):
        _event(spec_dir, "harness-error", step=step, exit=code)
        raise HarnessError(f"cl-sdd trace {spec} exit {code} (usage/config error); output in "
                           f"{cdir / 'trace.txt'}; fix and rerun to resume")
    commit = _commit(ctx.ws)
    return _mark(spec_dir, step, {"exit": code, "commit": commit})


def _salvage_verification(ctx: _Ctx, spec_dir: Path, spec: str, c: int, why: str) -> None:
    """Before anything resets the workspace: copy uncommitted verifier output out of it.

    cl-sdd writes specs/<ID>/verification/ untracked; until the step's checkpoint commit it
    exists only in the workspace. A manifest whose session is not yet recorded becomes a
    `verifier` row flagged `interrupted: true`, so the spend is never lost."""
    rel = f"specs/{spec}/verification"
    vdir = ctx.ws / rel
    if not vdir.is_dir() or not _git(ctx.ws, "status", "--porcelain", "--", rel).strip():
        return
    cdir = spec_dir / "cycles" / str(c)
    n = 1
    while (dest := cdir / f"verification.interrupted-{n}").exists():
        n += 1
    shutil.copytree(vdir, dest)
    row = None
    mf = dest / "manifest.json"
    m = None
    if mf.is_file():
        try:
            m = json.loads(mf.read_text(encoding="utf-8"))
        except ValueError:
            m = None
    known_ids = {r.get("session_id") for _, _, r in _session_rows(spec_dir)}
    if isinstance(m, dict) and (m.get("session_id") or m.get("cost_usd") is not None) \
            and m.get("session_id") not in known_ids:
        row = _record(spec_dir, "verifier", c, ok=True, exit_code=None, infra_error=False,
                      infra_retry=False, interrupted=True, cost_usd=m.get("cost_usd"),
                      duration_s=m.get("duration_s"), num_turns=None,
                      session_id=m.get("session_id"), prompt_sha256=m.get("prompt_sha256"),
                      model=m.get("model"), raw_log=f"cycles/{c}/{dest.name}/manifest.json",
                      mode=m.get("mode"), verdict=m.get("verdict"),
                      agent_verdict=m.get("agent_verdict"))
    _event(spec_dir, "salvaged-verification", reason=why, cycle=c, copied_to=dest.name,
           interrupted_session=row)


def _verify_step(ctx: _Ctx, spec_dir: Path, spec: str, c: int, flags: list[str]) -> dict:
    step = f"c{c}-verify"
    _salvage_verification(ctx, spec_dir, spec, c, "uncommitted output found at step start")
    base = _ensure_clean(ctx, spec_dir, step)
    cdir = spec_dir / "cycles" / str(c)
    cdir.mkdir(parents=True, exist_ok=True)
    vdir = ctx.ws / "specs" / spec / "verification"
    mpath = vdir / "manifest.json"
    vprompt = (ctx.ws / "tools" / "cl_sdd" / "prompts" / "verifier.md").read_text(encoding="utf-8")
    tmp = Path(ctx.s.tmp_root) / ctx.ws.name
    infra_n = verifier_n = 0
    attempt = 0
    while True:
        attempt += 1
        env = _session_env(ctx, fresh=True)
        tmp.mkdir(parents=True, exist_ok=True)
        env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
        _check_ancestors(tmp, ctx.s.guard_stop_at)
        workspace.guard(ctx.ws, vprompt, env=env, **ctx.guard_kw())
        old = mpath.read_bytes() if mpath.is_file() else None
        code, out = _cl_sdd(ctx.ws, ["verify", spec, *flags], env)
        out_name = f"verify-{len(list(cdir.glob('verify-*.txt'))) + 1}.txt"
        _write_new(cdir / out_name, out)
        # the verifier session ran inside cl-sdd verify with this env: its transcript is under
        # <CLAUDE_CONFIG_DIR>/projects/<slug of its blind workspace in tmp_root>/<session>.jsonl
        new_bytes = mpath.read_bytes() if mpath.is_file() else None
        fresh = new_bytes is not None and new_bytes != old
        vsid = json.loads(new_bytes.decode("utf-8")).get("session_id") if fresh else None
        cfg = Path(env["CLAUDE_CONFIG_DIR"])
        archive = cdir / "transcripts" / out_name[:-len(".txt")]
        if archive.exists():
            _preserve(archive)
        try:
            manifest = claude_run.archive_transcripts(cfg, archive, vsid, redact=_token())
        except secrets_scan.SecretFound as e:
            _event(spec_dir, "harness-error", step=step, reason="secret in transcript",
                   detail=str(e))
            raise HarnessError(f"{spec} {step}: {e}") from None
        vfields, vaccesses = _audit(ctx, archive, manifest, cfg)
        vfields["transcripts"] = archive.relative_to(spec_dir).as_posix()
        if code == 2 and "--black-box" in flags and app_start_failure(out):
            # Controller ruling R1: the delivered app did not start -> a failed cycle, not infra.
            # No verifier session ran; anything archived is still audited.
            _after_audit(ctx, spec_dir, step, c, "(no verifier session)", archive, vfields,
                         vaccesses, completed=False)
            _event(spec_dir, "app-start-failure", step=step, output=out_name)
            commit = _commit(ctx.ws)
            return _mark(spec_dir, step, {"exit": code, "verdict": "Fail", "agent_verdict": None,
                                          "mode": "black-box", "failed_acs": "all",
                                          "reason": "app-start-failure", "output": out_name,
                                          "session": None, "commit": commit})
        if code not in (0, 1):
            _after_audit(ctx, spec_dir, step, c, "(no session record)", archive, vfields,
                         vaccesses, completed=False)
            _event(spec_dir, "harness-error", step=step, exit=code, output=out_name)
            raise HarnessError(f"cl-sdd verify {spec} exit {code} (usage/config/app error); output "
                               f"in {cdir / out_name}; fix and rerun to resume")
        if fresh:  # a fresh manifest: the verifier completed
            m = json.loads(new_bytes.decode("utf-8"))
            _preserve(cdir / "verification")
            shutil.copytree(vdir, cdir / "verification")
            name = _record(spec_dir, "verifier", c, ok=True, exit_code=code, infra_error=False,
                           infra_retry=False, verifier_retry=False, cost_usd=m.get("cost_usd"),
                           duration_s=m.get("duration_s"), num_turns=None,
                           session_id=m.get("session_id"), prompt_sha256=m.get("prompt_sha256"),
                           model=m.get("model"), raw_log=f"cycles/{c}/{out_name}",
                           mode=m.get("mode"), verdict=m.get("verdict"),
                           agent_verdict=m.get("agent_verdict"), attempt=attempt, **vfields)
            _after_audit(ctx, spec_dir, step, c, name, archive, vfields, vaccesses, completed=True)
            commit = _commit(ctx.ws)
            return _mark(spec_dir, step, {"exit": code, "verdict": m.get("verdict"),
                                          "agent_verdict": m.get("agent_verdict"),
                                          "mode": m.get("mode"), "output": out_name,
                                          "session": name, "commit": commit})
        if code == 0:
            _after_audit(ctx, spec_dir, step, c, "(no session record)", archive, vfields,
                         vaccesses, completed=False)
            _event(spec_dir, "harness-error", step=step, reason="exit 0 without a fresh manifest")
            raise HarnessError(f"cl-sdd verify {spec} exit 0 but wrote no fresh manifest.json")
        # exit 1 and no fresh manifest: the verifier session itself failed
        failed = [ln for ln in out.splitlines() if "verifier agent failed" in ln]
        if any(claude_run.CONFIG_RE.search(ln) for ln in failed):
            _after_audit(ctx, spec_dir, step, c, "(no session record)", archive, vfields,
                         vaccesses, completed=False)
            _event(spec_dir, "harness-error", step=step, reason="config error",
                   result="\n".join(failed)[:300])
            raise HarnessError(f"{spec} {step}: the verifier session cannot run (config error, "
                               f"not retried): {' '.join(failed)[:300]}")
        infra = any(claude_run._INFRA_RE.search(ln) for ln in failed)
        name = _record(spec_dir, "verifier", c, ok=False, exit_code=code, infra_error=infra,
                       infra_retry=infra, verifier_retry=not infra, cost_usd=None,
                       duration_s=None, num_turns=None, session_id=None, prompt_sha256=None,
                       model=ctx.s.model, raw_log=f"cycles/{c}/{out_name}", mode=None,
                       verdict=None, agent_verdict=None, attempt=attempt, **vfields)
        _after_audit(ctx, spec_dir, step, c, name, archive, vfields, vaccesses, completed=False)
        _salvage_verification(ctx, spec_dir, spec, c, f"before rollback after {out_name}")
        if infra:
            infra_n += 1
            if infra_n > ctx.s.max_infra_retries:
                _event(spec_dir, "harness-error", step=step, reason="infra retries exhausted")
                raise InfraExhausted(f"{spec} {step}: infra error on {infra_n} verify attempts; "
                                     "rerun the same command to resume")
            _event(spec_dir, "infra-rollback", step=step, session=name, attempt=attempt,
                   reset_to=base, output=out_name)
        else:
            # Controller ruling R2: no verdict without infra (no report, timeout, budget):
            # retried up to VERIFIER_RETRIES times, never counted as a builder cycle.
            verifier_n += 1
            if verifier_n > VERIFIER_RETRIES:
                _event(spec_dir, "harness-error", step=step, reason="verifier gave no verdict",
                       attempts=verifier_n, output=out_name)
                raise HarnessError(f"{spec} {step}: the verifier gave no verdict on {verifier_n} "
                                   f"attempts (last output {cdir / out_name}); manual review "
                                   "needed, then rerun to resume")
            _event(spec_dir, "verifier-retry", step=step, session=name, attempt=attempt,
                   output=out_name)
        _rollback(ctx.ws, base)


def _fix_prompt(spec_dir: Path, spec: str, c: int, t: dict, v: dict | None) -> str:
    cdir = spec_dir / "cycles" / str(c)
    parts = [claude_run.load_prompt("fix", spec).rstrip(), "",
             f"## Output of `cl-sdd trace {spec}` (exit {t['exit']})", "", "```text",
             (cdir / "trace.txt").read_text(encoding="utf-8").rstrip(), "```", ""]
    if t["exit"] != 0:
        parts += ["## verification/report.md", "", "(verification not run: trace failed)"]
    elif v is not None and v.get("reason") == "app-start-failure":
        out = (cdir / v["output"]).read_text(encoding="utf-8").rstrip()
        parts += ["## verification/report.md", "",
                  "(no report: the app did not start or never became healthy, so every "
                  "acceptance criterion failed)", "",
                  f"## Output of `cl-sdd verify {spec} --black-box`", "", "```text", out, "```"]
    else:
        parts += ["## verification/report.md", "",
                  (cdir / "verification" / "report.md").read_text(encoding="utf-8").rstrip()]
    return "\n".join(parts) + "\n"


def _snapshot(ws: Path, spec_dir: Path, start: str, final: dict) -> None:
    code = spec_dir / "code"
    if code.exists():  # partial copy from an interrupted snapshot step
        shutil.rmtree(code)
    code.mkdir(parents=True)
    for d in ("app", "tests"):
        if (ws / d).is_dir():
            shutil.copytree(ws / d, code / d, ignore=_IGNORE)
    r = subprocess.run([*workspace._GIT, "-C", str(ws), "-c", "core.quotepath=off", "diff",
                        f"{start}..HEAD"], capture_output=True)
    if r.returncode != 0:
        raise HarnessError(f"git diff failed: {r.stderr.decode(errors='replace')}")
    (code / "spec.diff").write_bytes(r.stdout)
    (spec_dir / "final.json").write_text(json.dumps(final, indent=2), encoding="utf-8")


# ------------------------------------------------------------------ per-spec flows

def _start_spec(ctx: _Ctx, spec_dir: Path, spec: str) -> str:
    d = _done(spec_dir, "start")
    if d:
        return d["commit"]
    _ensure_clean(ctx, spec_dir, "start")
    if not (ctx.ws / "specs" / spec).is_dir():
        workspace.add_spec(ctx.ws, spec, repo=ctx.repo, harness_dir=ctx.harness_dir,
                           specs_dir=ctx.s.specs_dir, arm=ctx.arm,
                           clsdd_repo=ctx.s.clsdd_repo if ctx.arm == "clsdd" else None,
                           gate_file=ctx.s.gate_file)
    return _mark(spec_dir, "start", {"commit": _head(ctx.ws)})["commit"]


def _baseline_spec(ctx: _Ctx, spec_dir: Path, spec: str, start: str) -> None:
    s = _done(spec_dir, "session") or _agent_step(
        ctx, spec_dir, "session", "baseline", 1, claude_run.load_prompt("baseline", spec))
    _snapshot(ctx.ws, spec_dir, start, {"arm": "baseline", "spec": spec, "session": s["session"],
                                        "session_ok": s["ok"], "commit": _head(ctx.ws)})
    _mark(spec_dir, "snapshot", {"commit": _head(ctx.ws)})


def _clsdd_spec(ctx: _Ctx, spec_dir: Path, spec: str, start: str) -> None:
    # tier from the frozen spec source, never the agent-writable workspace copy
    # (load_spec reads <root>/specs/<ID>, so the root is the spec source's parent)
    flags, cap = verify_flags(ctx.specs_dir.parent, spec, ctx.s.clsdd_repo)
    _done(spec_dir, "c1-build") or _agent_step(
        ctx, spec_dir, "c1-build", "builder", 1, claude_run.load_prompt("builder", spec))
    c = 1
    while True:
        t = _done(spec_dir, f"c{c}-trace") or _trace_step(ctx, spec_dir, spec, c)
        v = None
        if t["exit"] == 0:
            v = _done(spec_dir, f"c{c}-verify") or _verify_step(ctx, spec_dir, spec, c, flags)
        passed = t["exit"] == 0 and v is not None and v.get("verdict") == "Pass"
        cyc = spec_dir / "cycles" / str(c) / "cycle.json"
        if not cyc.exists():
            _write_new(cyc, json.dumps({
                "cycle": c, "trace_exit": t["exit"], "verify_exit": v and v["exit"],
                "verdict": v and v.get("verdict"), "agent_verdict": v and v.get("agent_verdict"),
                "mode": v and v.get("mode"), "failed_acs": v and v.get("failed_acs"),
                "reason": v and v.get("reason"), "passed": passed}, indent=2))
        if passed or c >= cap:
            break
        c += 1
        _done(spec_dir, f"c{c}-fix") or _agent_step(
            ctx, spec_dir, f"c{c}-fix", "fix", c, _fix_prompt(spec_dir, spec, c - 1, t, v))
    _snapshot(ctx.ws, spec_dir, start, {
        "arm": "clsdd", "spec": spec, "cycles": c, "cap": cap, "passed": passed,
        "verify_flags": flags, "final_trace_exit": t["exit"],
        "final_verdict": v and v.get("verdict"), "commit": _head(ctx.ws)})
    _mark(spec_dir, "snapshot", {"commit": _head(ctx.ws)})


# ------------------------------------------------------------------ run level

def _map_entries(arm: str, run: int, runs_root: Path, harness_dir: Path) -> list[dict]:
    root = Path(runs_root).resolve()
    return [e for e in workspace._load_map(harness_dir).values()
            if e.get("arm") == arm and e.get("run") == run
            and Path(e["workspace"]).resolve().parent == root]


def _use_fake_verifier(ws: Path, cmd: list[str]) -> None:
    """Test hook: point the verifier adapter's binary at a fake (production never calls this)."""
    cfg = ws / "cl-sdd.config.toml"
    text, n = re.subn(r'^(claude-code = \[)"claude"',
                      lambda m: m.group(1) + ", ".join(json.dumps(x) for x in cmd),
                      cfg.read_text(encoding="utf-8"), flags=re.M)
    assert n == 1, "adapter argv not found in cl-sdd.config.toml"
    cfg.write_text(text, encoding="utf-8")
    _commit(ws)


def _clsdd_head(clsdd_repo: Path) -> str:
    return workspace._git(Path(clsdd_repo), "rev-parse", "HEAD").strip()


def _open_workspace(ctx: _Ctx, runs_root: Path) -> Path:
    entries = _map_entries(ctx.arm, ctx.run, runs_root, ctx.harness_dir)
    if len(entries) > 1:
        raise HarnessError(f"{ctx.arm} run {ctx.run}: {len(entries)} workspaces in the runs map")
    if entries:
        e = entries[0]
        ws = Path(e["workspace"])
        if not ws.is_dir():
            raise HarnessError(f"{ctx.arm} run {ctx.run} is incomplete but its workspace {ws} is "
                               "missing; not recreating it (that would break the spec chain)")
        if ctx.arm == "clsdd" and e.get("clsdd_commit") != _clsdd_head(ctx.s.clsdd_repo):
            raise HarnessError(f"CL-SDD repo moved from {e.get('clsdd_commit')} since this run "
                               "started; check it out at that commit to resume")
        return ws
    if ctx.run_dir.exists():
        raise HarnessError(f"{ctx.run_dir} holds recorded progress but the runs map has no "
                           f"workspace for {ctx.arm} run {ctx.run}; not recreating it")
    ws = workspace.create(ctx.arm, ctx.run, runs_root, [ctx.s.specs[0]], ctx.s.clsdd_repo,
                          repo=ctx.repo, harness_dir=ctx.harness_dir, specs_dir=ctx.s.specs_dir,
                          gate_file=ctx.s.gate_file)
    if ctx.arm == "clsdd" and ctx.s.verifier_cmd:
        _use_fake_verifier(ws, ctx.s.verifier_cmd)
    commit, dirty = harness_state(ctx.repo)
    data = workspace._load_map(ctx.harness_dir)
    entry = data[workspace._ws_id(ws)]
    entry.update(harness_commit=commit, harness_dirty=dirty,
                 claude_version=claude_run.cli_version())
    workspace._save_map(ctx.harness_dir, data)
    ctx.run_dir.mkdir(parents=True, exist_ok=True)
    _write_new(ctx.run_dir / "run.json", json.dumps({
        "arm": ctx.arm, "run": ctx.run, "workspace_id": workspace._ws_id(ws), "map_entry": entry,
        "model": ctx.s.model, "budget_usd": ctx.s.budget, "timeout_s": ctx.s.timeout_s,
        "specs": list(ctx.s.specs), "specs_dir": str(ctx.specs_dir),
        "max_infra_retries": ctx.s.max_infra_retries,
        "harness_commit": commit, "harness_dirty": dirty,
        "claude_version": claude_run.cli_version(), "started_at": _now()}, indent=2))
    return ws


def _repo_head(repo: Path) -> str | None:
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


# run outputs that legitimately change while the harness repo is otherwise clean
HARNESS_OUTPUTS = (".harness", "runs")


def harness_state(repo: Path) -> tuple[str | None, bool | None]:
    """(HEAD commit, dirty) of the harness repo; dirty ignores the run outputs (.harness/, runs/).
    (None, None) if repo is not a git repository."""
    head = _repo_head(repo)
    if head is None:
        return None, None
    r = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--", ".",
                        *[f":(exclude){d}" for d in HARNESS_OUTPUTS]],
                       capture_output=True, text=True)
    return head, bool(r.stdout.strip()) if r.returncode == 0 else None


def _cleanup(ctx: _Ctx, ws: Path) -> None:
    workspace.remove(ws, config_root=ctx.s.config_root)
    shutil.rmtree(Path(ctx.s.tmp_root) / ws.name, ignore_errors=True)


def _run_arm(arm: str, run: int, runs_root: Path, repo: Path, s: Settings | None) -> None:
    s = s or Settings()
    repo = Path(repo)
    if s.specs_dir and Path(s.specs_dir).name != "specs":
        raise HarnessError(f"specs dir {s.specs_dir} must be named `specs` (cl_sdd.spec.load_spec "
                           "reads <root>/specs/<ID>)")
    snaps = Path(s.snapshots_root) if s.snapshots_root else repo / "runs"
    run_dir = snaps / arm / str(run)
    ctx = _Ctx(arm, run, repo, s, Path(), run_dir)
    if (run_dir / "CONTAMINATED.json").is_file():
        raise ContaminationError(f"{arm} run {run} is marked contaminated ({run_dir / 'CONTAMINATED.json'}); "
                                 "it is never resumed")
    if (run_dir / ".done" / "run").is_file():
        for e in _map_entries(arm, run, runs_root, ctx.harness_dir):  # finish an interrupted cleanup
            if Path(e["workspace"]).exists():
                _cleanup(ctx, Path(e["workspace"]))
        return
    _token()
    ensure_venv(repo, s.venv)
    ctx.ws = _open_workspace(ctx, Path(runs_root))
    try:
        for spec in s.specs:
            spec_dir = run_dir / spec
            if _done(spec_dir, "snapshot"):
                continue
            start = _start_spec(ctx, spec_dir, spec)
            (_baseline_spec if arm == "baseline" else _clsdd_spec)(ctx, spec_dir, spec, start)
    except ContaminationError:
        _cleanup(ctx, ctx.ws)  # the run is over for good: workspace and config dir go
        raise
    (run_dir / ".done").mkdir(parents=True, exist_ok=True)
    (run_dir / ".done" / "run").write_text(json.dumps({"at": _now(), "workspace_removed": str(ctx.ws)}),
                                           encoding="utf-8")
    _cleanup(ctx, ctx.ws)


def contamination_marker(arm: str, run: int, repo: Path = REPO,
                         settings: Settings | None = None) -> Path | None:
    """<snapshots_root>/<arm>/<run>/CONTAMINATED.json if that run was aborted as contaminated."""
    s = settings or Settings()
    snaps = Path(s.snapshots_root) if s.snapshots_root else Path(repo) / "runs"
    f = snaps / arm / str(run) / "CONTAMINATED.json"
    return f if f.is_file() else None


def run_baseline(run: int, runs_root: Path, repo: Path = REPO, settings: Settings | None = None) -> None:
    """One baseline session per spec, 001 -> 004, chained in one workspace; resumable."""
    _run_arm("baseline", run, runs_root, repo, settings)


def run_clsdd(run: int, runs_root: Path, repo: Path = REPO, settings: Settings | None = None) -> None:
    """Builder, then trace / verify / fix cycles up to the tier cap, per spec; resumable."""
    _run_arm("clsdd", run, runs_root, repo, settings)
