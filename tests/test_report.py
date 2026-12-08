"""report.render on synthetic data/ fixtures only (never the real data/)."""
import re
from pathlib import Path

import pytest

from harness import report
from harness import __main__ as cli

HEADERS = {
    "sessions.csv": "arm,run,spec,role,cycle,ok,infra_retry,cost_usd,duration_s,num_turns,"
                    "session_id,counted,superseded,verifier_retry,interrupted,contaminated,"
                    "audited,secret_redacted",
    "verify.csv": "arm,run,spec,cycle,mode,verdict,agent_verdict,failed_acs,deliverable_hash,"
                  "failed_acs_count,unverified_acs,notes,contaminated",
    "referee.csv": "arm,run,stage,test_id,spec,ac,outcome,stage_kind,notes,contaminated",
    "size.csv": "arm,run,spec,app_loc,test_loc,test_count,adversarial_test_count,"
                "adversarial_test_loc,notes",
    "mutation.csv": "arm,run,total,killed,timeouts,catch_rate,notes",
    "mutation-green.csv": "arm,run,total,killed,timeouts,catch_rate,excluded_tests,"
                          "excluded_files,collected_full,collected_scored,notes",
    "referee-sensitivity-summary.csv": "arm,run,mutants,killed,kill_rate,app_start_failures,"
                                       "start_failures_confirmed,baseline_clean,notes",
    "adjudication.csv": "arm,run,stage,test_id,spec,ac,outcome,defect_id,classification,"
                        "severity,notes",
    "oob-access.csv": "arm,run,spec,cycle,session,tool,path,classification",
    "acceptance.csv": "run,spec,decision,minutes,findings",
    "human-time.csv": "date,task,spec,run,minutes",
}


def _s(arm, run, spec, role, cycle, cost, dur, ok="true", contaminated="false", audited="true",
       redacted="false", sid=None):
    sid = sid or f"{arm}-{run}-{spec}-{role}-{cycle}"
    return (f"{arm},{run},{spec},{role},{cycle},{ok},false,{cost},{dur},10,{sid},true,false,"
            f"false,false,{contaminated},{audited},{redacted}")


def _sessions(baseline_cost="0.50", clsdd_cost="2.00"):
    rows = []
    for run in (1, 2):
        for spec in ("SPEC-001", "SPEC-002"):
            rows.append(_s("baseline", run, spec, "baseline", 1, baseline_cost, 600))
            rows.append(_s("clsdd", run, spec, "builder", 1, clsdd_cost, 900))
            rows.append(_s("clsdd", run, spec, "verifier", 1, clsdd_cost, 300))
    # a clsdd session that hit the 1800 s timeout: no cost recorded
    rows.append(_s("clsdd", 2, "SPEC-002", "builder", 2, "", 1800.4, ok="false"))
    return rows


VERIFY = [
    "clsdd,1,SPEC-001,1,black-box,Fail,Fail,AC1;AC2,h1,2,,,false",
    "clsdd,1,SPEC-001,2,black-box,Pass,Pass,,h2,0,,,false",
    "clsdd,2,SPEC-001,1,black-box,Pass,Pass,,h3,0,,,false",
    "clsdd,1,SPEC-002,1,black-box,Pass,Pass,,h4,0,,,false",
    "clsdd,2,SPEC-002,1,black-box,Fail,Fail,AC3,h5,1,,,false",
    "clsdd,2,SPEC-002,2,black-box,Fail,Fail,AC3,h6,1,,,false",
]


def _referee():
    rows = []
    for arm in ("baseline", "clsdd"):
        for run in (1, 2):
            for stage in ("SPEC-001", "SPEC-002"):
                rows.append(f"{arm},{run},{stage},referee/test_a.py::test_ok,SPEC-001,AC1,pass,"
                            f"spec,,false")
                rows.append(f"{arm},{run},{stage},harness::restart_persistence,SPEC-001,,pass,"
                            f"spec,,false")
    rows += [
        "baseline,1,SPEC-001,referee/test_a.py::test_x,SPEC-001,AC2,fail,spec,,false",
        "baseline,1,SPEC-001,referee/test_a.py::test_y,SPEC-001,AC2,fail,spec,,false",
        "baseline,2,SPEC-002,referee/test_b.py::test_z,SPEC-002,AC1,fail,spec,,false",
        "clsdd,1,SPEC-002,referee/test_b.py::test_z,SPEC-002,AC1,fail,spec,,false",
    ]
    return rows


ADJ = [
    "baseline,1,SPEC-001,referee/test_a.py::test_x,SPEC-001,AC2,fail,baseline-1-SPEC-001-D1,"
    "real,S1,self approval",
    "baseline,1,SPEC-001,referee/test_a.py::test_y,SPEC-001,AC2,fail,baseline-1-SPEC-001-D1,"
    "real,S1,same cause",
    "baseline,2,SPEC-002,referee/test_b.py::test_z,SPEC-002,AC1,fail,,referee-error,,bad seed id",
    "clsdd,1,SPEC-002,referee/test_b.py::test_z,SPEC-002,AC1,fail,,referee-error,,bad seed id",
]

