"""Render the figures of REPORT.md from data/*.csv (python -m harness report).

Honesty rules (binding, see the plan's Task 10):
- a missing value is shown as "n/a" with a note counting how many were missing; it is never 0
  and never silently dropped from a mean;
- rows marked contaminated=true (and every row of a contaminated arm run, in files without that
  column) are excluded from every figure, with a note saying how many;
- where the baseline does better on a measure, the text says so plainly;
- cost is the API-equivalent `total_cost_usd`; the runs were on a subscription;
- every table is followed by a link to its data/ source file;
- escaped defects come only from adjudicated `real` rows of data/adjudication.csv; a blank or
  unknown classification, or a referee failure with no adjudication row, refuses (exit non-zero).
"""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

ARMS = ("baseline", "clsdd")
ARM_NAME = {"baseline": "Baseline", "clsdd": "CL-SDD"}
TIMEOUT_S = 1800
NON_PASS = ("fail", "error", "app-start-failure", "skip")
CLASSIFICATIONS = ("real", "referee-error", "ambiguity", "superseded")
SEVERITIES = ("S1", "S2", "S3")
RESTART_ID = "harness::restart_persistence"
NARRATIVE = Path("docs") / "report-narrative.md"
CL_GATE_RE = re.compile(r"gate\s*[-_ ]?\s*[2-5]\b|acceptance", re.I)
SHARED_GATE_RE = re.compile(r"gate\s*[-_ ]?\s*1\b", re.I)


class ReportError(SystemExit):
    """render refuses: exit status 1 with the message."""


# ------------------------------------------------------------------ small helpers

def _truthy(v) -> bool:
    return str(v or "").strip().lower() == "true"


def _float(v) -> float | None:
    try:
        return float(v) if str(v).strip() != "" else None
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


# ------------------------------------------------------------------ the data set

class Data:
    def __init__(self, repo: Path):
        self.repo = Path(repo)
        d = self.repo / "data"
        raw = {n: _read(d, n) for n in ("sessions.csv", "verify.csv", "referee.csv", "size.csv",
                                         "mutation.csv", "adjudication.csv", "oob-access.csv",
                                         "acceptance.csv", "human-time.csv")}
        if raw["sessions.csv"] is None:
            raise ReportError(f"{d / 'sessions.csv'} not found: nothing to report")
        if raw["referee.csv"] is None:
            raise ReportError(f"{d / 'referee.csv'} not found: run `python -m harness analyze`")
        if raw["adjudication.csv"] is None:
            raise ReportError(f"{d / 'adjudication.csv'} not found: escaped defects need the "
                              "owner's adjudication (docs/adjudication-rules.md)")
        self.missing = sorted(n for n, rows in raw.items() if rows is None)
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
        self.adj = self._check_adjudication()

    def runs(self, arm: str, spec: str | None = None) -> list[int]:
        return sorted({_run(r) for r in self.s
                       if r["arm"] == arm and (spec is None or r["spec"] == spec)} - {None})

    def _check_adjudication(self) -> list[dict]:
        adj = self.f["adjudication.csv"]
        problems = []
        for i, r in enumerate(adj, start=2):
            where = f"data/adjudication.csv line {i} ({r.get('arm')} {r.get('run')} " \
                    f"{r.get('stage')} {r.get('test_id')})"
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
        have = {(r.get("arm"), _run(r), r.get("stage"), r.get("test_id")) for r in adj}
        for r in self.f["referee.csv"]:
            if r.get("test_id") and r.get("outcome") in NON_PASS and \
                    (r["arm"], _run(r), r["stage"], r["test_id"]) not in have:
                problems.append(f"referee {r['arm']} run {r['run']} {r['stage']} "
                                f"{r['test_id']} ({r['outcome']}): no adjudication row")
        if problems:
            raise ReportError("adjudication incomplete, report not rendered:\n  "
                              + "\n  ".join(problems))
        return adj


# ------------------------------------------------------------------ comparisons

