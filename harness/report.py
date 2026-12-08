"""Render the figures of REPORT.md from data/*.csv (python -m harness report).

Honesty rules (binding, see the plan's Task 10 and the fix-round rulings):
- a missing value is never 0 and never silently dropped. A per-run sum with unknown parts is a
  lower bound (a wholly unknown run counts 0 in it, but its range entry is n/a×K, never a 0
  minimum); means are over all runs, and the run count
  is stated; a figure with no known part at all is "n/a";
- "who did better" names a winner only when the lower bounds settle it, otherwise "undecided";
- rows marked contaminated=true (and every row of a contaminated arm run, in files without that
  column) are excluded from every figure, with a note saying how many;
- where the baseline does better on a measure, the text says so plainly;
- cost is the API-equivalent `total_cost_usd`; the runs were on a subscription;
- every table is followed by a link to the data/ files it is computed from;
- escaped defects come only from adjudicated `real` rows of data/adjudication.csv, once per
  defect id at its highest severity; an incomplete or inconsistent adjudication, a human-time
  row outside the task vocabulary, or a narrative with an unsourced figure refuses (exit 1).
"""
from __future__ import annotations

import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from .serve import GATE4_SPECS, HUMAN_TASKS

ARMS = ("baseline", "clsdd")
ARM_NAME = {"baseline": "Baseline", "clsdd": "CL-SDD"}
SENS = "referee-sensitivity-summary.csv"
TIMEOUT_S = 1800
NON_PASS = ("fail", "error", "app-start-failure", "skip")
CLASSIFICATIONS = ("real", "referee-error", "ambiguity", "superseded")
SEVERITIES = ("S1", "S2", "S3")  # highest first
RESTART_ID = "harness::restart_persistence"
NARRATIVE = Path("docs") / "report-narrative.md"
TOKEN_COLUMNS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                 "output_tokens")
TASK_KIND = {"gate1": "shared", "gate4": "gate", "adjudication": "evaluation",
             "refereereview": "evaluation", "reportreview": "evaluation", "other": "other"}
assert {k.replace("-", "") for k in HUMAN_TASKS} == set(TASK_KIND)
_SOURCE_RE = re.compile(r"\]\(data/[\w.-]+\.csv\)")
_PROSE_NUM_RE = re.compile(r"(?<![\w.\-/])\d+(?:[.,]\d+)*%?(?![\w\-])")


class ReportError(SystemExit):
    """render refuses: exit status 1 with the message."""


# ------------------------------------------------------------------ small helpers

def _truthy(v) -> bool:
    return str(v or "").strip().lower() == "true"


def _float(v) -> float | None:
    try:
        return float(v) if str(v if v is not None else "").strip() != "" else None
    except ValueError:
        return None


def _num(x: float | None, dp: int = 2) -> str:
    """0.5, 3, 12.25: integers without decimals, others to at most dp places."""
    if x is None:
        return "n/a"
    r = round(x, dp)
    if r == int(r):
        return str(int(r))
    return f"{r:.{dp}f}".rstrip("0").rstrip(".")


def _fixed(dp: int):
    return lambda x: "n/a" if x is None else f"{x:.{dp}f}"


def _int(x: float | None) -> str:
    return "n/a" if x is None else str(round(x))


def _stat(values: list[float | None], fmt=_num) -> str:
    """'mean [min–max]' over the known values, then 'n/a×K' for K missing; 'n/a' if none known."""
    known = [v for v in values if v is not None]
    missing = len(values) - len(known)
    if not known:
        return "n/a"
    s = f"{fmt(mean(known))} [{fmt(min(known))}–{fmt(max(known))}]"
    return s + (f" n/a×{missing}" if missing else "")


