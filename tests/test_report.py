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
HUMAN = ["2026-12-07,Gate 4 acceptance,SPEC-001,1,12", "2026-12-07,Gate 4 acceptance,SPEC-001,2,15",
         "2026-12-06,Gate 1 spec approval,SPEC-001,,20",
         "2026-12-08,adjudication,,,45"]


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

def test_every_number_has_source(tmp_path):
    md = report.render(make_repo(tmp_path))
    tables = _tables(md)
    assert len(tables) >= 10
    for block, nxt in tables:
        if any(re.search(r"\d", ln) for ln in block):
            assert re.search(r"\]\(data/[\w.-]+\.csv\)", nxt), (block[0], nxt)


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
    assert "| 27 |" in row  # Gate 4 minutes for SPEC-001 (12 + 15)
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
                     r"40 \[40–40\] n/a×1 \|", res)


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