def _better(b: float | None, c: float | None, *, lower: bool, b_partial=False,
            c_partial=False) -> str:
    """Which arm did better. A partial value is a lower bound (some parts unknown)."""
    if b is None or c is None:
        return "undecided (unknown values)" if b_partial or c_partial else "n/a"
    if b_partial or c_partial:
        # a lower bound that already exceeds a complete value decides it
        if lower and c_partial and not b_partial and c > b:
            return "Baseline"
        if lower and b_partial and not c_partial and b > c:
            return "CL-SDD"
        if not lower and c_partial and not b_partial and c > b:
            return "CL-SDD"
        if not lower and b_partial and not c_partial and b > c:
            return "Baseline"
        return "undecided (unknown values)"
    if b == c:
        return "tie"
    return ("Baseline" if b < c else "CL-SDD") if lower else ("Baseline" if b > c else "CL-SDD")


def _verdict_lines(rows: list[list]) -> list[str]:
    """Plain sentences from 'who did better' rows [measure, spec, b, c, better]."""
    out = []
    for arm in ("Baseline", "CL-SDD"):
        wins: dict[str, list[str]] = defaultdict(list)
        for measure, spec, _b, _c, better in rows:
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


# ------------------------------------------------------------------ sections

def _sum_per_run(rows: list[dict], col: str, scale: float = 1.0) -> tuple[float | None, int]:
    """(sum of known values or None if none known, count of unknown) for one run's rows."""
    vals = [_float(r.get(col)) for r in rows]
    known = [v for v in vals if v is not None]
    return (sum(known) / scale if known else None), len(vals) - len(known)


def _human(d: Data) -> tuple[dict, list[dict], list[dict], bool]:
    """(CL-SDD gate minutes per spec, shared gate rows, evaluation rows, logged?)"""
    rows = d.f["human-time.csv"]
    gate: dict[str, float] = defaultdict(float)
    shared, evaluation = [], []
    for r in rows:
        task = r.get("task") or ""
        if SHARED_GATE_RE.search(task):
            shared.append(r)
        elif CL_GATE_RE.search(task):
            m = _float(r.get("minutes"))
            if m is not None:
                gate[r.get("spec") or "(no spec)"] += m
        else:
            evaluation.append(r)
    return gate, shared, evaluation, bool(rows)