def _cell(v) -> str:
    return str(v if v is not None else "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _table(head: list[str], rows: list[list], sources: list[str]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join([" :--- "] * len(head)) + "|"]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    if not rows:
        out.append("| " + " | ".join(["(no rows)"] + [""] * (len(head) - 1)) + " |")
    out += ["", "Source: " + ", ".join(f"[data/{s}](data/{s})" for s in sources), ""]
    return out


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _read(data: Path, name: str) -> list[dict] | None:
    p = data / name
    if not p.is_file():
        return None
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _run(r: dict) -> int | None:
    try:
        return int(str(r.get("run") or "").strip())
    except ValueError:
        return None


def _specs(rows: list[dict], key: str = "spec") -> list[str]:
    return sorted({r[key] for r in rows if r.get(key)})


def _task_key(task: str | None) -> str:
    return re.sub(r"[\s\-]+", "", (task or "").lower())


# ------------------------------------------------------------------ lower-bound quantities

class Qty:
    """A per-run sum over sessions where some parts may be unknown.

    vals: one lower-bound sum per run (unknown parts count 0); unknown: sessions with no value;
    known: sessions with a value; run_known: per run, how many of its sessions have a value.
    Means are over all runs (len(vals)). A run with no known part (run_known 0) counts 0 in the
    lower-bound mean but is never shown as an observed minimum or maximum: it is n/a×K."""

    def __init__(self, vals: list[float], unknown: int, known: int,
                 run_known: list[int] | None = None):
        self.vals, self.unknown, self.known = vals, unknown, known
        self.run_known = list(run_known) if run_known is not None else [1] * len(vals)

    @property
    def partial(self) -> bool:
        return self.unknown > 0

    @property
    def mean(self) -> float | None:
        return mean(self.vals) if self.vals else None

    def cell(self, fmt) -> str:
        if not self.vals or not self.known:
            return "n/a"
        seen = [v for v, k in zip(self.vals, self.run_known) if k > 0]
        blank = len(self.vals) - len(seen)
        s = f"{fmt(mean(self.vals))} [{fmt(min(seen))}–{fmt(max(seen))}]"
        s += f" n/a×{blank}" if blank else ""
        return s + (" (lower bound)" if self.partial else "")


def _qty(runs_rows: list[list[dict]], value) -> Qty:
    vals, unknown, known, run_known = [], 0, 0, []
    for rows in runs_rows:
        got = [value(r) for r in rows]
        k = [v for v in got if v is not None]
        vals.append(float(sum(k)))
        run_known.append(len(k))
        known += len(k)
        unknown += len(got) - len(k)
    return Qty(vals, unknown, known, run_known)


def _cost(r: dict) -> float | None:
    return _float(r.get("cost_usd"))


def _minutes(r: dict) -> float | None:
    d = _float(r.get("duration_s"))
    return None if d is None else d / 60.0


def _tokens(r: dict) -> float | None:
    parts = [_float(r.get(c)) for c in TOKEN_COLUMNS]
    return None if any(p is None for p in parts) else sum(parts)


def _better(b: float | None, c: float | None, *, lower: bool, b_partial=False,
            c_partial=False) -> str:
    """Which arm did better. A partial value is a lower bound: a winner is named only when the
    bounds settle it."""
    if b is None or c is None:
        return "n/a"
    if lower:
        if not b_partial and c > b:
            return "Baseline"
        if not c_partial and b > c:
            return "CL-SDD"
    else:
        if not c_partial and b > c:
            return "Baseline"
        if not b_partial and c > b:
            return "CL-SDD"
    if not b_partial and not c_partial:
        return "tie"
    return "undecided (unknown values)"


def _basis(nb: int, nc: int, b_partial=False, c_partial=False) -> str:
    s = f"means over all runs: baseline {nb}, CL-SDD {nc}"
    lb = [n for n, p in (("baseline", b_partial), ("CL-SDD", c_partial)) if p]
    return s + (f"; lower bound for {' and '.join(lb)}" if lb else "")


def _verdict_lines(rows: list[list]) -> list[str]:
    """Plain sentences from 'who did better' rows [measure, spec, b, c, better, basis]."""
    out = []
    for arm in ("Baseline", "CL-SDD"):
        wins: dict[str, list[str]] = defaultdict(list)
        for measure, spec, _b, _c, better, _basis in rows:
            if better == arm:
                wins[measure].append(spec)
        lead = "The baseline" if arm == "Baseline" else "CL-SDD"
        if wins:
            out.append(f"{lead} did better on: "
                       + "; ".join(f"{m} ({', '.join(s)})" for m, s in wins.items()) + ".")
        else:
            out.append(f"{lead} did not do better on any measure in this table.")
    out.append("")
    return out


# ------------------------------------------------------------------ the data set

class Data:
    def __init__(self, repo: Path):
        self.repo = Path(repo)
        d = self.repo / "data"
        raw = {n: _read(d, n) for n in ("sessions.csv", "verify.csv", "referee.csv", "size.csv",
                                         "mutation.csv", "adjudication.csv", "oob-access.csv",
                                         "acceptance.csv", "human-time.csv",
                                         "mutation-green.csv", "referee-sensitivity-summary.csv",
                                         "referee-sensitivity.csv")}
        if raw["sessions.csv"] is None:
            raise ReportError(f"{d / 'sessions.csv'} not found: nothing to report")
        if raw["referee.csv"] is None:
            raise ReportError(f"{d / 'referee.csv'} not found: run `python -m harness analyze`")
        if raw["adjudication.csv"] is None:
            raise ReportError(f"{d / 'adjudication.csv'} not found: escaped defects need the "
                              "owner's adjudication (docs/adjudication-rules.md)")
        self.missing = sorted(n for n, rows in raw.items() if rows is None)
        with open(d / "sessions.csv", newline="", encoding="utf-8") as f:
            head = next(csv.reader(f), [])
        self.has_tokens = all(c in head for c in TOKEN_COLUMNS)
        # contaminated arm runs: any row so marked taints its whole (arm, run)
        self.bad = sorted({(r.get("arm"), _run(r)) for n in ("sessions.csv", "verify.csv",
                                                             "referee.csv")
                           for r in raw[n] or [] if _truthy(r.get("contaminated"))})
        self.excluded: Counter = Counter()
        bad = set(self.bad)
        for name, rows in raw.items():
            if rows is None or name in ("acceptance.csv", "human-time.csv"):
                continue
            keep = []
            for r in rows:
                if _truthy(r.get("contaminated")) or (r.get("arm"), _run(r)) in bad:
                    self.excluded[name] += 1
                else:
                    keep.append(r)
            raw[name] = keep
        self.f = {n: (rows or []) for n, rows in raw.items()}
        self.s = self.f["sessions.csv"]
        self.arms = [a for a in ARMS if any(r["arm"] == a for r in self.s)]
        self.specs = _specs(self.s)
        self.human = self._check_human()
        self.adj = self._check_adjudication()

    def runs(self, arm: str, spec: str | None = None) -> list[int]:
        return sorted({_run(r) for r in self.s
                       if r["arm"] == arm and (spec is None or r["spec"] == spec)} - {None})

    def sessions(self, arm: str, spec: str, run: int) -> list[dict]:
        return [r for r in self.s if r["arm"] == arm and r["spec"] == spec and _run(r) == run]

    def _check_human(self) -> list[dict]:
        problems, out = [], []
        vocab = ", ".join(HUMAN_TASKS)
        for i, r in enumerate(self.f["human-time.csv"], start=2):
            where = f"data/human-time.csv line {i} ({r.get('date')}, {r.get('task')!r})"
            kind = TASK_KIND.get(_task_key(r.get("task")))
            if kind is None:
                problems.append(f"{where}: task {r.get('task')!r} is not in the vocabulary "
                                f"({vocab}; case, spaces and hyphens ignored)")
            minutes = _float(r.get("minutes"))
            if minutes is None:
                problems.append(f"{where}: minutes {r.get('minutes')!r} is not a number")
            if kind in ("shared", "gate") and not (r.get("spec") or "").strip():
                problems.append(f"{where}: a gate row has a blank spec")
            if kind == "gate" and _run(r) is None:
                problems.append(f"{where}: a gate4 row needs the run it accepted")
            out.append({**r, "_kind": kind, "_min": minutes})
        if problems:
            raise ReportError("human-time.csv refused, report not rendered:\n  "
                              + "\n  ".join(problems))
        return out

    def _check_adjudication(self) -> list[dict]:
        adj = self.f["adjudication.csv"]
        problems = []
        key = lambda r: (r.get("arm"), _run(r), r.get("stage"), r.get("test_id"))
        failures = {key(r) for r in self.f["referee.csv"]
                    if r.get("test_id") and r.get("outcome") in NON_PASS}
        seen = Counter(key(r) for r in adj)
        for k, n in sorted(seen.items(), key=str):
            if n > 1:
                problems.append(f"data/adjudication.csv: {n} duplicate rows for {k[0]} run {k[1]} "
                                f"{k[2]} {k[3]}")
        for i, r in enumerate(adj, start=2):
            where = f"data/adjudication.csv line {i} ({r.get('arm')} {r.get('run')} " \
                    f"{r.get('stage')} {r.get('test_id')})"
            if key(r) not in failures:
                problems.append(f"{where}: no matching referee failure in data/referee.csv")
            c = (r.get("classification") or "").strip()
            if not c:
                problems.append(f"{where}: blank classification")
                continue
            if c not in CLASSIFICATIONS:
                problems.append(f"{where}: classification {c!r} is not one of "
                                f"{', '.join(CLASSIFICATIONS)}")
            if c == "real":
                if (r.get("severity") or "").strip() not in SEVERITIES:
                    problems.append(f"{where}: real defect needs severity S1, S2 or S3")
                if not (r.get("defect_id") or "").strip():
                    problems.append(f"{where}: real defect needs a defect_id")
            if c == "superseded" and not re.search(r"SPEC-\d{3}", r.get("notes") or ""):
                problems.append(f"{where}: superseded needs the later spec's clause in notes "
                                "(a SPEC-00N reference)")
        have = set(seen)
        for k in sorted(failures - have, key=str):
            problems.append(f"referee {k[0]} run {k[1]} {k[2]} {k[3]}: no adjudication row")
        # a test error or ambiguity applies to that test at that stage for every build and run
        by_test: dict[tuple, list[dict]] = defaultdict(list)
        for r in adj:
            by_test[(r.get("stage"), r.get("test_id"))].append(r)
        for (stage, tid), rows in sorted(by_test.items(), key=str):
            cls = {(r.get("classification") or "").strip() for r in rows}
            if "real" in cls and cls & {"referee-error", "ambiguity", "superseded"}:
                listed = "; ".join(f"{r['arm']} run {r['run']}: {r['classification']}"
                                   for r in rows)
                problems.append(f"{tid} at {stage} is real for one build or run but "
                                f"referee-error/ambiguity/superseded for another ({listed})")
        if problems:
            raise ReportError("adjudication incomplete or inconsistent, report not rendered:\n  "
                              + "\n  ".join(problems))
        return adj


# ------------------------------------------------------------------ sections

def _gate_minutes(d: Data, arm: str, spec: str) -> list[float | None] | None:
    """Per run Gate 4 minutes; None if the spec has no gate. Baseline: a true 0 by design."""
    gate_specs = set(GATE4_SPECS) | {r["spec"] for r in d.human if r["_kind"] == "gate"}
    if spec not in gate_specs:
        return None
    runs = d.runs(arm, spec)
    if arm == "baseline":
        return [0.0 for _ in runs]
    out = []
    for run in runs:
        m = [r["_min"] for r in d.human if r["_kind"] == "gate" and r["spec"] == spec
             and _run(r) == run]
        out.append(float(sum(m)) if m else None)
    return out


def _adoption(d: Data) -> list[str]:
    out = ["## What adopting costs", "",
           "What a team spends to build each spec with CL-SDD rather than with a plain agent "
           "session, before any quality result. Agent wall-clock is the sum of `duration_s` over "
           "every session the arm ran for that spec (retries and superseded sessions included: "
           "their time was spent). Cost is the API-equivalent `total_cost_usd` reported by the "
           "agent; the runs were on a subscription, so no money changed hands per session. "
           "Tokens are input, cache creation, cache read and output tokens together. Every mean "
           "is over all runs in the Runs column; where some sessions have no value, the per-run "
           "sums count them as 0 and the figure is marked as a lower bound. A run in which no "
           "session has a value is left out of the [min–max] range and shown as n/a×K (it still "
           "counts 0 in the lower-bound mean, never as an observed 0). Human gate minutes "
           "are Gate 4 acceptance time per run from data/human-time.csv; the baseline protocol "
           "has no human acceptance step, so its gate time is 0 by design.", ""]
    logged = bool(d.human)
    rows, verdicts = [], []
    for spec in d.specs:
        per = {}
        for arm in d.arms:
            runs = d.runs(arm, spec)
            rr = [d.sessions(arm, spec, run) for run in runs]
            sess = [float(len(x)) for x in rr]
            dur, cost = _qty(rr, _minutes), _qty(rr, _cost)
            tok = _qty(rr, _tokens)
            gm = _gate_minutes(d, arm, spec)
            if gm is None:
                hum = "none (no Gate 4 for this spec)"
            elif arm == "clsdd" and not logged:
                hum = "n/a"
            else:
                hum = _stat(gm)
            rows.append([spec, ARM_NAME[arm], len(runs), _stat(sess), dur.cell(_fixed(1)),
                         cost.cell(_fixed(2)), cost.unknown,
                         tok.cell(_int) if d.has_tokens else "n/a", hum])
            per[arm] = dict(n=len(runs), sess=mean(sess) if sess else None, dur=dur, cost=cost,
                            tok=tok, gm=gm)
        if set(d.arms) == set(ARMS):
            b, c = per["baseline"], per["clsdd"]
            verdicts.append(["sessions per run", spec, _num(b["sess"]), _num(c["sess"]),
                             _better(b["sess"], c["sess"], lower=True), _basis(b["n"], c["n"])])
            for name, k, fmt in (("agent wall-clock (min)", "dur", _fixed(1)),
                                 ("known cost (API-equivalent USD)", "cost", _fixed(2)),
                                 ("tokens", "tok", _int)):
                if k == "tok" and not d.has_tokens:
                    continue
                bq, cq = b[k], c[k]
                bm = bq.mean if bq.known else (0.0 if bq.vals else None)
                cm = cq.mean if cq.known else (0.0 if cq.vals else None)
                verdicts.append([name, spec,
                                 fmt(bm) if bq.known else "n/a", fmt(cm) if cq.known else "n/a",
                                 _better(bm, cm, lower=True, b_partial=bq.partial,
                                         c_partial=cq.partial),
                                 _basis(b["n"], c["n"], bq.partial, cq.partial)])
            if b["gm"] is not None and logged:
                ck = [x for x in c["gm"] if x is not None]
                cpart = len(ck) < len(c["gm"])
                cm = mean([x if x is not None else 0.0 for x in c["gm"]]) if ck else None
                verdicts.append(["human gate minutes", spec, _num(0.0), _num(cm),
                                 _better(0.0, cm, lower=True, c_partial=cpart),
                                 _basis(b["n"], c["n"], False, cpart)])
    out += _table(["Spec", "Arm", "Runs", "Sessions per run, mean [min–max]",
                   "Agent wall-clock per run (min)", "Known cost per run (USD)",
                   "Sessions of unknown cost", "Tokens per run", "Human gate minutes per run"],
                  rows, ["sessions.csv", "human-time.csv"])
    notes = []
    unk = sum(r[6] for r in rows)
    notes.append(f"Cost: {_plural(unk, 'session')} had no `total_cost_usd` recorded "
                 "(typically a session killed at the 1800 s timeout): never shown as 0; any "
                 "per-run figure that includes one is a lower bound.")
    if d.has_tokens:
        ntr = sum(1 for r in d.s if (r.get("tokens_source") or "") == "transcript")
        nraw = sum(1 for r in d.s if (r.get("tokens_source") or "") == "raw")
        notes.append(f"Tokens: {_plural(nraw, 'session')} from the agent's raw result log and "
                     f"{_plural(ntr, 'session')} from the archived transcript (message usage "
                     "summed once per message id, validated against the raw log); the rest "
                     "have no recorded tokens (n/a, never 0).")
    if not d.has_tokens:
        notes.append("Tokens: the token columns are absent from data/sessions.csv (it predates "
                     "them; re-run `python -m harness analyze`), so tokens are n/a.")
    if not logged:
        notes.append("Human gate time: not logged yet in data/human-time.csv, shown as n/a.")
    else:
        miss = sum(1 for r in rows if r[1] == "CL-SDD" and "n/a" in str(r[8]))
        if miss:
            notes.append(f"Human gate time: {_plural(miss, 'spec')} with a CL-SDD run that has no "
                         "gate4 row in data/human-time.csv (n/a×K).")
    out += [f"- {n}" for n in notes] + [""]

    tot = []
    for arm in d.arms:
        rr = [r for r in d.s if r["arm"] == arm]
        timeouts = sum(1 for r in rr if not _truthy(r.get("ok")) and
                       (_float(r.get("duration_s")) or 0) >= TIMEOUT_S)
        q = {k: _qty([rr], fn) for k, fn in (("dur", _minutes), ("cost", _cost),
                                               ("tok", _tokens))}
        cost = (f"{_fixed(2)(q['cost'].vals[0])} known cost, plus "
                f"{_plural(q['cost'].unknown, 'session')} of unknown cost"
                if q["cost"].known else
                f"n/a: all {_plural(q['cost'].unknown, 'session')} of unknown cost")
        tok = ("n/a: token columns absent" if not d.has_tokens else
               f"{_int(q['tok'].vals[0])} known tokens, plus "
               f"{_plural(q['tok'].unknown, 'session')} of unknown tokens" if q["tok"].known else
               f"n/a: all {_plural(q['tok'].unknown, 'session')} of unknown tokens")
        dur = _fixed(1)(q["dur"].vals[0]) + (" (lower bound)" if q["dur"].partial else "") \
            if q["dur"].known else "n/a"
        tot.append([ARM_NAME[arm], len(d.runs(arm)), len(rr), timeouts, dur, cost, tok])
    out += ["### Totals per arm", ""]
    out += _table(["Arm", "Runs", "Sessions", "Sessions that hit the 1800 s timeout",
                   "Agent wall-clock, total (min)", "API-equivalent `total_cost_usd` (USD)",
                   "Tokens"], tot, ["sessions.csv"])
    shared = [r for r in d.human if r["_kind"] == "shared"]
    if shared:
        out += ["### Shared by both arms", "",
                "Gate 1 (spec approval) is needed whichever way the specs are built.", ""]
        out += _table(["Date", "Task", "Spec", "Minutes"],
                      [[r.get("date"), r.get("task"), r.get("spec"), r.get("minutes")]
                       for r in shared], ["human-time.csv"])
    if verdicts:
        out += ["### Who did better on cost", ""]
        out += _table(["Measure", "Spec", "Baseline", "CL-SDD", "Better", "Basis"], verdicts,
                      ["sessions.csv", "human-time.csv"])
        out += _verdict_lines(verdicts)
        if any(v[0] == "human gate minutes" and v[4] == "Baseline" for v in verdicts):
            out += ["The baseline costs less in human gate time. This reflects no human "
                    "acceptance step: the baseline protocol has no Gate 4, so its gate time is "
                    "0 by design, not because acceptance was faster.", ""]
    return out


def _methods(d: Data) -> list[str]:
    n = {ARM_NAME[a]: len(d.runs(a)) for a in d.arms}
    out = ["## Methods: the cost of proving the claim", "",
           "The machinery below is the cost of proving the claim, not of using the framework. "
           "A team adopting CL-SDD pays the costs in the section above; it does not pay for "
           "these.", "",
           "- Repetition: runs per arm "
           + ", ".join(f"{k} N = {v}" for k, v in n.items())
           + ", to show run-to-run variance rather than one lucky run.",
           "- Held-out referee: a frozen black-box HTTP test suite, written before any arm ran "
           "by isolated author sessions that saw the specs, contract documents and seed data "
           "(the author also built its own reference app to check the tests against; later "
           "mechanical fixes by the implementer are disclosed in docs/referee-authoring.md), "
           "hashed and never visible to either arm, plus the harness restart-persistence check.",
           "- Isolation: each arm run in a fresh workspace outside the repo, with a per-session "
           "audit of out-of-bounds file access; a contaminated arm run is excluded.",
           "- Adjudication: every referee failure classified by the owner under rules fixed "
           "before the first run (docs/adjudication-rules.md).", ""]
    ev = [r for r in d.human if r["_kind"] in ("evaluation", "other")]
    if d.human:
        out += ["Owner time spent on the evaluation itself and on other tasks (not on gates):", ""]
        out += _table(["Date", "Task", "Kind", "Spec", "Run", "Minutes"],
                      [[r.get("date"), r.get("task"), r["_kind"], r.get("spec"), r.get("run"),
                        r.get("minutes")] for r in ev], ["human-time.csv"])
    else:
        out += ["Owner time on the evaluation: not logged yet in data/human-time.csv.", ""]
    return out


def _escaped(d: Data) -> tuple[list[str], list[list]]:
    ref = d.f["referee.csv"]
    scored = {(r["arm"], _run(r), r["stage"]) for r in ref if r.get("test_id") and r.get("outcome")}
    sev_of: dict[tuple, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for r in d.adj:
        if r["classification"].strip() == "real":
            sev_of[(r["arm"], _run(r), r["stage"])][r["defect_id"].strip()].add(
                r["severity"].strip())
    # once per defect id, at its highest severity
    defects: dict[tuple, Counter] = defaultdict(Counter)
    mixed = []
    for k, ids in sev_of.items():
        for did, sevs in ids.items():
            top = min(sevs, key=SEVERITIES.index)
            defects[k][top] += 1
            if len(sevs) > 1:
                mixed.append(f"{did} ({', '.join(sorted(sevs))}: counted as {top})")
    stages = _specs(ref, "stage")
    rows, verdicts, unscored = [], [], []
    for stage in stages:
        tot = {}
        for arm in d.arms:
            runs = d.runs(arm)
            ok = [run for run in runs if (arm, run, stage) in scored]
            unscored += [f"{ARM_NAME[arm]} run {run} {stage}" for run in runs if run not in ok]
            per = {s: [float(defects[(arm, run, stage)][s]) for run in ok] for s in SEVERITIES}
            total = [float(sum(defects[(arm, run, stage)].values())) for run in ok]
            rows.append([stage, ARM_NAME[arm], len(ok)] + [_stat(per[s]) for s in SEVERITIES]
                        + [_stat(total)])
            tot[arm] = (mean(total) if total else None, len(ok))
        if set(d.arms) == set(ARMS):
            (bm, bn), (cm, cn) = tot["baseline"], tot["clsdd"]
            verdicts.append(["escaped defects", stage, _num(bm), _num(cm),
                             _better(bm, cm, lower=True), _basis(bn, cn)])
    out = ["### Escaped defects by severity", "",
           "Adjudicated real defects only, counted once per defect id at its highest severity, "
           "per run, against the code as delivered at each stage. Referee-test errors, spec "
           "ambiguities and superseded tests count against neither arm."
           + (" Read this together with the negative control below."
              if SENS not in d.missing else ""), ""]
    out += _table(["Stage", "Arm", "Runs scored", "S1", "S2", "S3", "Total"], rows,
                  ["adjudication.csv", "referee.csv"])
    if mixed:
        out += ["- Defect ids whose tests carry different severities, counted once at the "
                f"highest: {'; '.join(sorted(mixed))}.", ""]
    if unscored:
        out += [f"- Not scored (no referee result for that stage): {', '.join(unscored)}; "
                "shown as fewer runs, not as zero defects.", ""]
    return out, verdicts


def _referee_raw(d: Data) -> list[str]:
    ref = [r for r in d.f["referee.csv"] if r.get("test_id")]
    rows = []
    for stage in _specs(ref, "stage"):
        for arm in d.arms:
            per = []
            for run in d.runs(arm):
                rr = [r for r in ref if r["arm"] == arm and _run(r) == run and r["stage"] == stage]
                if rr:
                    per.append(float(sum(r["outcome"] in NON_PASS for r in rr)))
            rows.append([stage, ARM_NAME[arm], len(per), _stat(per)])
    out = ["### Referee failures before adjudication", "",
           "Non-passing referee tests per run (fail, error, app-start-failure, skip), before the "
           "owner's classification; the restart-persistence check is included.", ""]
    return out + _table(["Stage", "Arm", "Runs", "Non-passing tests per run"], rows,
                        ["referee.csv"])


def _restart(d: Data) -> list[str]:
    rr = [r for r in d.f["referee.csv"] if r.get("test_id") == RESTART_ID]
    out = ["### Restart persistence", "",
           f"`{RESTART_ID}` is a harness check scored with the referee at every stage "
           "(spec SPEC-001, no AC: contracts/api.md section 1; docs/restart-persistence.md).", ""]
    out += _table(["Arm", "Run", "Stage", "Outcome"],
                  [[ARM_NAME.get(r["arm"], r["arm"]), r["run"], r["stage"], r["outcome"]]
                   for r in sorted(rr, key=lambda r: (r["arm"], _run(r) or 0, r["stage"]))],
                  ["referee.csv"])
    summ = [[ARM_NAME[a], f"{sum(r['outcome'] == 'pass' for r in rr if r['arm'] == a)} of "
             f"{sum(1 for r in rr if r['arm'] == a)}"] for a in d.arms]
    out += _table(["Arm", "Passed"], summ, ["referee.csv"])
    return out


def _is_trace_fail(r: dict) -> bool:
    return not (r.get("verdict") or "").strip() and "trace exit" in (r.get("notes") or "")


def _is_app_start_failure(r: dict) -> bool:
    return (r.get("failed_acs") or "").strip().lower() == "all" or \
        "app-start-failure" in (r.get("notes") or "")


def _caught(r: dict) -> tuple[float | None, bool]:
    """(failed ACs the verifier reported on one non-final cycle, None when unknowable;
    True when the value is only a lower bound: counted from the `failed_acs` list)."""
    if _is_trace_fail(r):
        return 0.0, False  # no verifier ran: it caught nothing (an exact zero)
    n = _float(r.get("failed_acs_count"))
    if n is not None:
        return n, False
    listed = [a for a in (r.get("failed_acs") or "").split(";") if a.strip()]
    if listed:
        return float(len(listed)), True
    if (r.get("verdict") or "").strip().lower() == "pass":
        return 0.0, False
    return None, False


def _verifier(d: Data) -> list[str]:
    v = [r for r in d.f["verify.csv"] if r["arm"] == "clsdd"]
    by: dict[tuple, list[dict]] = defaultdict(list)
    for r in v:
        if (r.get("cycle") or "").strip():
            by[(r["spec"], _run(r))].append(r)
    for k in by:
        by[k].sort(key=lambda r: int(r["cycle"]))
    rows = []
    caught: dict[str, list] = defaultdict(list)
    partial: dict[str, bool] = defaultdict(bool)  # per spec
    app_start = 0
    for (spec, run), cyc in sorted(by.items(), key=str):
        first, last = cyc[0], cyc[-1]
        rows.append([spec, run, len(cyc), first.get("verdict") or "n/a",
                     last.get("verdict") or "n/a", last.get("mode") or "n/a",
                     last.get("notes") or ""])
        vals = []
        for r in cyc[:-1]:
            if _is_app_start_failure(r):
                app_start += 1
                continue
            val, inexact = _caught(r)
            vals.append(val)
            partial[spec] |= inexact
        known = [x for x in vals if x is not None]
        partial[spec] |= len(known) < len(vals)  # an unknown cycle, or a wholly unknown run
        caught[spec].append(None if vals and not known else float(sum(known)))
    out = ["### CL-SDD verifier (Gate 3)", "",
           "Final verifier verdict per spec and run (the last cycle is what was delivered).", ""]
    out += _table(["Spec", "Run", "Cycles", "Cycle 1 verdict", "Final verdict", "Mode", "Notes"],
                  rows, ["verify.csv"])
    yrows = []
    specs = sorted(set(_specs([r for r in d.s if r["arm"] == "clsdd"])) | {k[0] for k in by})
    for spec in specs:
        runs = d.runs("clsdd", spec)
        passed = sum(1 for run in runs if by.get((spec, run)) and
                     (by[(spec, run)][0].get("verdict") or "").strip().lower() == "pass")
        no_verdict = sum(1 for run in runs if not by.get((spec, run)) or
                         not (by[(spec, run)][0].get("verdict") or "").strip())
        yrows.append([spec, f"{passed} of {len(runs)}", no_verdict])
    out += ["First-pass Gate 3 yield: of all CL-SDD runs of each spec, those whose first "
            "verification passed. A run whose first cycle has no verdict (for example the trace "
            "failed, so no verifier ran) did not pass first time.", ""]
    out += _table(["Spec", "Passed first time", "Runs with no cycle 1 verdict"], yrows,
                  ["verify.csv", "sessions.csv"])
    crows = [[spec, len(vals), _stat(vals) + (" (lower bound)" if partial[spec] and any(
        x is not None for x in vals) else "")] for spec, vals in sorted(caught.items())]
    out += ["Defects caught by the verifier before delivery: failed ACs the verifier reported on "
            "non-final cycles, per run (`failed_acs_count`, or the ACs listed in `failed_acs` "
            "when the count is blank). A cycle whose trace failed ran no verifier and counts 0.",
            ""]
    out += _table(["Spec", "Runs", "Failed ACs caught before delivery, mean [min–max]"], crows,
                  ["verify.csv"])
    if app_start:
        out += [f"- {_plural(app_start, 'app-start-failure cycle')} not counted: the delivered "
                "app did not start, so it is not a defect caught by the verifier.", ""]
    nas = sum(x is None for vals in caught.values() for x in vals)
    if nas:
        out += [f"- {_plural(nas, 'run')} with nothing knowable on "
                f"{'its' if nas == 1 else 'their'} non-final cycles: n/a.", ""]
    return out


def _diff(a, b) -> str:
    """a - b as a whole number; 'n/a' when either is empty or not a number, never 0."""
    x, y = _float(a), _float(b)
    return "n/a" if x is None or y is None else _int(x - y)


def _mutation_green(d: Data) -> list[str]:
    """Exploratory: never feeds the who-did-better rows."""
    out = ["### Mutation catch rate on the green subset (exploratory)", ""]
    if "mutation-green.csv" in d.missing:
        return out + ["data/mutation-green.csv not found: exploratory measure not reported.", ""]
    g = d.f["mutation-green.csv"]
    out += ["This measure was added after the runs, because every CL-SDD suite was red on "
            "unmodified code. One rule applies to all runs: tests failing on unmodified code are "
            "excluded, then mutation runs on the rest. It is **exploratory, not pre-registered, "
            "and not used in \"who did better\"**. A suite with many excluded tests is scored on "
            "a smaller test set. That is shown in the removed-tests column. Method: "
            "[docs/mutation-green.md](docs/mutation-green.md).", ""]
    out += _table(["Arm", "Run", "Mutants", "Killed by a failing test", "Killed by timeout",
                   "Catch rate", "Tests excluded (`--deselect` args)", "Files excluded",
                   "Tests collected (full → scored)", "Tests actually removed", "Notes"],
                  [[ARM_NAME.get(r["arm"], r["arm"]), r["run"], r.get("total") or "n/a",
                    _diff(r.get("killed"), r.get("timeouts")), r.get("timeouts") or "n/a",
                    r.get("catch_rate") or "n/a", r.get("excluded_tests") or "n/a",
                    r.get("excluded_files") or "n/a",
                    f"{r.get('collected_full') or 'n/a'} → {r.get('collected_scored') or 'n/a'}",
                    _diff(r.get("collected_full"), r.get("collected_scored")),
                    r.get("notes")] for r in g],
                  ["mutation-green.csv"])
    rows, nas = [], []
    for arm in d.arms:
        vals = [_float(r.get("catch_rate")) for r in g if r["arm"] == arm]
        known = [x for x in vals if x is not None]
        rows.append([ARM_NAME[arm], len(known), _stat(known, _fixed(2)) if known else "n/a"])
        if len(vals) - len(known):
            nas.append(f"{ARM_NAME[arm]}: {_plural(len(vals) - len(known), 'run')} without a "
                       "catch rate")
    out += _table(["Arm", "Runs with a rate", "Catch rate on the green subset, mean [min–max]"],
                  rows, ["mutation-green.csv"])
    if nas:
        out += [f"- Left out of the mean, not counted as 0: {'; '.join(nas)}.", ""]
    return out


def _referee_sensitivity(d: Data) -> list[str]:
    """Post-hoc negative control: never feeds the who-did-better rows."""
    out = ["### Can the referee fail? (negative control, added after the results)", ""]
    if SENS in d.missing:
        return out + [f"data/{SENS} not found: negative control not reported.", ""]
    s = d.f[SENS]
    out += ["Every referee result was a pass in both arms. To test that this reflects the "
            "builds and not a weak referee, the same seeded defects used for mutation testing "
            "were injected into each final build and scored against the referee (plus the "
            "restart check). This was added after the results were known. A run is scored only "
            "if its unmodified build passes the referee cleanly in the same environment "
            "(`baseline_clean`). It is **not used in \"who did better\"**. Method: "
            "[docs/referee-sensitivity.md](docs/referee-sensitivity.md).", ""]

    def confirmed(r):
        c, n = (r.get("start_failures_confirmed") or "").strip(), \
            (r.get("app_start_failures") or "").strip()
        return f"{c} of {n}" if c and n else (c or "n/a")

    out += _table(["Arm", "Run", "Baseline clean", "Mutants", "Killed by referee", "Kill rate",
                   "App-start kills confirmed", "Notes"],
                  [[ARM_NAME.get(r["arm"], r["arm"]), r["run"],
                    (r.get("baseline_clean") or "").strip() or "n/a",
                    (r.get("mutants") or "").strip() or "n/a",
                    (r.get("killed") or "").strip() or "n/a",
                    (r.get("kill_rate") or "").strip() or "n/a", confirmed(r),
                    r.get("notes") or ""] for r in s], [SENS])
    rows, nas = [], []
    for arm in d.arms:
        vals = [_float(r.get("kill_rate")) for r in s if r["arm"] == arm]
        known = [x for x in vals if x is not None]
        rows.append([ARM_NAME[arm], len(known), _stat(known, _fixed(2)) if known else "n/a"])
        if len(vals) - len(known):
            nas.append(f"{ARM_NAME[arm]}: {_plural(len(vals) - len(known), 'run')} without a "
                       "kill rate")
    out += _table(["Arm", "Runs with a rate", "Referee kill rate, mean [min–max]"], rows, [SENS])
    if nas:
        out += [f"- Left out of the mean, not counted as 0: {'; '.join(nas)}.", ""]

    def lookup(name):
        return {(r["arm"], _run(r)): (r.get("catch_rate") or "").strip() or "n/a"
                for r in d.f[name]}

    own, green = lookup("mutation.csv"), lookup("mutation-green.csv")
    srcs = [SENS] + [n for n in ("mutation.csv", "mutation-green.csv") if n not in d.missing]
    out += ["Comparison with each arm's own tests, same runs. The own-suite catch rate is "
            "the share of mutants the arm's own test suite kills (`cl-sdd mutate`); the "
            "referee kill rate is the share the independent referee kills. They are shown side "
            "by side and not combined.", ""]
    out += _table(["Arm", "Run", "Referee kill rate (negative control)",
                   "Own-suite catch rate (mutation.csv, primary)",
                   "Own-suite catch rate, green subset (mutation-green.csv, exploratory)"],
                  [[ARM_NAME.get(r["arm"], r["arm"]), r["run"],
                    (r.get("kill_rate") or "").strip() or "n/a",
                    own.get((r["arm"], _run(r)), "n/a"), green.get((r["arm"], _run(r)), "n/a")]
                   for r in s], srcs)
    return out


def _mutation(d: Data) -> tuple[list[str], list[list]]:
    m = d.f["mutation.csv"]
    out = ["### Mutation catch rate", "",
           "`cl-sdd mutate` against each arm's own test suite at its final (SPEC-004) code: the "
           "share of mutants its tests kill.", ""]
    if "mutation.csv" in d.missing:
        return out + ["data/mutation.csv not found: measure not reported.", ""], []
    out += ["`cl-sdd mutate` counts a mutant whose suite exceeds the 300 s per-mutant cap as "
            "killed. The split is shown so that a slow suite cannot score by timing out.", ""]
    out += _table(["Arm", "Run", "Mutants", "Killed", "Killed by a failing test",
                   "Killed by timeout (300 s cap)", "Catch rate", "Notes"],
                  [[ARM_NAME.get(r["arm"], r["arm"]), r["run"], r.get("total") or "n/a",
                    r.get("killed") or "n/a", _diff(r.get("killed"), r.get("timeouts")),
                    r.get("timeouts") or "n/a",
                    r.get("catch_rate") or "n/a", r.get("notes")] for r in m],
                  ["mutation.csv"])
    rows, means, nas = [], {}, []
    for arm in d.arms:
        vals = [_float(r.get("catch_rate")) for r in m if r["arm"] == arm]
        known = [x for x in vals if x is not None]
        rows.append([ARM_NAME[arm], len(known), _stat(known, _fixed(2)) if known else "n/a"])
        means[arm] = (mean(known) if known else None, len(known))
        if len(vals) - len(known):
            nas.append(f"{ARM_NAME[arm]}: {_plural(len(vals) - len(known), 'run')} without a "
                       "catch rate")
    out += _table(["Arm", "Runs with a rate", "Catch rate, mean [min–max]"], rows,
                  ["mutation.csv"])
    if nas:
        out += [f"- Left out of the mean, not counted as 0: {'; '.join(nas)}.", ""]
    v = []
    if set(d.arms) == set(ARMS):
        (bm, bn), (cm, cn) = means["baseline"], means["clsdd"]
        v.append(["mutation catch rate", "SPEC-004", _fixed(2)(bm), _fixed(2)(cm),
                  _better(bm, cm, lower=False),
                  f"means over runs with a rate: baseline {bn}, CL-SDD {cn}"])
    return out, v


def _size(d: Data) -> list[str]:
    out = ["### Lines of code and tests", ""]
    if "size.csv" in d.missing:
        return out + ["data/size.csv not found: measure not reported.", ""]
    z = d.f["size.csv"]
    split = all(c in (z[0] if z else {}) for c in ("adversarial_test_loc",
                                                    "adversarial_test_count"))

    def rest(r, total, adv):
        t, a = _float(r.get(total)), _float(r.get(adv))
        return None if t is None or a is None else t - a

    rows, nas = [], 0
    for spec in _specs(z):
        for arm in d.arms:
            rr = [r for r in z if r["arm"] == arm and r["spec"] == spec]
            raw = ("app_loc", "test_loc", "adversarial_test_loc", "test_count",
                   "adversarial_test_count") if split else ("app_loc", "test_loc", "test_count")
            got = {c: [_float(r.get(c)) for r in rr] for c in raw}
            nas += sum(x is None for c in got.values() for x in c)
            if split:
                cols = [got["app_loc"], got["test_loc"], got["adversarial_test_loc"],
                        [rest(r, "test_loc", "adversarial_test_loc") for r in rr],
                        got["test_count"], got["adversarial_test_count"],
                        [rest(r, "test_count", "adversarial_test_count") for r in rr]]
            else:
                cols = list(got.values())
            rows.append([spec, ARM_NAME[arm], len(rr)] + [_stat(c) for c in cols])
    if split:
        out += ["Test code is split by author. In CL-SDD the framework copies the verifier's "
                "adversarial tests into `adversarial/` directories under `tests/`; every other "
                "test file was written by the arm's builder or fix sessions. The baseline has no "
                "verifier, so all its tests are the agent's own. The \"outside `adversarial/`\" "
                "columns are computed per run as the total minus the adversarial part. Adversarial "
                "LOC counts every file under an `adversarial/` directory, helpers included.", ""]
        head = ["Spec", "Arm", "Runs", "App LOC", "Test LOC, all",
                "of which verifier adversarial", "Test LOC outside `adversarial/`",
                "Test count, all", "of which verifier adversarial",
                "Tests outside `adversarial/`"]
    else:
        head = ["Spec", "Arm", "Runs", "App LOC", "Test LOC", "Test count"]
    out += _table(head, rows, ["size.csv"])
    if not split:
        out += ["- data/size.csv has no `adversarial_test_loc` / `adversarial_test_count` "
                "columns, so the verifier's adversarial tests cannot be split out.", ""]
    if nas:
        out += [f"- {_plural(nas, 'value')} missing (for example a test collection error): "
                "shown as n/a×K and left out of the mean; see the notes column of "
                "data/size.csv.", ""]
    return out


def _gate4(d: Data) -> list[str]:
    a = d.f["acceptance.csv"]
    out = ["### Gate 4 owner acceptance (CL-SDD deliveries)", "",
           "Recorded after the runs; it changed no delivered code. A separate measure from "
           "escaped defects.", ""]
    if not a:
        out += ["No Gate 4 decisions recorded yet in data/acceptance.csv.", ""]
    out += _table(["Run", "Spec", "Decision", "Minutes", "Findings"],
                  [[r.get("run"), r.get("spec"), r.get("decision") or "n/a",
                    r.get("minutes") or "n/a", r.get("findings")] for r in a],
                  ["acceptance.csv"])
    cnt = Counter((r.get("decision") or "n/a").strip() for r in a)
    out += _table(["Decision", "Deliveries"], [[k, v] for k, v in sorted(cnt.items())],
                  ["acceptance.csv"])
    return out


def _adjudication(d: Data) -> list[str]:
    out = ["## Adjudication table", "",
           "Every non-passing referee test, as classified by the owner under "
           "docs/adjudication-rules.md. Only `real` counts as an escaped defect.", ""]
    rows = [[ARM_NAME.get(r["arm"], r["arm"]), r["run"], r["stage"], f"`{r['test_id']}`",
             r.get("outcome"), r["classification"], r.get("defect_id"), r.get("severity"),
             r.get("spec"), r.get("ac"), r.get("notes")] for r in d.adj]
    out += _table(["Build", "Run", "Stage", "Test", "Outcome", "Classification", "Defect id",
                   "Severity", "Spec", "AC", "Note"], rows, ["adjudication.csv"])
    amb = [r for r in d.adj if r["classification"] == "ambiguity"]
    if amb:
        out += ["Spec ambiguities (excluded from both arms):", ""]
        out += _table(["Spec", "AC", "Test", "Clause / note"],
                      [[r.get("spec"), r.get("ac"), f"`{r['test_id']}`", r.get("notes")]
                       for r in amb], ["adjudication.csv"])
    return out


def _integrity(d: Data) -> list[str]:
    out = ["## Run integrity", ""]
    rows = []
    for arm in d.arms:
        rr = [r for r in d.s if r["arm"] == arm]
        aud = [str(r.get("audited") or "").strip().lower() for r in rr]
        rows.append([ARM_NAME[arm], len(rr), aud.count("true"), aud.count("false"),
                     sum(1 for x in aud if x not in ("true", "false")),
                     sum(_truthy(r.get("secret_redacted")) for r in rr)])
    out += _table(["Arm", "Sessions", "Audited", "Not audited", "Audit not recorded",
                   "Secret redacted from a transcript"], rows, ["sessions.csv"])
    oob = d.f["oob-access.csv"]
    cnt = Counter((ARM_NAME.get(r.get("arm"), r.get("arm")), r.get("classification") or "n/a")
                  for r in oob)
    out += ["Out-of-bounds accesses recorded by the per-session audits:", ""]
    out += _table(["Arm", "Classification", "Accesses"],
                  [[a, c, n] for (a, c), n in sorted(cnt.items())], ["oob-access.csv"])
    return out


def _contamination_note(d: Data) -> str:
    n = sum(d.excluded.values())
    runs = ", ".join(f"{ARM_NAME.get(a, a)} run {r}" for a, r in d.bad) or "none"
    files = ", ".join(f"{k}: {v}" for k, v in sorted(d.excluded.items())) or "none"
    return (f"{_plural(n, 'row')} marked contaminated (or belonging to a contaminated arm run) "
            f"were excluded from every figure; arm runs: {runs}; rows per file: {files}.")


def check_narrative(text: str, name: str = str(NARRATIVE)) -> None:
    """Refuse a narrative whose tables lack a data/ source link or whose prose states a number
    (figures belong in tables render computes; identifiers like SPEC-001 or S1 are fine, and
    inline code is ignored)."""
    problems = []
    lines = text.splitlines()
    i, fence = 0, False
    while i < len(lines):
        ln = lines[i]
        if ln.lstrip().startswith("```"):
            fence = not fence
            i += 1
            continue
        if fence:
            i += 1
            continue
        if ln.lstrip().startswith("|"):
            start = i
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                i += 1
            nxt = next((x for x in lines[i:] if x.strip()), "")
            if not _SOURCE_RE.search(nxt):
                problems.append(f"{name}: the table at line {start + 1} is not followed by a "
                                "data/ source link")
            continue
        prose = re.sub(r"`[^`]*`", "", ln)
        prose = re.sub(r"\]\([^)]*\)", "]", prose)
        for m in _PROSE_NUM_RE.finditer(prose):
            problems.append(f"{name} line {i + 1}: prose number {m.group(0)!r} in: {ln.strip()}")
        i += 1
    if problems:
        raise ReportError("narrative refused, report not rendered:\n  " + "\n  ".join(problems))


# ------------------------------------------------------------------ entry points

def render(repo: Path) -> str:
    d = Data(Path(repo))
    narrative = d.repo / NARRATIVE
    narrative_text = narrative.read_text(encoding="utf-8") if narrative.is_file() else None
    if narrative_text is not None:
        check_narrative(narrative_text)
    out = ["# CL-SDD vs baseline: evidence report", "",
           "Every figure below is computed by `python -m harness report` from the files under "
           "data/; each table links to its source. " + _contamination_note(d), ""]
    if d.missing:
        out += [f"Data files not found (their measures are not reported): "
                f"{', '.join(d.missing)}.", ""]
    out += _adoption(d)
    out += _methods(d)
    out += ["## Results", ""]
    esc, v1 = _escaped(d)
    out += esc
    out += _referee_raw(d)
    out += _restart(d)
    out += _referee_sensitivity(d)
    out += _verifier(d)
    mut, v2 = _mutation(d)
    out += mut
    out += _mutation_green(d)
    out += _size(d)
    out += _gate4(d)
    if v1 or v2:
        out += ["### Who did better on quality", ""]
        out += _table(["Measure", "Spec", "Baseline", "CL-SDD", "Better", "Basis"], v1 + v2,
                      ["adjudication.csv", "referee.csv", "mutation.csv"])
        out += _verdict_lines(v1 + v2)
    out += _adjudication(d)
    out += _integrity(d)
    if narrative_text is not None:
        out += [narrative_text.rstrip(), ""]
    out += ["## How to re-run", "", "See [docs/rerun.md](docs/rerun.md).", ""]
    return "\n".join(out)


def main(repo: Path, out: Path | None = None) -> int:
    md = render(repo)
    if out is None:
        sys.stdout.buffer.write((md + "\n").encode("utf-8"))  # console code pages lack some glyphs
        sys.stdout.flush()
    else:
        Path(out).write_text(md, encoding="utf-8", newline="\n")
        print(f"wrote {out}")
    return 0