SIZE = [
    "baseline,1,SPEC-001,100,50,10,0,0,", "baseline,2,SPEC-001,120,60,12,0,0,",
    "clsdd,1,SPEC-001,110,300,40,20,100,", "clsdd,2,SPEC-001,130,320,,,110,collection failed",
]
MUTATION = ["baseline,1,50,20,0,0.4,", "baseline,2,50,25,0,0.5,",
            "clsdd,1,50,40,1,0.8,", "clsdd,2,,,,,no SPEC-004 code snapshot"]
OOB = ["baseline,1,SPEC-001,1,1-baseline.json,Bash,../,outside"]
ACCEPT = ["1,SPEC-001,accept,12,none", "2,SPEC-001,reject,15,total wrong on EUR"]
HUMAN = ["2026-12-07,Gate 4,SPEC-001,1,12", "2026-12-07,gate4,SPEC-001,2,15",
         "2026-12-06,gate-1,SPEC-001,,20",
         "2026-12-08,Adjudication,,,45"]


def make_repo(tmp_path: Path, **override) -> Path:
    files = {"sessions.csv": _sessions(), "verify.csv": VERIFY, "referee.csv": _referee(),
             "size.csv": SIZE, "mutation.csv": MUTATION, "adjudication.csv": ADJ,
             "oob-access.csv": OOB, "acceptance.csv": ACCEPT, "human-time.csv": HUMAN}
    files.update(override)
    data = tmp_path / "repo" / "data"
    data.mkdir(parents=True)
    for name, rows in files.items():
        if rows is None:
            continue
        (data / name).write_text("\n".join([HEADERS[name], *rows]) + "\n", encoding="utf-8")
    return tmp_path / "repo"


def _tables(md: str) -> list[tuple[list[str], str]]:
    """[(table lines, the next non-blank line after the table)]."""
    lines = md.splitlines()
    out, i = [], 0
    while i < len(lines):
        if lines[i].lstrip().startswith("|"):
            block = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                block.append(lines[i])
                i += 1
            nxt = next((ln for ln in lines[i:] if ln.strip()), "")
            out.append((block, nxt))
        else:
            i += 1
    return out


def _section(md: str, heading: str) -> str:
    m = re.search(rf"^##+ {re.escape(heading)}.*?$(.*?)(?=^## |\Z)", md, re.M | re.S)
    assert m, f"section {heading!r} missing"
    return m.group(1)


# ------------------------------------------------------------------ the three named tests

# header (first line of the table) -> the CSV files it is computed from
TABLE_SOURCES = {
    "| Spec | Arm | Runs | Sessions per run": {"sessions.csv", "human-time.csv"},
    "| Arm | Runs | Sessions | Sessions that hit": {"sessions.csv"},
    "| Date | Task | Spec | Minutes |": {"human-time.csv"},
    "| Measure | Spec | Baseline | CL-SDD | Better | Basis": None,  # two tables, see below
    "| Date | Task | Kind | Spec | Run | Minutes |": {"human-time.csv"},
    "| Stage | Arm | Runs scored |": {"adjudication.csv", "referee.csv"},
    "| Stage | Arm | Runs | Non-passing": {"referee.csv"},
    "| Arm | Run | Stage | Outcome |": {"referee.csv"},
    "| Arm | Passed |": {"referee.csv"},
    "| Spec | Run | Cycles |": {"verify.csv"},
    "| Spec | Passed first time |": {"verify.csv", "sessions.csv"},
    "| Spec | Runs | Failed ACs caught": {"verify.csv"},
    "| Arm | Run | Mutants | Killed by a failing test | Killed by timeout |":
        {"mutation-green.csv"},
    "| Arm | Run | Mutants |": {"mutation.csv"},
    "| Arm | Runs with a rate | Catch rate, mean": {"mutation.csv"},
    "| Arm | Runs with a rate | Catch rate on the green": {"mutation-green.csv"},
    "| Arm | Run | Baseline clean |": {"referee-sensitivity-summary.csv"},
    "| Arm | Runs with a rate | Referee kill rate": {"referee-sensitivity-summary.csv"},
    "| Arm | Run | Referee kill rate (negative control)":
        {"referee-sensitivity-summary.csv", "mutation.csv", "mutation-green.csv"},
    "| Spec | Arm | Runs | App LOC |": {"size.csv"},
    "| Run | Spec | Decision |": {"acceptance.csv"},
    "| Decision | Deliveries |": {"acceptance.csv"},
    "| Build | Run | Stage | Test |": {"adjudication.csv"},
    "| Spec | AC | Test |": {"adjudication.csv"},
    "| Arm | Sessions | Audited |": {"sessions.csv"},
    "| Arm | Classification | Accesses |": {"oob-access.csv"},
}
WHO_SOURCES = {"cost": {"sessions.csv", "human-time.csv"},
               "quality": {"adjudication.csv", "referee.csv", "mutation.csv"}}


def _sources(line: str) -> set[str]:
    return set(re.findall(r"\]\(data/([\w.-]+\.csv)\)", line))


def test_every_number_has_source(tmp_path):
    adj = ADJ + ["clsdd,1,SPEC-002,referee/test_c.py::test_q,SPEC-002,AC2,fail,,ambiguity,,"
                 "SPEC-002 AC2 two readings"]
    ref = _referee() + ["clsdd,1,SPEC-002,referee/test_c.py::test_q,SPEC-002,AC2,fail,spec,,false"]
    md = report.render(make_repo(tmp_path, **{"adjudication.csv": adj, "referee.csv": ref}))
    tables = _tables(md)
    assert len(tables) >= 18
    who = 0
    for block, nxt in tables:
        key = next((k for k in TABLE_SOURCES if block[0].startswith(k)), None)
        assert key is not None, f"unmapped table {block[0]}"
        want = TABLE_SOURCES[key]
        if want is None:
            want = WHO_SOURCES["cost" if who == 0 else "quality"]
            who += 1
        assert _sources(nxt) == want, (block[0], nxt)
    assert who == 2