def _adoption(d: Data) -> list[str]:
    out = ["## What adopting costs", "",
           "What a team spends to build each spec with CL-SDD rather than with a plain agent "
           "session, before any quality result. Agent wall-clock is the sum of `duration_s` over "
           "every session the arm ran for that spec (retries and superseded sessions included: "
           "their time was spent). Cost is the API-equivalent `total_cost_usd` reported by the "
           "agent; the runs were on a subscription, so no money changed hands per session. Human "
           "gate minutes come from data/human-time.csv (Gate 2 to 5 and acceptance tasks; the "
           "baseline protocol has no per-delivery gate).", ""]
    gate, shared, _ev, logged = _human(d)
    rows, verdicts, notes = [], [], []
    unknown_dur = Counter()
    for spec in d.specs:
        per_arm = {}
        for arm in d.arms:
            runs = d.runs(arm, spec)
            sess, dur, cost, unk, dunk = [], [], [], 0, 0
            for run in runs:
                rr = [r for r in d.s if r["arm"] == arm and r["spec"] == spec and _run(r) == run]
                sess.append(float(len(rr)))
                du, dm = _sum_per_run(rr, "duration_s", 60.0)
                dur.append(du)
                unknown_dur[arm] += dm
                dunk += dm
                co, cm = _sum_per_run(rr, "cost_usd")
                cost.append(co)
                unk += cm
            partial = unk > 0
            cost_cell = _stat(cost, _fixed(2)) + (" (lower bound)" if partial and
                                                   any(c is not None for c in cost) else "")
            if arm == "clsdd":
                hum = _num(gate.get(spec)) if logged and spec in gate else ("n/a" if not logged
                                                                           else "none logged")
            else:
                hum = "none in protocol"
            rows.append([spec, ARM_NAME[arm], len(runs), _stat(sess), _stat(dur, _fixed(1)),
                         cost_cell, unk, hum])
            known = [c for c in cost if c is not None]
            per_arm[arm] = dict(sess=mean(sess) if sess else None,
                                dur=mean([x for x in dur if x is not None]) if any(
                                    x is not None for x in dur) else None,
                                dur_partial=dunk > 0,
                                cost=mean(known) if known else None, cost_partial=partial)
        if set(d.arms) == set(ARMS):
            b, c = per_arm["baseline"], per_arm["clsdd"]
            verdicts.append(["sessions per run", spec, _num(b["sess"]), _num(c["sess"]),
                             _better(b["sess"], c["sess"], lower=True)])
            verdicts.append(["agent wall-clock", spec, _fixed(1)(b["dur"]), _fixed(1)(c["dur"]),
                             _better(b["dur"], c["dur"], lower=True, b_partial=b["dur_partial"],
                                     c_partial=c["dur_partial"])])
            verdicts.append(["known cost (API-equivalent USD)", spec, _fixed(2)(b["cost"]),
                             _fixed(2)(c["cost"]),
                             _better(b["cost"], c["cost"], lower=True,
                                     b_partial=b["cost_partial"], c_partial=c["cost_partial"])])
    out += _table(["Spec", "Arm", "Runs", "Sessions per run, mean [min–max]",
                   "Agent wall-clock per run (min)", "Known cost per run (USD)",
                   "Sessions of unknown cost", "Human gate minutes (all runs)"],
                  rows, ["sessions.csv", "human-time.csv"])
    unk_total = sum(r[6] for r in rows)
    notes.append(f"Cost: {_plural(unk_total, 'session')} had no `total_cost_usd` recorded "
                 "(typically a session killed at the 1800 s timeout). They are shown as n/a, "
                 "never as 0; a per-run figure that includes one is marked as a lower bound.")
    if sum(unknown_dur.values()):
        notes.append(f"Wall-clock: {_plural(sum(unknown_dur.values()), 'session')} had no "
                     "`duration_s` recorded and are not in the sums.")
    if not logged:
        notes.append("Human gate time: not logged yet in data/human-time.csv, shown as n/a.")
    out += [f"- {n}" for n in notes] + [""]

    # totals per arm
    tot = []
    for arm in d.arms:
        rr = [r for r in d.s if r["arm"] == arm]
        timeouts = sum(1 for r in rr if not _truthy(r.get("ok")) and
                       (_float(r.get("duration_s")) or 0) >= TIMEOUT_S)
        du, _dm = _sum_per_run(rr, "duration_s", 60.0)
        co, cm = _sum_per_run(rr, "cost_usd")
        cost = (f"{_fixed(2)(co)} known cost, plus {_plural(cm, 'session')} of unknown cost"
                if co is not None else f"n/a: all {_plural(cm, 'session')} of unknown cost")
        tot.append([ARM_NAME[arm], len(d.runs(arm)), len(rr), timeouts, _fixed(1)(du), cost])
    out += ["### Totals per arm", ""]
    out += _table(["Arm", "Runs", "Sessions", "Sessions that hit the 1800 s timeout",
                   "Agent wall-clock, total (min)", "API-equivalent `total_cost_usd` (USD)"],
                  tot, ["sessions.csv"])
    if shared:
        out += ["### Shared by both arms", "",
                "Gate 1 (spec approval) is needed whichever way the specs are built.", ""]
        out += _table(["Date", "Task", "Spec", "Minutes"],
                      [[r.get("date"), r.get("task"), r.get("spec"), r.get("minutes")]
                       for r in shared], ["human-time.csv"])
    if verdicts:
        out += ["### Who did better on cost", ""]
        out += _table(["Measure", "Spec", "Baseline", "CL-SDD", "Better"], verdicts,
                      ["sessions.csv"])
        out += _verdict_lines(verdicts)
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
           "by a separate session that saw only the specs, hashed and never visible to either "
           "arm, plus the harness restart-persistence check.",
           "- Isolation: each arm run in a fresh workspace outside the repo, with a per-session "
           "audit of out-of-bounds file access; a contaminated arm run is excluded.",
           "- Adjudication: every referee failure classified by the owner under rules fixed "
           "before the first run (docs/adjudication-rules.md).", ""]
    _g, _s, evaluation, logged = _human(d)
    if logged:
        out += ["Owner time spent on the evaluation itself (not on gates):", ""]
        out += _table(["Date", "Task", "Spec", "Run", "Minutes"],
                      [[r.get("date"), r.get("task"), r.get("spec"), r.get("run"),
                        r.get("minutes")] for r in evaluation], ["human-time.csv"])
    else:
        out += ["Owner time on the evaluation: not logged yet in data/human-time.csv.", ""]
    return out


