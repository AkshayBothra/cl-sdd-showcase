"""Turn the arm snapshots under runs/ (and the referee results) into data/*.csv.

These CSVs are the study's evidence. Nothing is defaulted or dropped: a value that is missing
stays an empty cell and the row says why in `notes` (or, in referee.csv, an explicit row with an
empty test_id). Session-row semantics follow harness/arms.py: a row is `counted` when a
`.done/<step>` marker names it; `superseded` when a discarded-partial-step event lists it (the
union over events); retries and salvaged rows carry their own flags.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Iterable

from dataclasses import asdict

from . import arms, restart, workspace
from .audit import COLUMNS as OOB_COLUMNS
from .env import ARM_VENV, ensure_venv
from .referee import (REGRESSION_STAGES, TMP_ROOT, RefereeError, _base_env, remove_tree,
                      run_captured, run_stage, verify_sums)

FINAL_SPEC = "SPEC-004"
NON_PASS = ("fail", "error", "app-start-failure", "skip")
_SPEC_DIR_RE = re.compile(r"SPEC-\d{3}")
_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")
_load_spec = arms._load_spec

TOKEN_COLUMNS = ["input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                 "output_tokens"]

COLUMNS = {
    "sessions.csv": ["arm", "run", "spec", "role", "cycle", "ok", "infra_retry", "cost_usd",
                     "duration_s", "num_turns", "session_id",
                     "counted", "superseded", "verifier_retry", "interrupted",
                     "contaminated", "audited", "secret_redacted", *TOKEN_COLUMNS,
                     "tokens_source"],
    "verify.csv": ["arm", "run", "spec", "cycle", "mode", "verdict", "agent_verdict", "failed_acs",
                   "deliverable_hash", "failed_acs_count", "unverified_acs", "notes",
                   "contaminated"],
    "referee.csv": ["arm", "run", "stage", "test_id", "spec", "ac", "outcome", "stage_kind",
                    "notes", "contaminated"],
    "size.csv": ["arm", "run", "spec", "app_loc", "test_loc", "test_count",
                 "adversarial_test_count", "adversarial_test_loc", "notes"],
    "mutation.csv": ["arm", "run", "total", "killed", "timeouts", "catch_rate", "notes"],
    "mutation-green.csv": ["arm", "run", "total", "killed", "timeouts", "catch_rate",
                           "excluded_tests", "excluded_files", "collected_full", "collected_scored",
                           "notes"],
    "referee-sensitivity.csv": ["arm", "run", "index", "file", "line", "op", "description",
                                "killed", "failing_tests", "notes"],
    "referee-sensitivity-summary.csv": ["arm", "run", "mutants", "killed", "kill_rate",
                                        "app_start_failures", "start_failures_confirmed",
                                        "baseline_clean", "notes"],
    "adjudication.csv": ["arm", "run", "stage", "test_id", "spec", "ac", "outcome", "defect_id",
                         "classification", "severity", "notes"],
    "oob-access.csv": OOB_COLUMNS,
}


class MutationSetupError(Exception):
    pass


# ------------------------------------------------------------------ tree walking

def _runs(runs_root: Path) -> list[tuple[str, int, Path]]:
    out = []
    root = Path(runs_root)
    if not root.is_dir():
        return out
    for arm_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        for run_dir in arm_dir.iterdir():
            if run_dir.is_dir() and run_dir.name.isdigit():
                out.append((arm_dir.name, int(run_dir.name), run_dir))
    return sorted(out, key=lambda t: (t[0], t[1]))


def _specs(run_dir: Path) -> list[Path]:
    return sorted(p for p in run_dir.iterdir() if p.is_dir() and _SPEC_DIR_RE.fullmatch(p.name))


def _has_snapshot(spec_dir: Path) -> bool:
    return (spec_dir / ".done" / "snapshot").is_file() and (spec_dir / "code").is_dir()


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _markers(spec_dir: Path) -> list[dict]:
    d = spec_dir / ".done"
    return [_json(f) for f in sorted(d.iterdir()) if f.is_file()] if d.is_dir() else []


def _events(spec_dir: Path) -> list[dict]:
    f = spec_dir / "events.jsonl"
    if not f.is_file():
        return []
    return [json.loads(ln) for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _write_csv(path: Path, name: str, rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = COLUMNS[name]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({c: _cell(r.get(c)) for c in cols})


# ------------------------------------------------------------------ sessions.csv

_MODEL_USAGE_KEYS = {"input_tokens": "inputTokens",
                     "cache_creation_input_tokens": "cacheCreationInputTokens",
                     "cache_read_input_tokens": "cacheReadInputTokens",
                     "output_tokens": "outputTokens"}


def _usage(spec_dir: Path, record: dict) -> dict:
    """The four token counts of the whole session: the raw JSON's `modelUsage` summed over all
    models (logs/session-NNN-raw.json, named by the record's raw_log). The raw `usage` block is
    NOT used: it covers only the final turn of a multi-turn session. Absent (no raw_log, not JSON
    as after a timeout, no modelUsage, or a non-integer count): None, an empty cell, never 0."""
    out = dict.fromkeys(TOKEN_COLUMNS)
    rel = record.get("raw_log")
    if not rel:
        return out
    try:
        raw = _json(spec_dir / rel)
    except (OSError, ValueError):
        return out
    mu = raw.get("modelUsage") if isinstance(raw, dict) else None
    if not isinstance(mu, dict) or not mu or not all(isinstance(v, dict) for v in mu.values()):
        return out
    for c, k in _MODEL_USAGE_KEYS.items():
        vals = [v.get(k) for v in mu.values()]
        if all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            out[c] = sum(vals)
    return out


def transcript_tokens(jsonl_paths: Iterable[Path]) -> dict | None:
    """The four token counts summed over the distinct `message.id` values of an archived session
    transcript (every assistant message is written on several lines with the same id and the same
    `message.usage`, so lines are deduplicated by id). Pass every jsonl of the session: subagent
    transcripts, if a session has any, are separate files with their own message ids, so summing
    across files covers them (the archived runs hold none). None if no message carries usage, or
    if any message lacks one of the four counts (unknown, never a silent 0)."""
    seen: dict[str, dict] = {}
    for path in jsonl_paths:
        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for ln in lines:
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            msg = ev.get("message") if isinstance(ev, dict) else None
            usage = msg.get("usage") if isinstance(msg, dict) else None
            mid = msg.get("id") if isinstance(msg, dict) else None
            if isinstance(usage, dict) and isinstance(mid, str) and mid:
                seen.setdefault(mid, usage)
    if not seen:
        return None
    out = dict.fromkeys(TOKEN_COLUMNS, 0)
    for usage in seen.values():
        for c in TOKEN_COLUMNS:
            v = usage.get(c)
            if not isinstance(v, int) or isinstance(v, bool):
                return None  # a missing or malformed count is unknown, never a silent 0
            out[c] += v
    return out


def _session_transcript_tokens(spec_dir: Path, record: dict) -> dict | None:
    rel = record.get("transcripts")
    if not rel:
        return None
    d = spec_dir / rel
    return transcript_tokens(sorted(d.rglob("*.jsonl"))) if d.is_dir() else None


def tokens_validation(runs_root: Path) -> tuple[int, list[str]]:
    """(sessions with both raw (modelUsage) and transcript tokens, descriptions of those that disagree)."""
    compared, bad = 0, []
    for arm, run, rd in _runs(runs_root):
        for sd in _specs(rd):
            for _k, name, r in arms._session_rows(sd):
                raw = _usage(sd, r)
                if any(raw[c] is None for c in TOKEN_COLUMNS):
                    continue
                tr = _session_transcript_tokens(sd, r)
                if tr is None:
                    continue
                compared += 1
                if tr != raw:
                    bad.append(f"{arm} run {run} {sd.name} {name}: raw {raw} != transcript {tr}")
    return compared, bad


def tokens_check(runs_root: Path) -> int:
    """CLI body of `python -m harness tokens-check`: 0 if every comparable session matches."""
    compared, bad = tokens_validation(runs_root)
    print(f"tokens-check: {compared} sessions have both raw and transcript tokens; "
          f"{len(bad)} mismatch(es)")
    for b in bad:
        print("  MISMATCH " + b)
    if compared < 1:
        print("  nothing compared: the transcript source stays disabled")
    return 1 if bad or compared < 1 else 0


def sessions_rows(runs_root: Path) -> list[dict]:
    """One row per session record. Tokens come from the raw log (`raw`); failing that, from the
    archived transcript (`transcript`) for a session that ended normally (not interrupted, cost
    known: a timed-out session stays empty). The transcript source is used only if it matches
    the raw log on every session that has both; on any mismatch it is off for every row."""
    rows, pending = [], []
    for arm, run, rd in _runs(runs_root):
        for sd in _specs(rd):
            counted = {m.get("session") for m in _markers(sd)} - {None}
            superseded: set[str] = set()
            for ev in _events(sd):
                if ev.get("event") == "discarded-partial-step":
                    superseded |= set(ev.get("superseded_sessions") or [])
            for _k, name, r in arms._session_rows(sd):
                usage = _usage(sd, r)
                row = {
                    "arm": arm, "run": run, "spec": sd.name, "role": r.get("role"),
                    "cycle": r.get("cycle"), "ok": r.get("ok"),
                    "infra_retry": bool(r.get("infra_retry")), "cost_usd": r.get("cost_usd"),
                    "duration_s": r.get("duration_s"), "num_turns": r.get("num_turns"),
                    "session_id": r.get("session_id"), "counted": name in counted,
                    "superseded": name in superseded,
                    # agent rows never carry these flags: they are verifier-only (arms.py)
                    "verifier_retry": bool(r.get("verifier_retry")),
                    "interrupted": bool(r.get("interrupted")),
                    "contaminated": bool(r.get("contaminated")),
                    # absent in records made before the audit existed: an empty cell
                    "audited": r.get("audited"),
                    "secret_redacted": bool(r.get("secret_redacted")),
                    "tokens_source": "", **usage}
                if any(v is not None for v in usage.values()):
                    row["tokens_source"] = "raw"
                elif (not r.get("interrupted") and r.get("cost_usd") not in (None, "")):
                    pending.append((row, sd, r))
                rows.append(row)
    if pending:
        compared, bad = tokens_validation(runs_root)
        if bad or compared < 1:
            print(f"WARNING: {len(bad)} mismatch(es) among {compared} compared session(s) "
                  "(need >= 1 compared and 0 mismatches): transcript tokens NOT used; "
                  "see `python -m harness tokens-check`", file=sys.stderr)
        else:
            for row, sd, r in pending:
                tr = _session_transcript_tokens(sd, r)
                if tr is not None:
                    row.update(tr)
                    row["tokens_source"] = "transcript"
    return rows


# ------------------------------------------------------------------ verify.csv

# the AC id, then end of cell or a separator ("AC1 — `GET /health` ..." from a real verifier)
_AC_CELL_RE = re.compile(r"(?:SPEC-\d{3}-)?AC(\d+)(?!\w)", re.I)
_FIELD_AC_RE = re.compile(r"\bAC(\d+)\s*:\s*(Pass|Fail|Unverified)\b", re.I)


def _clean(cell: str) -> str:
    return cell.replace("\\*", "").replace("*", "").replace("`", "").strip()


def _row_cells(line: str) -> list[str]:
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") and not body.endswith("\\|") else body
    return re.split(r"(?<!\\)\|", body)


def classify_result(cell: str) -> str | None:
    """'fail' | 'pass' | 'unverified' for a per-criterion result cell, by word search after
    stripping non-alphanumerics (so `**FAIL**`, `❌ Fail`, `✗ failed`, `Not met` all read as
    fail); None when no category, or more than one, is found (e.g. `Partial`, `Pass/Fail`)."""
    words = " " + re.sub(r"[^a-z0-9]+", " ", cell.lower()).strip() + " "
    hits = set()
    if " fail" in words or " not met " in words:  # words are space-delimited
        hits.add("fail")
    if " unverified " in words or " not verified " in words:
        hits.add("unverified")
    if " pass" in words:
        hits.add("pass")
    return hits.pop() if len(hits) == 1 else None


def parse_criteria(text: str) -> dict[str, tuple[str | None, str]] | None:
    """{AC#: (classification or None, raw result cell)} from report.md, in report order.

    Per-criterion table: any markdown table with a column whose header contains "result";
    rows whose first cell is `AC#` or `SPEC-###-AC#`. Fallback: the Appendix E field form
    `Result per criterion | AC1: Pass — ...`. None if neither form is present."""
    crit: dict[str, tuple[str | None, str]] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if not lines[i].strip().startswith("|"):
            i += 1
            continue
        block = []
        while i < len(lines) and lines[i].strip().startswith("|"):
            block.append(lines[i])
            i += 1
        header = [_clean(c).lower() for c in _row_cells(block[0])]
        col = next((k for k, h in enumerate(header) if "result" in h), None)
        if col is None or col == 0:
            continue
        for line in block[1:]:
            cells = _row_cells(line)
            m = _AC_CELL_RE.match(_clean(cells[0]))
            if not m:
                continue
            raw = _clean(cells[col]) if col < len(cells) else ""
            crit.setdefault(f"AC{int(m.group(1))}", (classify_result(raw), raw))
    if not crit:
        for line in lines:
            if "result per criterion" not in line.lower():
                continue
            for num, res in _FIELD_AC_RE.findall(line):
                crit.setdefault(f"AC{int(num)}", (classify_result(res), res))
    return crit or None


def parse_failed_acs(text: str) -> tuple[list[str], list[str]] | None:
    """(failed ACs, unverified ACs) as listed by parse_criteria; None if no table."""
    crit = parse_criteria(text)
    if crit is None:
        return None
    return ([a for a, (c, _) in crit.items() if c == "fail"],
            [a for a, (c, _) in crit.items() if c == "unverified"])


def _spec_acs(repo: Path, spec: str, clsdd_repo: Path) -> list[str] | None:
    try:
        return list(_load_spec(clsdd_repo)(repo, spec).acs)
    except Exception:  # noqa: BLE001 - recorded as a missing value with a note
        return None


def _ac_count(repo: Path, spec: str, clsdd_repo: Path) -> int | None:
    acs = _spec_acs(repo, spec, clsdd_repo)
    return None if acs is None else len(acs)


def _report_fields(text: str, verdict: str | None, spec_acs: list[str] | None,
                   spec: str) -> tuple[dict, list[str]]:
    """verify.csv fields from report.md text, with every doubt in notes. failed_acs_count is
    left empty unless the table is complete, fully recognised and consistent with the verdict."""
    crit = parse_criteria(text)
    if crit is None:
        return {}, ["report.md has no parseable per-criterion table: failed ACs unknown"]
    fails = [a for a, (c, _) in crit.items() if c == "fail"]
    unver = [a for a, (c, _) in crit.items() if c == "unverified"]
    unknown = [f"{a}={raw!r}" for a, (c, raw) in crit.items() if c is None]
    fields = {"failed_acs": ";".join(fails), "unverified_acs": ";".join(unver)}
    notes: list[str] = []
    trusted = True
    if unknown:
        notes.append("unrecognised result: " + ", ".join(unknown))
        trusted = False
    if spec_acs is None:
        notes.append(f"{spec} ACs not loadable from repo specs: table completeness unchecked")
        trusted = False
    else:
        missing = [a for a in spec_acs if a not in crit]
        extra = [a for a in crit if a not in spec_acs]
        if missing:
            notes.append("report table lacks: " + ";".join(missing))
            trusted = False
        if extra:
            notes.append("report table lists ACs not in the spec: " + ";".join(extra))
    if verdict == "Fail" and not fails:
        notes.append("verdict Fail but no failing criterion parsed"
                     + (f" (unverified: {';'.join(unver)})" if unver else ""))
        trusted = False
    if trusted:
        fields["failed_acs_count"] = len(fails)
    return fields, notes


def verify_rows(runs_root: Path, repo: Path, clsdd_repo: Path) -> list[dict]:
    rows = []
    for arm, run, rd in _runs(runs_root):
        for sd in _specs(rd):
            cyc_root = sd / "cycles"
            if not cyc_root.is_dir():
                continue
            for cdir in sorted((p for p in cyc_root.iterdir() if p.is_dir() and p.name.isdigit()),
                               key=lambda p: int(p.name)):
                row = {"arm": arm, "run": run, "spec": sd.name, "cycle": int(cdir.name)}
                notes: list[str] = []
                cj_path = cdir / "cycle.json"
                if not cj_path.is_file():
                    row["notes"] = "cycle incomplete: no cycle.json (run interrupted or in progress)"
                    rows.append(row)
                    continue
                cj = _json(cj_path)
                row.update(mode=cj.get("mode"), verdict=cj.get("verdict"),
                           agent_verdict=cj.get("agent_verdict"))
                manifest = cdir / "verification" / "manifest.json"
                if manifest.is_file():
                    row["deliverable_hash"] = _json(manifest).get("deliverable_hash")
                if cj.get("reason") == "app-start-failure":
                    row["failed_acs"] = "all"
                    row["failed_acs_count"] = _ac_count(repo, sd.name, clsdd_repo)
                    notes.append("app-start-failure: the delivered app did not start, no "
                                 "verifier ran, every criterion failed")
                    if row["failed_acs_count"] is None:
                        notes.append(f"AC count unavailable: {sd.name} not loadable from repo specs")
                elif cj.get("verdict") is None:
                    te = cj.get("trace_exit")
                    notes.append(f"verify not run: trace exit {te}" if te not in (0, None)
                                 else "no verdict recorded")
                else:
                    report = cdir / "verification" / "report.md"
                    if not report.is_file():
                        notes.append("report.md missing: failed ACs unknown")
                    else:
                        fields, more = _report_fields(
                            report.read_text(encoding="utf-8", errors="replace"),
                            cj.get("verdict"), _spec_acs(repo, sd.name, clsdd_repo), sd.name)
                        row.update(fields)
                        notes += more
                    if not manifest.is_file():
                        notes.append("manifest.json missing: deliverable hash unknown")
                row["notes"] = "; ".join(notes)
                rows.append(row)
    return rows


# ------------------------------------------------------------------ referee.csv

def contaminated_runs(runs_root: Path) -> dict[tuple[str, int], dict]:
    """{(arm, run): CONTAMINATED.json} for every arm run the audit aborted."""
    out = {}
    for arm, run, rd in _runs(runs_root):
        f = rd / "CONTAMINATED.json"
        if f.is_file():
            try:
                out[(arm, run)] = _json(f)
            except ValueError:
                out[(arm, run)] = {"note": "CONTAMINATED.json unreadable"}
    return out


def mark_contaminated(rows: list[dict], bad: dict) -> list[dict]:
    """Rows of a contaminated arm run stay, marked contaminated=true (ruling: the report
    excludes them with a note; nothing is dropped)."""
    for r in rows:
        r["contaminated"] = bool(r.get("contaminated")) or (r.get("arm"), r.get("run")) in bad
    return rows


def oob_rows(runs_root: Path) -> list[dict]:
    """data/oob-access.csv: every out-of-bounds access the per-session audits recorded
    (<spec>/cycles/<c>/transcripts/<session>/audit.json, written by harness/arms.py)."""
    rows = []
    for _arm, _run, rd in _runs(runs_root):
        for sd in _specs(rd):
            files = sorted(sd.glob("cycles/*/transcripts/*/audit.json"),
                           key=lambda f: (int(f.parts[-4]) if f.parts[-4].isdigit() else 0,
                                          f.parent.name))
            for f in files:
                rows += _json(f).get("accesses") or []
    return rows


def _raw_dir(out: Path, arm: str, run: int, stage: str) -> Path:
    return Path(out) / "referee-raw" / arm / str(run) / stage


def _stage_kind(stage: str) -> str:
    return "regression" if stage in REGRESSION_STAGES else "spec"


def referee_rows(runs_root: Path, out: Path) -> list[dict]:
    rows = []
    for arm, run, rd in _runs(runs_root):
        for sd in _specs(rd):
            stage = sd.name
            mark = {"arm": arm, "run": run, "stage": stage, "stage_kind": _stage_kind(stage)}
            raw = _raw_dir(out, arm, run, stage) / "rows.json"
            if not _has_snapshot(sd):
                rows.append({**mark, "notes": "no code snapshot for this stage (spec not "
                                              "completed): referee not run"})
            elif not raw.is_file():
                rows.append({**mark, "notes": "referee results missing (run `python -m harness "
                                              "analyze` without --skip-referee)"})
            else:
                got = _json(raw)
                if not got:
                    rows.append({**mark, "notes": "no referee tests applicable at this stage"})
                for r in got:
                    rows.append({"arm": arm, "run": run, **{k: r.get(k) for k in (
                        "stage", "test_id", "spec", "ac", "outcome", "stage_kind", "notes")},
                        "_raw": r})
    return rows


def run_referee_all(repo: Path, runs: Path | None = None, out: Path | None = None, *,
                    python: Path | None = None, referee_dir: Path | None = None,
                    tmp_root: Path = TMP_ROOT) -> None:
    """Run the referee at every completed stage of every run into <out>/referee-raw/."""
    repo = Path(repo)
    runs = Path(runs) if runs else repo / "runs"
    out = Path(out) if out else repo / "data"
    referee_dir = Path(referee_dir) if referee_dir else repo / "referee"
    verify_sums(referee_dir)  # refuse before any app starts
    python = Path(python) if python else ensure_venv(repo, ARM_VENV)
    for arm, run, rd in _runs(runs):
        for sd in _specs(rd):
            if not _has_snapshot(sd):
                print(f"referee: {arm} {run} {sd.name}: no code snapshot, skipped (noted in CSV)")
                continue
            dest = _raw_dir(out, arm, run, sd.name)
            if dest.exists():
                shutil.rmtree(dest)
            rows = run_stage(sd / "code", sd.name, dest, repo=repo, referee_dir=referee_dir,
                             python=python, tmp_root=tmp_root)
            # owner decision C2: one extra scored SPEC-001 test per stage (harness/restart.py)
            rows.append(restart.check(sd / "code", sd.name, dest, python=python,
                                      seed=repo / "skeleton" / "seed" / "org.json",
                                      tmp_root=tmp_root, stage_kind=_stage_kind(sd.name)))
            (dest / "rows.json").write_text(json.dumps([asdict(r) for r in rows], indent=1),
                                            encoding="utf-8")
            counts: dict[str, int] = {}
            for r in rows:
                counts[r.outcome] = counts.get(r.outcome, 0) + 1
            print(f"referee: {arm} {run} {sd.name}: {counts or 'no applicable tests'}")


# ------------------------------------------------------------------ size.csv

def count_loc(root: Path) -> int:
    n = 0
    for f in sorted(Path(root).rglob("*.py")):
        if "__pycache__" in f.parts:
            continue
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                n += 1
    return n


def _is_adversarial(rel_posix: str) -> bool:
    """A path under tests/ with an `adversarial` directory component (verifier-written)."""
    return "adversarial" in rel_posix.split("::")[0].split("/")[:-1]


def adversarial_loc(tests_dir: Path) -> int:
    return sum(count_loc(d) for d in sorted(Path(tests_dir).rglob("adversarial"))
               if d.is_dir() and not any(p.name == "adversarial" for p in d.parents))


def _test_count(code: Path, python: Path, seed: Path,
                tmp_root: Path) -> tuple[int | None, int | None, str]:
    """(collected tests, of which under an adversarial/ dir, note)."""
    if not (code / "tests").is_dir():
        return 0, 0, "no tests/ directory delivered"
    tmp = Path(tmp_root) / f"size-{secrets.token_hex(4)}"
    try:
        n, adv, note = _collect_count(code, python, seed, tmp)
    finally:
        left = remove_tree(tmp)
    return n, adv, "; ".join(filter(None, [note, left]))


def _collect_count(code: Path, python: Path, seed: Path,
                   tmp: Path) -> tuple[int | None, int | None, str]:
    tmp.mkdir(parents=True)
    for d in ("app", "tests"):
        if (code / d).is_dir():
            shutil.copytree(code / d, tmp / d, ignore=_IGNORE)
    (tmp / "seed").mkdir()
    if seed.is_file():
        shutil.copyfile(seed, tmp / "seed" / "org.json")
    rc, text = run_captured([str(python), "-m", "pytest", "tests", "--collect-only", "-q",
                             "-p", "no:cacheprovider"], tmp, _base_env(), 600)
    if rc is None:
        return None, None, "test collection timed out after 600s (tree killed)"
    if rc == 5:
        return 0, 0, "pytest collected no tests"
    m = re.search(r"^(\d+) tests? collected", text, re.M)
    ids = [ln.strip() for ln in text.splitlines() if "::" in ln and ln.strip().startswith("tests/")]
    if rc == 0 and m:
        n = int(m.group(1))
        if len(ids) != n:
            return n, None, (f"adversarial count unavailable: {len(ids)} node ids listed "
                             f"for {n} collected")
        return n, sum(_is_adversarial(i) for i in ids), ""
    last = text.strip().splitlines()[-1] if text.strip() else ""
    return None, None, f"test collection failed (pytest exit {rc}): {last}"


def size_rows(runs_root: Path, repo: Path, python: Path, tmp_root: Path) -> list[dict]:
    seed = Path(repo) / "skeleton" / "seed" / "org.json"
    rows = []
    for arm, run, rd in _runs(runs_root):
        for sd in _specs(rd):
            row = {"arm": arm, "run": run, "spec": sd.name}
            if not _has_snapshot(sd):
                row["notes"] = "no code snapshot (spec not completed)"
            else:
                code = sd / "code"
                row["app_loc"] = count_loc(code / "app") if (code / "app").is_dir() else 0
                row["test_loc"] = count_loc(code / "tests") if (code / "tests").is_dir() else 0
                row["test_count"], row["adversarial_test_count"], note = _test_count(
                    code, python, seed, tmp_root)
                row["adversarial_test_loc"] = (adversarial_loc(code / "tests")
                                               if (code / "tests").is_dir() else 0)
                missing = [f"no {d}/ directory delivered" for d in ("app",)
                           if not (code / d).is_dir()]
                row["notes"] = "; ".join(filter(None, [*missing, note]))
            rows.append(row)
    return rows


# ------------------------------------------------------------------ mutation.csv

def _install_clsdd(dest: Path, clsdd_repo: Path) -> None:
    r = subprocess.run([workspace.git_bash(), str(Path(clsdd_repo) / "scripts" / "install-cl-sdd.sh"),
                        str(dest)], capture_output=True, text=True)
    if r.returncode != 0:
        raise MutationSetupError(f"install-cl-sdd.sh exit {r.returncode}: "
                                 f"{(r.stdout + r.stderr).strip()[-300:]}")


def _invoke_mutate(copy: Path, env: dict[str, str]) -> tuple[int, str]:
    r = subprocess.run([workspace.git_bash(), "scripts/cl-sdd", "mutate", FINAL_SPEC],
                       cwd=str(copy), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return r.returncode, r.stdout.decode("utf-8", errors="replace")


def _build_sandbox(code_dir: Path, *, repo: Path, clsdd_repo: Path, python: Path,
                   base: Path) -> tuple[Path, dict[str, str]]:
    """The analysis copy under `base` (skeleton, the snapshot's app/ and tests/, repo specs and
    contract deltas, a fresh CL-SDD install, the standard config) and its env. Raises
    MutationSetupError when the CL-SDD install fails."""
    repo, code_dir = Path(repo), Path(code_dir)
    copy, tmp = base / "repo", base / "tmp"
    tmp.mkdir(parents=True)
    shutil.copytree(repo / "skeleton", copy, ignore=_IGNORE)
    shutil.rmtree(copy / "app")
    shutil.copytree(code_dir / "app", copy / "app", ignore=_IGNORE)
    if (code_dir / "tests").is_dir():
        shutil.copytree(code_dir / "tests", copy / "tests", ignore=_IGNORE)
    for spec in sorted(p.name for p in (repo / "specs").iterdir()
                       if p.is_dir() and _SPEC_DIR_RE.fullmatch(p.name)):
        workspace._copy_spec(copy, spec, repo)
    _install_clsdd(copy, clsdd_repo)
    (copy / "cl-sdd.config.toml").write_text(workspace._clsdd_config(Path(clsdd_repo)),
                                             encoding="utf-8")
    env = _base_env()
    env["PATH"] = str(Path(python).parent) + os.pathsep + env.get("PATH", "")
    env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
    return copy, env


def _mutate_and_score(copy: Path, env: dict[str, str], log: Path | None,
                      log_prefix: str = "") -> dict:
    """Run `cl-sdd mutate SPEC-004` in the copy and read mutation.json."""
    empty = {"total": None, "killed": None, "timeouts": None}
    code, output = _invoke_mutate(copy, env)
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a" if log_prefix else "w", encoding="utf-8") as f:
            f.write(f"{log_prefix}exit {code}\n{output}")
    tail = " | ".join(output.strip().splitlines()[-3:])
    if code != 0:
        return {**empty, "notes": f"cl-sdd mutate exit {code}: {tail}"}
    mj = copy / "specs" / FINAL_SPEC / "verification" / "mutation.json"
    if not mj.is_file():
        return {**empty, "notes": "cl-sdd mutate exit 0 but no mutation.json"}
    data = _json(mj)
    vals = {k: data.get(k) for k in ("total", "killed", "timeouts")}
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in vals.values()):
        return {**empty, "notes": f"mutation.json lacks integer total/killed/timeouts: {vals}"}
    return {**vals, "notes": ""}


def run_mutation(code_dir: Path, *, repo: Path, clsdd_repo: Path, python: Path,
                 tmp_root: Path = TMP_ROOT, log: Path | None = None) -> dict:
    """`cl-sdd mutate SPEC-004` on an analysis copy of a final snapshot. The copy holds the
    skeleton, the snapshot's app/ and tests/, the repo specs and contract deltas, and a fresh
    CL-SDD install whose [mutate].test_command is `python -m pytest tests -x -q` with the arm
    venv first on PATH: identical for both arms. Returns total/killed/timeouts (None when
    unavailable) and notes."""
    base = Path(tmp_root) / f"mutate-{secrets.token_hex(4)}"
    empty = {"total": None, "killed": None, "timeouts": None}
    try:
        try:
            copy, env = _build_sandbox(code_dir, repo=repo, clsdd_repo=clsdd_repo,
                                       python=python, base=base)
        except MutationSetupError as e:
            return {**empty, "notes": f"CL-SDD install failed: {e}"}
        return _mutate_and_score(copy, env, log)
    finally:
        remove_tree(base)


def mutation_rows(runs_root: Path, runner: Callable[[str, int, Path], dict]) -> list[dict]:
    rows = []
    for arm, run, rd in _runs(runs_root):
        row = {"arm": arm, "run": run}
        final = rd / FINAL_SPEC
        if not _has_snapshot(final):
            row["notes"] = f"no {FINAL_SPEC} code snapshot (run incomplete): mutation not run"
            rows.append(row)
            continue
        res = runner(arm, run, final / "code")
        row.update(total=res.get("total"), killed=res.get("killed"), timeouts=res.get("timeouts"),
                   notes=res.get("notes") or "")
        if isinstance(row["total"], int) and isinstance(row["killed"], int):
            if row["total"] > 0:
                row["catch_rate"] = round(row["killed"] / row["total"], 4)
            else:
                row["notes"] = "; ".join(filter(None, [row["notes"], "no mutants: rate undefined"]))
        rows.append(row)
    return rows


# ------------------------------------------------------------------ adjudication and evidence

def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", s)


def evidence_name(row: dict) -> str:
    """<arm>-<run>-<stage>-<sanitised test id>-<8 hex of sha256(test id)>.md: never collides."""
    h = hashlib.sha256(row["test_id"].encode("utf-8")).hexdigest()[:8]
    return f"{row['arm']}-{row['run']}-{row['stage']}-{_safe(row['test_id'])}-{h}.md"


def ac_text(repo: Path, spec: str, ac: str) -> str | None:
    f = Path(repo) / "specs" / spec / "Appendix-C-Acceptance-Criteria.md"
    if not f.is_file():
        return None
    for line in f.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = _row_cells(line)
        if len(cells) > 1 and _clean(cells[0]) == ac:
            return cells[1].strip()
    return None


def referee_test_source(referee_dir: Path, test_id: str) -> str | None:
    parts = test_id.split("::")
    path = Path(referee_dir) / parts[0]
    if not path.is_file() or len(parts) < 2:
        return None
    text = path.read_text(encoding="utf-8")
    names = [p.split("[")[0] for p in parts[1:]]
    body: list = ast.parse(text).body
    node = None
    for name in names:
        node = next((n for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                       ast.ClassDef)) and n.name == name), None)
        if node is None:
            return None
        body = node.body
    lines = text.splitlines()
    start = min([d.lineno for d in node.decorator_list] + [node.lineno])
    return "\n".join(lines[start - 1:node.end_lineno])


def _evidence(row: dict, repo: Path, referee_dir: Path) -> str:
    raw = row.get("_raw") or {}
    src = referee_test_source(referee_dir, row["test_id"])
    acs = [a for a in (row.get("ac") or "").split(";") if a]
    out = [f"# Referee evidence: {row['arm']} run {row['run']}, stage {row['stage']}",
           "", f"- Test: `{row['test_id']}`", f"- Outcome: **{row['outcome']}**",
           f"- Spec / AC: {row.get('spec') or '(none)'} / {row.get('ac') or '(none)'}",
           f"- Stage kind: {row.get('stage_kind')}"]
    if row.get("notes"):
        out.append(f"- Notes: {row['notes']}")
    fence = "````"  # outlasts any ``` inside pytest output or the test source
    out += ["", "## Failure output", "", "Message:", "", fence + "text",
            raw.get("message") or "(none)", fence, "", "Details:", "", fence + "text",
            raw.get("details") or "(none)", fence, "",
            f"## Test source (referee/{raw.get('file') or row['test_id'].split('::')[0]})", ""]
    if row["test_id"] == restart.NODE_ID:
        out += ["(not a referee file: the harness's restart-persistence check, "
                "harness/restart.py; see docs/restart-persistence.md)"]
    else:
        out += ([fence + "python", src, fence] if src is not None
                else ["(source not found in the referee file)"])
    out += [""]
    for ac in acs or [""]:
        text = ac_text(repo, row.get("spec") or "", ac) if ac else None
        out += [f"## Acceptance criterion {row.get('spec')} {ac or '(no ac marker)'}", "",
                f"> {text}" if text else "(criterion text not found in the repo specs)", ""]
    return "\n".join(out)


OWNER_COLUMNS = ("defect_id", "classification", "severity", "notes")


def _owner_filled(path: Path) -> bool:
    """True if the owner has written anything into an owner column of adjudication.csv."""
    if not path.is_file():
        return False
    with open(path, newline="", encoding="utf-8") as f:
        return any((r.get(c) or "").strip() for r in csv.DictReader(f) for c in OWNER_COLUMNS)


# ------------------------------------------------------------------ extract

def extract(repo: Path, runs: Path | None = None, out: Path | None = None, *,
            python: Path | None = None, referee_dir: Path | None = None,
            clsdd_repo: Path = arms.DEFAULT_CLSDD_REPO, tmp_root: Path = TMP_ROOT,
            mutation_runner: Callable[[str, int, Path], dict] | None = None) -> None:
    repo = Path(repo)
    runs = Path(runs) if runs else repo / "runs"
    out = Path(out) if out else repo / "data"
    referee_dir = Path(referee_dir) if referee_dir else repo / "referee"
    out.mkdir(parents=True, exist_ok=True)
    python = Path(python) if python else ensure_venv(repo, ARM_VENV)
    if mutation_runner is None:
        def mutation_runner(arm: str, run: int, code_dir: Path) -> dict:
            return run_mutation(code_dir, repo=repo, clsdd_repo=clsdd_repo, python=python,
                                tmp_root=tmp_root, log=out / "mutation" / f"{arm}-{run}.txt")

    bad = contaminated_runs(runs)
    _write_csv(out / "sessions.csv", "sessions.csv", mark_contaminated(sessions_rows(runs), bad))
    _write_csv(out / "verify.csv", "verify.csv",
               mark_contaminated(verify_rows(runs, repo, Path(clsdd_repo)), bad))
    ref = mark_contaminated(referee_rows(runs, out), bad)
    _write_csv(out / "referee.csv", "referee.csv", ref)
    _write_csv(out / "size.csv", "size.csv", size_rows(runs, repo, python, Path(tmp_root)))
    _write_csv(out / "mutation.csv", "mutation.csv", mutation_rows(runs, mutation_runner))
    _write_csv(out / "oob-access.csv", "oob-access.csv", oob_rows(runs))

    non_pass = sorted((r for r in ref if r.get("outcome") in NON_PASS),
                      key=lambda r: (r["arm"], r["run"], r["stage"], r["test_id"]))
    adj = out / "adjudication.csv"
    if _owner_filled(adj):
        adj = out / "adjudication.new.csv"
        print(f"{out / 'adjudication.csv'} has owner entries: not overwritten; "
              f"wrote {adj} instead (merge by hand)")
    _write_csv(adj, "adjudication.csv", non_pass)
    ev = out / "evidence"
    ev.mkdir(exist_ok=True)
    names = set()
    for r in non_pass:
        name = evidence_name(r)
        names.add(name)
        (ev / name).write_text(_evidence(r, repo, referee_dir), encoding="utf-8")
    for stale in ev.glob("*.md"):  # derived files: one left from an earlier analysis misleads
        if stale.name not in names:
            stale.unlink()
    if bad:
        bar = "!" * 78
        print(f"{bar}\nCONTAMINATED ARM RUNS ({len(bad)}): their rows stay in sessions.csv, "
              "verify.csv and referee.csv\nwith contaminated=true; the report must exclude "
              "them with a note.")
        for (arm, run), m in sorted(bad.items()):
            print(f"  {arm} run {run}: {m.get('spec')} {m.get('step')} session "
                  f"{m.get('session')} -> {', '.join(map(str, (m.get('paths') or [])[:3]))}")
        print(bar)


__all__ = ["extract", "run_referee_all", "run_mutation", "parse_failed_acs", "ac_text",
           "count_loc", "RefereeError"]