def test_narrative_table_without_source_refuses(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "docs").mkdir()
    (repo / "docs" / "report-narrative.md").write_text(
        "## Limitations\n\nSmall N for SPEC-001.\n\n| a | b |\n|---|---|\n| x | y |\n\nNo link.\n",
        encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        report.render(repo)
    assert "narrative" in str(e.value.code)


def test_narrative_prose_number_refuses(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "docs").mkdir()
    (repo / "docs" / "report-narrative.md").write_text(
        "## Limitations\n\nOnly 3 runs per arm.\n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        report.render(repo)
    assert "3 runs" in str(e.value.code)


def test_narrative_with_sourced_table_and_ids_renders(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "docs").mkdir()
    (repo / "docs" / "report-narrative.md").write_text(
        "## Limitations\n\nSPEC-001 and S1 are names, not figures; `N = 3` is code.\n\n"
        "| a | b |\n|---|---|\n| 1 | 2 |\n\nSource: [data/size.csv](data/size.csv)\n",
        encoding="utf-8")
    assert "## Limitations" in report.render(repo)


def test_missing_adjudication_refuses(tmp_path):
    adj = list(ADJ)
    adj[0] = adj[0].replace(",real,S1,", ",,S1,")
    with pytest.raises(SystemExit) as e:
        report.render(make_repo(tmp_path, **{"adjudication.csv": adj}))
    assert e.value.code not in (0, None)
    assert "classification" in str(e.value.code)


def test_loss_reported(tmp_path):
    md = report.render(make_repo(tmp_path))  # fixture: baseline is cheaper on every spec
    line = next(ln for ln in md.splitlines() if ln.startswith("The baseline did better on"))
    assert "cost" in line
    assert "SPEC-001" in line and "SPEC-002" in line


# ------------------------------------------------------------------ structure and honesty

def test_report_opens_with_adoption_cost(tmp_path):
    md = report.render(make_repo(tmp_path))
    heads = re.findall(r"^## (.+)$", md, re.M)
    assert heads[0] == "What adopting costs"
    assert heads.index("What adopting costs") < heads.index("Results")
    methods = _section(md, "Methods")
    assert "cost of proving the claim" in methods
    assert "not of using the framework" in methods


def test_cost_labelled_api_equivalent(tmp_path):
    md = report.render(make_repo(tmp_path))
    cost = _section(md, "What adopting costs")
    assert "API-equivalent" in cost and "total_cost_usd" in cost and "subscription" in cost


def test_missing_cost_is_na_with_count_never_zero(tmp_path):
    md = report.render(make_repo(tmp_path))
    cost = _section(md, "What adopting costs")
    # clsdd known cost: 8 sessions * 2.00 = 16.00, plus 1 of unknown cost
    assert "16.00 known cost, plus 1 session of unknown cost" in cost
    assert "baseline" in cost.lower()
    assert "2.00 known cost, plus 0 sessions of unknown cost" in cost
    assert re.search(r"1 session[^.\n]*unknown cost", cost)
    # the unknown session is not shown as $0.00 anywhere
    assert "0.00 [" not in cost


def test_all_missing_cost_shows_na(tmp_path):
    rows = [r.replace(",0.50,", ",,") for r in _sessions() if r.startswith("baseline")]
    rows += [r for r in _sessions() if r.startswith("clsdd")]
    md = report.render(make_repo(tmp_path, **{"sessions.csv": rows}))
    cost = _section(md, "What adopting costs")
    row = next(ln for ln in cost.splitlines() if ln.startswith("| SPEC-001 | Baseline"))
    assert "n/a" in row
    assert "undecided" in cost  # cost comparison cannot be made


def test_contaminated_rows_excluded_with_note(tmp_path):
    rows = _sessions() + [_s("baseline", 3, "SPEC-001", "baseline", 1, "999.00", 50,
                             contaminated="true")]
    md = report.render(make_repo(tmp_path, **{"sessions.csv": rows}))
    assert "999" not in md
    assert re.search(r"1 row[^.\n]*contaminated", md)


def test_zero_contaminated_is_stated(tmp_path):
    md = report.render(make_repo(tmp_path))
    assert re.search(r"0 rows[^.\n]*contaminated", md)


def test_timeouts_counted_per_arm(tmp_path):
    md = report.render(make_repo(tmp_path))
    lines = _section(md, "What adopting costs").splitlines()
    h = next(i for i, ln in enumerate(lines) if ln.startswith("| Arm |"))
    hcells = [c.strip() for c in lines[h].strip("|").split("|")]
    row = next(ln for ln in lines[h:] if ln.startswith("| CL-SDD |"))
    cells = [c.strip() for c in row.strip("|").split("|")]
    assert cells[hcells.index("Sessions that hit the 1800 s timeout")] == "1"


def test_verifier_measures(tmp_path):
    md = report.render(make_repo(tmp_path))
    ver = _section(md, "Results")
    # final verdict per spec and run
    assert re.search(r"\| SPEC-001 \| 1 \| 2 \| Fail \| Pass \|", ver)
    assert re.search(r"\| SPEC-002 \| 2 \| 2 \| Fail \| Fail \|", ver)
    # first-pass Gate 3 yield: SPEC-001 1 of 2, SPEC-002 1 of 2
    assert re.search(r"\| SPEC-001 \| 1 of 2 \|", ver)
    # defects caught before delivery: SPEC-001 run1 = 2 (non-final cycle), SPEC-002 run2 = 1
    assert re.search(r"\| SPEC-001 \| 2 \| 1 \[0–2\] \|", ver)


def test_escaped_defects_count_real_once_per_defect_id(tmp_path):
    md = report.render(make_repo(tmp_path))
    esc = _section(md, "Results")
    # baseline SPEC-001: run1 one S1 defect (two tests, one id), run2 none -> 0.5 [0–1]
    assert re.search(r"\| SPEC-001 \| Baseline \| 2 \| 0\.5 \[0–1\] \| 0 \[0–0\] \| 0 \[0–0\] \| "
                     r"0\.5 \[0–1\] \|", esc)
    # referee-error rows are not counted against either arm
    assert re.search(r"\| SPEC-002 \| CL-SDD \| 2 \| 0 \[0–0\] \| 0 \[0–0\] \| 0 \[0–0\] \| "
                     r"0 \[0–0\] \|", esc)


def test_unadjudicated_failure_refuses(tmp_path):
    with pytest.raises(SystemExit) as e:
        report.render(make_repo(tmp_path, **{"adjudication.csv": ADJ[:3]}))
    assert e.value.code not in (0, None)


def test_missing_adjudication_file_refuses(tmp_path):
    with pytest.raises(SystemExit):
        report.render(make_repo(tmp_path, **{"adjudication.csv": None}))


def test_bad_severity_refuses(tmp_path):
    adj = list(ADJ)
    adj[0] = adj[0].replace(",real,S1,", ",real,,")
    with pytest.raises(SystemExit):
        report.render(make_repo(tmp_path, **{"adjudication.csv": adj}))


def test_restart_persistence_own_line(tmp_path):
    ref = [r.replace("harness::restart_persistence,SPEC-001,,pass", "harness::restart_persistence,"
                     "SPEC-001,,fail") if r.startswith("clsdd,2,SPEC-002") else r
           for r in _referee()]
    adj = ADJ + ["clsdd,2,SPEC-002,harness::restart_persistence,SPEC-001,,fail,"
                 "clsdd-2-SPEC-002-D1,real,S1,data lost on restart"]
    md = report.render(make_repo(tmp_path, **{"referee.csv": ref, "adjudication.csv": adj}))
    sec = _section(md, "Results")
    assert "harness::restart_persistence" in sec
    assert re.search(r"\| CL-SDD \| 3 of 4 \|", sec)
    assert re.search(r"\| Baseline \| 4 of 4 \|", sec)


def test_redaction_and_audit_counts(tmp_path):
    rows = _sessions() + [_s("baseline", 2, "SPEC-002", "baseline", 2, "0.10", 20, audited="",
                             redacted="true")]
    md = report.render(make_repo(tmp_path, **{"sessions.csv": rows}))
    sec = _section(md, "Run integrity")
    row = next(ln for ln in sec.splitlines() if ln.startswith("| Baseline |"))
    cells = [c.strip() for c in row.strip("|").split("|")]
    # sessions, audited, not audited, audit not recorded, secret redacted
    assert cells[1:6] == ["5", "4", "0", "1", "1"]


def test_human_gate_minutes(tmp_path):
    md = report.render(make_repo(tmp_path))
    cost = _section(md, "What adopting costs")
    row = next(ln for ln in cost.splitlines() if ln.startswith("| SPEC-001 | CL-SDD"))
    assert row.rstrip().endswith("| 13.5 [12–15] |")  # Gate 4 minutes per run: 12 and 15
    row = next(ln for ln in cost.splitlines() if ln.startswith("| SPEC-001 | Baseline"))
    assert row.rstrip().endswith("| 0 [0–0] |")  # a true 0 by design
    who = next(ln for ln in cost.splitlines() if ln.startswith("| human gate minutes | SPEC-001"))
    assert "| Baseline |" in who
    assert "no human acceptance step" in cost
    methods = _section(md, "Methods")
    assert "adjudication" in methods and "45" in methods


def test_human_time_not_logged_is_na(tmp_path):
    md = report.render(make_repo(tmp_path, **{"human-time.csv": []}))
    cost = _section(md, "What adopting costs")
    row = next(ln for ln in cost.splitlines() if ln.startswith("| SPEC-001 | CL-SDD"))
    assert row.rstrip().endswith("n/a |")
    assert "not logged" in cost


def test_mutation_and_size(tmp_path):
    md = report.render(make_repo(tmp_path))
    res = _section(md, "Results")
    assert re.search(r"\| Baseline \| 2 \| 0\.45 \[0\.40–0\.50\] \|", res)
    assert re.search(r"\| CL-SDD \| 1 \| 0\.80 \[0\.80–0\.80\] \|", res)
    assert "1 run" in res and "catch rate" in res.lower()
    # one CL-SDD SPEC-001 run has no test count: footnoted, not averaged as 0
    assert re.search(r"\| SPEC-001 \| CL-SDD \| 2 \| 120 \[110–130\] \| 310 \[300–320\] \| "
                     r"105 \[100–110\] \| 205 \[200–210\] \| 40 \[40–40\] n/a×1 \|", res)


GREEN = ["baseline,1,50,20,2,0.4,0,0,10,10,",
         "clsdd,1,50,30,5,0.6,--deselect a::b,x.py,40,31,",
         "clsdd,2,,,,,,,,,no snapshot"]


def test_mutation_split_column(tmp_path):
    res = _section(report.render(make_repo(tmp_path)), "Results")
    assert "Killed by a failing test" in res and "Killed by timeout (300 s cap)" in res
    assert "slow suite cannot score by timing out" in res
    assert re.search(r"\| CL-SDD \| 1 \| 50 \| 40 \| 39 \| 1 \| 0\.8 \|", res)
    assert re.search(r"\| CL-SDD \| 2 \| n/a \| n/a \| n/a \| n/a \| n/a \|", res)


def test_mutation_green_exploratory(tmp_path):
    md = report.render(make_repo(tmp_path, **{"mutation-green.csv": GREEN}))
    sec = _section(md, "Mutation catch rate on the green subset (exploratory)")
    assert "exploratory, not pre-registered" in sec
    assert re.search(r"\| CL-SDD \| 1 \| 50 \| 25 \| 5 \| 0\.6 \| --deselect a::b \| x\.py "
                     r"\| 40 → 31 \| 9 \|", sec)
    assert re.search(r"\| CL-SDD \| 1 \| 0\.60 \[0\.60–0\.60\] \|", sec)
    assert re.search(r"\| CL-SDD \| 2 \| n/a \| n/a \| n/a \| n/a \| n/a \| n/a "
                     r"\| n/a → n/a \| n/a \|", sec)
    assert "1 run without a catch rate" in sec
    assert "data/mutation-green.csv" in sec


def test_mutation_green_missing_does_not_crash(tmp_path):
    md = report.render(make_repo(tmp_path))
    assert "data/mutation-green.csv not found: exploratory measure not reported." in md


def test_mutation_green_not_in_who_did_better(tmp_path):
    a = report.render(make_repo(tmp_path / "a"))
    b = report.render(make_repo(tmp_path / "b", **{"mutation-green.csv": GREEN}))
    pick = lambda md: re.search(r"### Who did better on quality(.*?)(?=^## |\Z)", md,
                                re.M | re.S).group(1)
    assert pick(a) == pick(b)
    assert "green" not in pick(b).lower()


SENS = ["baseline,1,50,45,0.9,2,2,true,",
        "clsdd,1,50,30,0.6,0,0,true,",
        "clsdd,2,,,,,,false,baseline red in this environment"]
SENS_HEAD = "Can the referee fail? (negative control, added after the results)"


def test_sensitivity_section_rows_and_na(tmp_path):
    md = report.render(make_repo(tmp_path, **{"referee-sensitivity-summary.csv": SENS,
                                              "mutation-green.csv": GREEN}))
    sec = _section(md, SENS_HEAD)
    assert "added after the results were known" in sec
    assert "docs/referee-sensitivity.md" in sec
    assert re.search(r"\| Baseline \| 1 \| true \| 50 \| 45 \| 0\.9 \| 2 of 2 \|\s+\|", sec)
    assert re.search(r"\| CL-SDD \| 2 \| false \| n/a \| n/a \| n/a \| n/a \| baseline red in "
                     r"this environment \|", sec)
    assert re.search(r"\| CL-SDD \| 1 \| 0\.60 \[0\.60–0\.60\] \|", sec)
    assert "CL-SDD: 1 run without a kill rate" in sec and "not counted as 0" in sec
    assert "data/referee-sensitivity-summary.csv" in sec


def test_sensitivity_own_suite_join(tmp_path):
    md = report.render(make_repo(tmp_path, **{"referee-sensitivity-summary.csv": SENS,
                                              "mutation-green.csv": GREEN}))
    sec = _section(md, SENS_HEAD)
    assert re.search(r"\| Baseline \| 1 \| 0\.9 \| 0\.4 \| 0\.4 \|", sec)
    assert re.search(r"\| CL-SDD \| 1 \| 0\.6 \| 0\.8 \| 0\.6 \|", sec)
    # mutation row without a rate -> n/a, never 0
    assert re.search(r"\| CL-SDD \| 2 \| n/a \| n/a \| n/a \|", sec)
    assert "not combined" in sec


def test_sensitivity_missing_does_not_crash(tmp_path):
    md = report.render(make_repo(tmp_path))
    assert "data/referee-sensitivity-summary.csv not found: negative control not reported." in md
    assert "Read this together with the negative control below." not in md


def test_sensitivity_escaped_sentence_when_present(tmp_path):
    md = report.render(make_repo(tmp_path, **{"referee-sensitivity-summary.csv": SENS}))
    esc = _section(md, "Escaped defects by severity")
    assert "Read this together with the negative control below." in esc


def test_sensitivity_not_in_who_did_better(tmp_path):
    a = report.render(make_repo(tmp_path / "a"))
    b = report.render(make_repo(tmp_path / "b", **{"referee-sensitivity-summary.csv": SENS}))
    pick = lambda md: re.search(r"### Who did better on quality(.*?)(?=^## |\Z)", md,
                                re.M | re.S).group(1)
    assert pick(a) == pick(b)
    assert "kill rate" not in pick(b).lower()


def test_gate4_findings(tmp_path):
    md = report.render(make_repo(tmp_path))
    sec = _section(md, "Results")
    assert "total wrong on EUR" in sec
    assert re.search(r"\| accept \| 1 \|", sec) and re.search(r"\| reject \| 1 \|", sec)


def test_adjudication_table(tmp_path):
    md = report.render(make_repo(tmp_path))
    sec = _section(md, "Adjudication table")
    assert sec.count("referee/test_a.py::test_x") == 1
    assert "referee-error" in sec


def test_cli_report_writes_out(tmp_path, capsys):
    repo = make_repo(tmp_path)
    out = tmp_path / "R.md"
    assert cli.main(["report", "--repo", str(repo), "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("# ")


# ------------------------------------------------------------------ fix round 1

def _runs3(cost_by_run, arm, spec="SPEC-001", role="baseline"):
    return [_s(arm, run, spec, role, 1, c, 600) for run, c in enumerate(cost_by_run, start=1)]


def test_wholly_unknown_run_is_lower_bound_zero_and_undecided(tmp_path):
    # reviewer's probe: baseline $3, unknown, $3 against CL-SDD $2.50 each run
    rows = _runs3(["3.00", "", "3.00"], "baseline") + \
        _runs3(["2.50", "2.50", "2.50"], "clsdd", role="builder")
    md = report.render(make_repo(tmp_path, **{"sessions.csv": rows, "verify.csv": [],
                                              "referee.csv": [], "adjudication.csv": [],
                                              "human-time.csv": []}))
    cost = _section(md, "What adopting costs")
    row = next(ln for ln in cost.splitlines() if ln.startswith("| SPEC-001 | Baseline"))
    assert "| 3 |" in row  # the denominator: all 3 runs
    # final review I1: the wholly unknown run counts 0 in the lower-bound mean, but is n/a in
    # the range, never an observed 0.00 minimum
    assert "2.00 [3.00–3.00] n/a×1 (lower bound)" in row and "0.00" not in row
    who = next(ln for ln in cost.splitlines() if ln.startswith("| known cost"))
    assert "undecided" in who
    assert "over all runs" in cost


def test_severity_counted_once_at_highest(tmp_path):
    adj = list(ADJ)
    adj[1] = adj[1].replace(",real,S1,", ",real,S3,")  # same defect id, lower severity
    md = report.render(make_repo(tmp_path, **{"adjudication.csv": adj}))
    esc = _section(md, "Results")
    assert re.search(r"\| SPEC-001 \| Baseline \| 2 \| 0\.5 \[0–1\] \| 0 \[0–0\] \| 0 \[0–0\] \| "
                     r"0\.5 \[0–1\] \|", esc)
    assert "baseline-1-SPEC-001-D1" in esc and "highest" in esc


TRACE_FAIL = "clsdd,{run},{spec},{cycle},,,,,,,,verify not run: trace exit 1,false"


def test_first_pass_yield_trace_failure_and_denominator(tmp_path):
    verify = [r for r in VERIFY if not r.startswith("clsdd,2,SPEC-001")]
    verify += [TRACE_FAIL.format(run=2, spec="SPEC-001", cycle=1),
               "clsdd,2,SPEC-001,2,black-box,Pass,Pass,,h9,0,,,false"]
    rows = _sessions() + [_s("clsdd", 3, "SPEC-001", "builder", 1, "1.00", 60)]  # no verify rows
    md = report.render(make_repo(tmp_path, **{"verify.csv": verify, "sessions.csv": rows}))
    res = _section(md, "Results")
    assert re.search(r"\| SPEC-001 \| 0 of 3 \|", res)


def test_caught_before_delivery_rules(tmp_path):
    verify = [
        # run 1: trace failure on cycle 1 (known 0), then a pass
        TRACE_FAIL.format(run=1, spec="SPEC-001", cycle=1),
        "clsdd,1,SPEC-001,2,black-box,Pass,Pass,,h2,0,,,false",
        # run 2: count blank but ACs listed -> 3
        "clsdd,2,SPEC-001,1,black-box,Fail,Fail,AC1;AC2;AC4,h3,,,,false",
        "clsdd,2,SPEC-001,2,black-box,Pass,Pass,,h4,0,,,false",
        # SPEC-002 run 1: app-start-failure cycle excluded, footnoted
        "clsdd,1,SPEC-002,1,,Fail,,all,,5,,app-start-failure: the delivered app did not start,"
        "false",
        "clsdd,1,SPEC-002,2,black-box,Pass,Pass,,h5,0,,,false",
        # SPEC-002 run 2: nothing knowable on its only non-final cycle
        "clsdd,2,SPEC-002,1,,,,,,,,no verdict recorded,false",
        "clsdd,2,SPEC-002,2,black-box,Pass,Pass,,h6,0,,,false",
    ]
    md = report.render(make_repo(tmp_path, **{"verify.csv": verify}))
    res = _section(md, "Results")
    assert re.search(r"\| SPEC-001 \| 2 \| 1\.5 \[0–3\] \(lower bound\) \|", res)  # fallback
    assert re.search(r"\| SPEC-002 \| 2 \| 0 \[0–0\] n/a×1 \(lower bound\) \|", res)
    assert re.search(r"1 app-start-failure cycle[^\n]*not counted", res)


@pytest.mark.parametrize("row, needle", [
    ("2026-12-07,gate 4 acceptance,SPEC-001,1,12", "task"),
    ("2026-12-07,gate4,,1,12", "spec"),
    ("2026-12-07,gate1,,,12", "spec"),
    ("2026-12-07,adjudication,,,about an hour", "minutes"),
    ("2026-12-07,other,,,", "minutes"),
])
def test_human_time_vocabulary_refuses(tmp_path, row, needle):
    with pytest.raises(SystemExit) as e:
        report.render(make_repo(tmp_path, **{"human-time.csv": HUMAN + [row]}))
    msg = str(e.value.code)
    assert "human-time.csv" in msg and needle in msg


def test_human_time_vocabulary_accepted(tmp_path):
    rows = HUMAN + ["2026-12-08,Referee Review,,,60", "2026-12-08,report-review,,,30",
                    "2026-12-08,OTHER,,,5"]
    md = report.render(make_repo(tmp_path, **{"human-time.csv": rows}))
    assert "60" in _section(md, "Methods")


def _ref_with(*extra):
    return _referee() + list(extra)


def test_adjudication_inconsistent_across_arms_refuses(tmp_path):
    ref = _ref_with("clsdd,2,SPEC-002,referee/test_b.py::test_z,SPEC-002,AC1,fail,spec,,false")
    adj = ADJ + ["clsdd,2,SPEC-002,referee/test_b.py::test_z,SPEC-002,AC1,fail,"
                 "clsdd-2-SPEC-002-D1,real,S2,wrong status"]
    with pytest.raises(SystemExit) as e:
        report.render(make_repo(tmp_path, **{"referee.csv": ref, "adjudication.csv": adj}))
    assert "test_z" in str(e.value.code) and "real" in str(e.value.code)


def test_superseded_needs_clause(tmp_path):
    ref = _ref_with("clsdd,2,SPEC-002,referee/test_b.py::test_w,SPEC-001,AC3,fail,spec,,false")
    bad = ADJ + ["clsdd,2,SPEC-002,referee/test_b.py::test_w,SPEC-001,AC3,fail,,superseded,,"
                 "later spec changed it"]
    with pytest.raises(SystemExit) as e:
        report.render(make_repo(tmp_path, **{"referee.csv": ref, "adjudication.csv": bad}))
    assert "superseded" in str(e.value.code)
    good = ADJ + ["clsdd,2,SPEC-002,referee/test_b.py::test_w,SPEC-001,AC3,fail,,superseded,,"
                  "SPEC-002 delta D6 widens readers"]
    tmp2 = tmp_path / "ok"
    tmp2.mkdir()
    report.render(make_repo(tmp2, **{"referee.csv": ref, "adjudication.csv": good}))


def test_adjudication_without_referee_failure_refuses(tmp_path):
    adj = ADJ + ["clsdd,1,SPEC-001,referee/test_a.py::test_ok,SPEC-001,AC1,fail,,referee-error,,"
                 "x"]  # that test passed
    with pytest.raises(SystemExit) as e:
        report.render(make_repo(tmp_path, **{"adjudication.csv": adj}))
    assert "test_ok" in str(e.value.code)


def test_duplicate_adjudication_rows_refuse(tmp_path):
    with pytest.raises(SystemExit) as e:
        report.render(make_repo(tmp_path, **{"adjudication.csv": ADJ + [ADJ[2]]}))
    assert "duplicate" in str(e.value.code)


TOKEN_HEAD = HEADERS["sessions.csv"] + ",input_tokens,cache_creation_input_tokens," \
                                       "cache_read_input_tokens,output_tokens"


def test_tokens_reported_with_unknowns(tmp_path):
    rows = [r + (",,,," if ",false,1800.4," in r or r.split(",")[7] == "" else ",10,20,30,40")
            for r in _sessions()]
    repo = make_repo(tmp_path, **{"sessions.csv": rows})
    p = repo / "data" / "sessions.csv"
    p.write_text(p.read_text(encoding="utf-8").replace(HEADERS["sessions.csv"], TOKEN_HEAD, 1),
                 encoding="utf-8")
    md = report.render(repo)
    cost = _section(md, "What adopting costs")
    row = next(ln for ln in cost.splitlines() if ln.startswith("| SPEC-002 | CL-SDD"))
    assert "200 [200–200] (lower bound)" in row  # 2 sessions x 100 tokens per run
    assert "800 known tokens, plus 1 session of unknown tokens" in cost


def test_tokens_absent_columns_are_na(tmp_path):
    md = report.render(make_repo(tmp_path))
    cost = _section(md, "What adopting costs")
    assert "token columns" in cost


# ------------------------------------------------------------------ fix round 2

def test_adjudication_real_vs_superseded_refuses(tmp_path):
    # reviewer's probe: baseline run 1 real, CL-SDD run 2 superseded, same test at SPEC-001
    ref = _ref_with("clsdd,2,SPEC-001,referee/test_a.py::test_x,SPEC-001,AC2,fail,spec,,false")
    adj = ADJ + ["clsdd,2,SPEC-001,referee/test_a.py::test_x,SPEC-001,AC2,fail,,superseded,,"
                 "SPEC-004 changes this"]
    with pytest.raises(SystemExit) as e:
        report.render(make_repo(tmp_path, **{"referee.csv": ref, "adjudication.csv": adj}))
    assert "test_x" in str(e.value.code) and "superseded" in str(e.value.code)


def _caught_row(md, spec):
    return next(ln for ln in _section(md, "Results").splitlines()
                if ln.startswith(f"| {spec} | ") and "of" not in ln.split("|")[2]
                and ln.count("|") == 4)


def test_caught_lower_bound_flag_is_per_spec(tmp_path):
    verify = [
        # SPEC-001: exact (a trace-failure zero and a counted cycle)
        TRACE_FAIL.format(run=1, spec="SPEC-001", cycle=1),
        "clsdd,1,SPEC-001,2,black-box,Pass,Pass,,h2,0,,,false",
        "clsdd,2,SPEC-001,1,black-box,Fail,Fail,AC1,h3,1,,,false",
        "clsdd,2,SPEC-001,2,black-box,Pass,Pass,,h4,0,,,false",
        # SPEC-002: the failed_acs fallback is used
        "clsdd,1,SPEC-002,1,black-box,Fail,Fail,AC1;AC2,h5,,,,false",
        "clsdd,1,SPEC-002,2,black-box,Pass,Pass,,h6,0,,,false",
        "clsdd,2,SPEC-002,1,black-box,Pass,Pass,,h7,0,,,false",
    ]
    md = report.render(make_repo(tmp_path, **{"verify.csv": verify}))
    assert "lower bound" not in _caught_row(md, "SPEC-001")
    assert "lower bound" in _caught_row(md, "SPEC-002")


def test_caught_unknown_run_marks_its_spec_only(tmp_path):
    verify = [
        "clsdd,1,SPEC-001,1,black-box,Fail,Fail,AC1,h1,1,,,false",
        "clsdd,1,SPEC-001,2,black-box,Pass,Pass,,h2,0,,,false",
        "clsdd,1,SPEC-002,1,,,,,,,,no verdict recorded,false",
        "clsdd,1,SPEC-002,2,black-box,Pass,Pass,,h3,0,,,false",
        "clsdd,2,SPEC-002,1,black-box,Fail,Fail,AC2,h4,1,,,false",
        "clsdd,2,SPEC-002,2,black-box,Pass,Pass,,h5,0,,,false",
    ]
    md = report.render(make_repo(tmp_path, **{"verify.csv": verify}))
    assert "lower bound" not in _caught_row(md, "SPEC-001")
    assert "lower bound" in _caught_row(md, "SPEC-002")


# ------------------------------------------------------------------ final review fixes

def test_qty_wholly_unknown_run_is_na_in_range_not_zero():
    # I1: three runs, the middle one with no known part
    q = report._qty([[{"cost_usd": "0.70"}], [{"cost_usd": ""}], [{"cost_usd": "0.33"},
                                                                  {"cost_usd": ""}]],
                    report._cost)
    assert q.run_known == [1, 0, 1] and q.unknown == 2 and q.known == 2
    assert q.cell(report._fixed(2)) == "0.34 [0.33–0.70] n/a×1 (lower bound)"
    # no wholly unknown run: unchanged form
    q2 = report._qty([[{"cost_usd": "1"}], [{"cost_usd": "3"}, {"cost_usd": ""}]], report._cost)
    assert q2.cell(report._fixed(2)) == "2.00 [1.00–3.00] (lower bound)"


def test_size_splits_verifier_adversarial_tests(tmp_path):
    res = _section(report.render(make_repo(tmp_path)), "Results")
    head = next(ln for ln in res.splitlines() if ln.startswith("| Spec | Arm | Runs | App LOC |"))
    assert "of which verifier adversarial" in head and "outside `adversarial/`" in head
    assert "verifier's adversarial tests" in res
    # baseline: no adversarial tests, so everything is outside adversarial/
    assert re.search(r"\| SPEC-001 \| Baseline \| 2 \| 110 \[100–120\] \| 55 \[50–60\] \| "
                     r"0 \[0–0\] \| 55 \[50–60\] \| 11 \[10–12\] \| 0 \[0–0\] \| 11 \[10–12\] \|", res)
    # the CL-SDD run without a count is n/a in every count column, never 0
    row = next(ln for ln in res.splitlines() if ln.startswith("| SPEC-001 | CL-SDD | 2 | 120 "))
    assert row.count("n/a×1") == 3


def test_size_without_adversarial_columns_says_so(tmp_path):
    repo = make_repo(tmp_path)
    p = repo / "data" / "size.csv"
    p.write_text("arm,run,spec,app_loc,test_loc,test_count,notes\n"
                 "baseline,1,SPEC-001,100,50,10,\nclsdd,1,SPEC-001,110,300,40,\n", encoding="utf-8")
    res = _section(report.render(repo), "Results")
    assert "cannot be split out" in res
    assert "of which verifier adversarial" not in res


def test_cli_report_stdout_is_utf8(tmp_path, capsysbinary):
    # 8c9ccf7: stdout gets UTF-8 bytes (a cp1252 console cannot encode the range dash)
    repo = make_repo(tmp_path)
    assert cli.main(["report", "--repo", str(repo)]) == 0
    out = capsysbinary.readouterr().out
    text = out.decode("utf-8")
    assert text.startswith("# ") and "–" in text and "×" in text
    assert "–".encode("utf-8") in out