def _escaped(d: Data) -> tuple[list[str], list[list]]:
    ref = d.f["referee.csv"]
    scored = {(r["arm"], _run(r), r["stage"]) for r in ref if r.get("test_id") and r.get("outcome")}
    defects: dict[tuple, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for r in d.adj:
        if r["classification"].strip() == "real":
            defects[(r["arm"], _run(r), r["stage"])][r["severity"].strip()].add(
                r["defect_id"].strip())
    stages = _specs(ref, "stage")
    rows, verdicts, unscored = [], [], []
    for stage in stages:
        tot = {}
        for arm in d.arms:
            runs = d.runs(arm)
            ok = [run for run in runs if (arm, run, stage) in scored]
            unscored += [f"{ARM_NAME[arm]} run {run} {stage}" for run in runs if run not in ok]
            per = {s: [float(len(defects[(arm, run, stage)][s])) for run in ok]
                   for s in SEVERITIES}
            total = [float(sum(len(defects[(arm, run, stage)][s]) for s in SEVERITIES))
                     for run in ok]
            rows.append([stage, ARM_NAME[arm], len(ok)] + [_stat(per[s]) for s in SEVERITIES]
                        + [_stat(total)])
            tot[arm] = mean(total) if total else None
        if set(d.arms) == set(ARMS):
            verdicts.append(["escaped defects", stage, _num(tot["baseline"]), _num(tot["clsdd"]),
                             _better(tot["baseline"], tot["clsdd"], lower=True)])
    out = ["### Escaped defects by severity", "",
           "Adjudicated real defects only, counted once per defect id, per run, against the code "
           "as delivered at each stage. Referee-test errors, spec ambiguities and superseded "
           "tests count against neither arm.", ""]
    out += _table(["Stage", "Arm", "Runs scored", "S1", "S2", "S3", "Total"], rows,
                  ["adjudication.csv", "referee.csv"])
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


def _verifier(d: Data) -> list[str]:
    v = [r for r in d.f["verify.csv"] if r["arm"] == "clsdd"]
    by: dict[tuple, list[dict]] = defaultdict(list)
    for r in v:
        if (r.get("cycle") or "").strip():
            by[(r["spec"], _run(r))].append(r)
    for k in by:
        by[k].sort(key=lambda r: int(r["cycle"]))
    rows, caught, missing = [], defaultdict(list), 0
    for (spec, run), cyc in sorted(by.items()):
        first, last = cyc[0], cyc[-1]
        rows.append([spec, run, len(cyc), first.get("verdict") or "n/a",
                     last.get("verdict") or "n/a", last.get("mode") or "n/a",
                     last.get("notes") or ""])
        vals = [_float(r.get("failed_acs_count")) for r in cyc[:-1]]
        missing += sum(x is None for x in vals)
        caught[spec].append(None if any(x is None for x in vals) else float(sum(vals)))
    out = ["### CL-SDD verifier (Gate 3)", "",
           "Final verifier verdict per spec and run (the last cycle is what was delivered).", ""]
    out += _table(["Spec", "Run", "Cycles", "Cycle 1 verdict", "Final verdict", "Mode", "Notes"],
                  rows, ["verify.csv"])
    yrows = []
    for spec in sorted({k[0] for k in by}):
        firsts = [by[k][0].get("verdict") for k in by if k[0] == spec]
        known = [x for x in firsts if x]
        yrows.append([spec, f"{sum(x == 'Pass' for x in known)} of {len(known)}",
                      len(firsts) - len(known)])
    out += ["First-pass Gate 3 yield: runs whose first verification passed.", ""]
    out += _table(["Spec", "Passed first time", "Runs with no cycle 1 verdict"], yrows,
                  ["verify.csv"])
    crows = [[spec, len(vals), _stat(vals)] for spec, vals in sorted(caught.items())]
    out += ["Defects caught by the verifier before delivery: the sum of `failed_acs_count` over "
            "non-final cycles, per run.", ""]
    out += _table(["Spec", "Runs", "Failed ACs caught before delivery, mean [min–max]"], crows,
                  ["verify.csv"])
    if missing:
        out += [f"- {_plural(missing, 'non-final cycle')} had no failed-AC count; that run's "
                "figure is n/a.", ""]
    return out


def _mutation(d: Data) -> tuple[list[str], list[list]]:
    m = d.f["mutation.csv"]
    out = ["### Mutation catch rate", "",
           "`cl-sdd mutate` against each arm's own test suite at its final (SPEC-004) code: the "
           "share of mutants its tests kill.", ""]
    if "mutation.csv" in d.missing:
        return out + ["data/mutation.csv not found: measure not reported.", ""], []
    out += _table(["Arm", "Run", "Mutants", "Killed", "Timeouts", "Catch rate", "Notes"],
                  [[ARM_NAME.get(r["arm"], r["arm"]), r["run"], r.get("total") or "n/a",
                    r.get("killed") or "n/a", r.get("timeouts") or "n/a",
                    r.get("catch_rate") or "n/a", r.get("notes")] for r in m],
                  ["mutation.csv"])
    rows, means, nas = [], {}, []
    for arm in d.arms:
        vals = [_float(r.get("catch_rate")) for r in m if r["arm"] == arm]
        known = [x for x in vals if x is not None]
        rows.append([ARM_NAME[arm], len(known), _stat(known, _fixed(2)) if known else "n/a"])
        means[arm] = mean(known) if known else None
        if len(vals) - len(known):
            nas.append(f"{ARM_NAME[arm]}: {_plural(len(vals) - len(known), 'run')} without a "
                       "catch rate")
    out += _table(["Arm", "Runs with a rate", "Catch rate, mean [min–max]"], rows,
                  ["mutation.csv"])
    if nas:
        out += [f"- Left out of the mean, not counted as 0: {'; '.join(nas)}.", ""]
    v = []
    if set(d.arms) == set(ARMS):
        v.append(["mutation catch rate", "SPEC-004", _fixed(2)(means["baseline"]),
                  _fixed(2)(means["clsdd"]),
                  _better(means["baseline"], means["clsdd"], lower=False)])
    return out, v


def _size(d: Data) -> list[str]:
    out = ["### Lines of code and tests", ""]
    if "size.csv" in d.missing:
        return out + ["data/size.csv not found: measure not reported.", ""]
    z = d.f["size.csv"]
    rows, nas = [], 0
    for spec in _specs(z):
        for arm in d.arms:
            rr = [r for r in z if r["arm"] == arm and r["spec"] == spec]
            cols = [[_float(r.get(c)) for r in rr] for c in ("app_loc", "test_loc",
                                                               "test_count")]
            nas += sum(x is None for c in cols for x in c)
            rows.append([spec, ARM_NAME[arm], len(rr)] + [_stat(c) for c in cols])
    out += _table(["Spec", "Arm", "Runs", "App LOC", "Test LOC", "Test count"], rows,
                  ["size.csv"])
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


# ------------------------------------------------------------------ entry points

def render(repo: Path) -> str:
    d = Data(Path(repo))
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
    out += _verifier(d)
    mut, v2 = _mutation(d)
    out += mut
    out += _size(d)
    out += _gate4(d)
    if v1 or v2:
        out += ["### Who did better on quality", ""]
        out += _table(["Measure", "Spec", "Baseline", "CL-SDD", "Better"], v1 + v2,
                      ["adjudication.csv", "referee.csv", "mutation.csv"])
        out += _verdict_lines(v1 + v2)
    out += _adjudication(d)
    out += _integrity(d)
    narrative = d.repo / NARRATIVE
    if narrative.is_file():
        out += [narrative.read_text(encoding="utf-8").rstrip(), ""]
    out += ["## How to re-run", "", "See [docs/rerun.md](docs/rerun.md).", ""]
    return "\n".join(out)


def main(repo: Path, out: Path | None = None) -> int:
    md = render(repo)
    if out is None:
        print(md)
    else:
        Path(out).write_text(md, encoding="utf-8", newline="\n")
        print(f"wrote {out}")
    return 0
