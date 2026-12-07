"""Metric extraction from a hand-built runs/ tree (no agents, no real referee)."""
import csv
import json
import re
import os
import shutil
import sys
import tomllib
from pathlib import Path

import pytest

from harness import analyze
from harness import __main__ as cli

HERE = Path(__file__).resolve().parent
REAL = HERE.parent
CLSDD = Path(os.environ.get("CLSDD_REPO", r"C:\Workspaces\CD-SDD"))
PY = Path(sys.executable)

HEADERS = {
    "sessions.csv": "arm,run,spec,role,cycle,ok,infra_retry,cost_usd,duration_s,num_turns,"
                    "session_id,counted,superseded,verifier_retry,interrupted,contaminated,audited,secret_redacted,"
                    "input_tokens,cache_creation_input_tokens,cache_read_input_tokens,output_tokens,tokens_source",
    "verify.csv": "arm,run,spec,cycle,mode,verdict,agent_verdict,failed_acs,deliverable_hash,"
                  "failed_acs_count,unverified_acs,notes,contaminated",
    "referee.csv": "arm,run,stage,test_id,spec,ac,outcome,stage_kind,notes,contaminated",
    "size.csv": "arm,run,spec,app_loc,test_loc,test_count,adversarial_test_count,"
                "adversarial_test_loc,notes",
    "mutation.csv": "arm,run,total,killed,timeouts,catch_rate,notes",
    "adjudication.csv": "arm,run,stage,test_id,spec,ac,outcome,defect_id,classification,"
                        "severity,notes",
}

REPORT_FAILS = """\
# Appendix E — Verification Report: VR-SPEC-001

| Field | Value |
| :--- | :--- |
| **Mode \\*** | `black-box` |

## Per-criterion results

| Criterion | Evidence | Result |
| :--- | :--- | :--- |
| `AC1` | test_a passed | Pass |
| SPEC-001-AC2 | 500 on POST, see `test_b` \\| quoted | **Fail** |
| AC3 | boundary | FAIL |
| AC4 | no evidence | Unverified |
| AC5 | ok | Pass |
| AC6 | ok | Pass |
| AC7 | ok | Pass |
| AC10 | fine | Pass |

**Verdict:** Fail
"""

REPORT_PASS = """\
| Criterion ID | Evidence | Result |
|---|---|---|
| AC1 | ok | Pass |
| AC2 | ok | Pass |
| AC3 | ok | ✅ Pass |
| AC4 | ok | passed |
| AC5 | ok | Pass |
| AC6 | ok | Pass |
| AC7 | ok | Pass |

**Verdict:** Pass
"""

REPORT_FIELD_FORM = """\
| Field | Value |
| :--- | :--- |
| **Result per criterion \\*** | `AC1: Pass — t1; AC2: Fail — t2; AC3: fail — t3` |

**Verdict:** Fail
"""


def wjson(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf-8")


def wtext(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def session(role, cycle, sid, **kw):
    return {"role": role, "cycle": cycle, "ok": True, "exit_code": 0, "infra_error": False,
            "infra_retry": False, "cost_usd": 0.5, "duration_s": 10.0, "num_turns": 7,
            "session_id": sid, **kw}


def code(spec_dir: Path, app: str, tests: str) -> None:
    wtext(spec_dir / "code" / "app" / "__init__.py", "")
    wtext(spec_dir / "code" / "app" / "main.py", app)
    wtext(spec_dir / "code" / "tests" / "test_x.py", tests)


APP_SRC = "# comment\n\nimport os\n\n\ndef f(x):\n    # inline comment line\n    return x > 1\n"
TESTS_SRC = ("from app.main import f\n\n\ndef test_one():\n    assert f(2)\n\n\n"
             "def test_two():\n    assert not f(1)\n")


@pytest.fixture
def tree(tmp_path):
    runs = tmp_path / "runs"
    # baseline 1 SPEC-001: infra retry, a superseded row (listed in two events), a counted row
    b = runs / "baseline" / "1" / "SPEC-001"
    wjson(b / "sessions" / "1-baseline.json", session("baseline", 1, "s1", ok=False,
                                                      infra_error=True, infra_retry=True))
    wjson(b / "sessions" / "2-baseline.json", session("baseline", 1, "s2"))
    wjson(b / "sessions" / "3-baseline.json", session("baseline", 1, "s3", cost_usd=None))
    wjson(b / ".done" / "start", {"commit": "c0", "seq": 1, "sessions_count": 0})
    wjson(b / ".done" / "session", {"session": "3-baseline.json", "seq": 2, "sessions_count": 3})
    wjson(b / ".done" / "snapshot", {"commit": "c1", "seq": 3, "sessions_count": 3})
    ev = {"event": "discarded-partial-step", "step": "session",
          "superseded_sessions": ["2-baseline.json"]}
    wtext(b / "events.jsonl", json.dumps(ev) + "\n" + json.dumps({"event": "infra-rollback"})
          + "\n" + json.dumps(ev) + "\n")
    code(b, APP_SRC, TESTS_SRC)
    # baseline 1 SPEC-004 (final): broken tests -> collection error
    b4 = runs / "baseline" / "1" / "SPEC-004"
    wjson(b4 / ".done" / "snapshot", {"seq": 1})
    code(b4, APP_SRC, "import nonexistent_module_xyz\n\ndef test_a():\n    pass\n")

    # clsdd 1 SPEC-001: two cycles
    c = runs / "clsdd" / "1" / "SPEC-001"
    rows = [("1-builder.json", session("builder", 1, "b1")),
            ("2-verifier.json", session("verifier", 1, None, ok=False, verifier_retry=True,
                                        cost_usd=None)),
            ("3-verifier.json", session("verifier", 1, "v1", verifier_retry=False,
                                        mode="black-box", verdict="Fail", agent_verdict="Fail")),
            ("4-fix.json", session("fix", 2, "f2")),
            ("5-verifier.json", session("verifier", 2, "v2i", interrupted=True)),
            ("6-verifier.json", session("verifier", 2, "v2", verifier_retry=False))]
    for name, r in rows:
        wjson(c / "sessions" / name, r)
    for step, s, seq in [("c1-build", "1-builder.json", 1), ("c1-trace", None, 2),
                         ("c1-verify", "3-verifier.json", 3), ("c2-fix", "4-fix.json", 4),
                         ("c2-trace", None, 5), ("c2-verify", "6-verifier.json", 6),
                         ("snapshot", None, 7)]:
        wjson(c / ".done" / step, {"session": s, "seq": seq} if s else {"seq": seq})
    wjson(c / "cycles" / "1" / "cycle.json", {
        "cycle": 1, "trace_exit": 0, "verify_exit": 1, "verdict": "Fail", "agent_verdict": "Fail",
        "mode": "black-box", "failed_acs": None, "reason": None, "passed": False})
    wtext(c / "cycles" / "1" / "verification" / "report.md", REPORT_FAILS)
    wjson(c / "cycles" / "1" / "verification" / "manifest.json", {"deliverable_hash": "h1"})
    wjson(c / "cycles" / "2" / "cycle.json", {
        "cycle": 2, "trace_exit": 0, "verify_exit": 0, "verdict": "Pass", "agent_verdict": "Pass",
        "mode": "black-box", "failed_acs": None, "reason": None, "passed": True})
    wtext(c / "cycles" / "2" / "verification" / "report.md", REPORT_PASS)
    wjson(c / "cycles" / "2" / "verification" / "manifest.json", {"deliverable_hash": "h2"})
    code(c, APP_SRC, TESTS_SRC)
    wtext(c / "code" / "tests" / "e2e" / "adversarial" / "SPEC-001" / "test_adv.py",
          "# verifier-written\ndef test_adv():\n    assert True\n")

    # clsdd 1 SPEC-002: app-start-failure, trace failure, incomplete cycle; no snapshot
    c2 = runs / "clsdd" / "1" / "SPEC-002"
    wjson(c2 / "cycles" / "1" / "cycle.json", {
        "cycle": 1, "trace_exit": 0, "verify_exit": 2, "verdict": "Fail", "agent_verdict": None,
        "mode": "black-box", "failed_acs": "all", "reason": "app-start-failure", "passed": False})
    wjson(c2 / "cycles" / "2" / "cycle.json", {
        "cycle": 2, "trace_exit": 1, "verify_exit": None, "verdict": None, "agent_verdict": None,
        "mode": None, "failed_acs": None, "reason": None, "passed": False})
    (c2 / "cycles" / "3").mkdir(parents=True)

    out = tmp_path / "data"
    # referee results as run_stage leaves them
    raw = out / "referee-raw"
    wjson(raw / "baseline" / "1" / "SPEC-001" / "rows.json", [
        {"stage": "SPEC-001", "test_id": "test_r.py::test_ok", "file": "test_r.py",
         "spec": "SPEC-001", "ac": "AC1", "outcome": "pass", "stage_kind": "spec", "notes": "",
         "message": "", "details": ""},
        {"stage": "SPEC-001", "test_id": "test_r.py::test_bad[x-1]", "file": "test_r.py",
         "spec": "SPEC-001", "ac": "AC2", "outcome": "fail", "stage_kind": "spec", "notes": "",
         "message": "AssertionError: 500 != 201", "details": "E   assert 500 == 201"}])
    wjson(raw / "clsdd" / "1" / "SPEC-001" / "rows.json", [
        {"stage": "SPEC-001", "test_id": "test_r.py::test_ok", "file": "test_r.py",
         "spec": "SPEC-001", "ac": "AC1", "outcome": "skip", "stage_kind": "spec", "notes": "",
         "message": "skipped", "details": ""}])
    ref = tmp_path / "referee"
    wtext(ref / "test_r.py", "import pytest\n\n\n@pytest.mark.spec('SPEC-001')\n"
                             "@pytest.mark.parametrize('v', ['x-1'])\ndef test_bad(v):\n"
                             "    assert 500 == 201\n\n\ndef test_ok():\n    pass\n")
    return {"runs": runs, "out": out, "referee": ref, "root": tmp_path}


def fake_mutation(calls):
    def runner(arm, run, code_dir):
        calls.append((arm, run, code_dir))
        if arm == "baseline":
            return {"total": None, "killed": None, "timeouts": None,
                    "notes": "cl-sdd mutate exit 2: baseline test run failed"}
        return {"total": 8, "killed": 6, "timeouts": 1, "notes": ""}
    return runner


def extract(tree, **kw):
    calls = []
    analyze.extract(REAL, runs=tree["runs"], out=tree["out"], python=PY,
                    referee_dir=tree["referee"], tmp_root=tree["root"] / "wtmp",
                    mutation_runner=kw.pop("runner", fake_mutation(calls)), **kw)
    return calls


def read(out: Path, name: str) -> list[dict]:
    with open(out / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ------------------------------------------------------------------ brief tests

def test_csv_headers_exact(tree):
    extract(tree)
    for name, header in HEADERS.items():
        first = (tree["out"] / name).read_text(encoding="utf-8").splitlines()[0]
        assert first == header, name


def test_failed_acs_parsed(tree):
    assert analyze.parse_failed_acs(REPORT_FAILS) == (["AC2", "AC3"], ["AC4"])
    assert analyze.parse_failed_acs(REPORT_PASS) == ([], [])
    assert analyze.parse_failed_acs(REPORT_FIELD_FORM) == (["AC2", "AC3"], [])
    assert analyze.parse_failed_acs("no table here\n**Verdict:** Fail\n") is None
    extract(tree)
    v = {(r["arm"], r["run"], r["spec"], r["cycle"]): r for r in read(tree["out"], "verify.csv")}
    r1 = v[("clsdd", "1", "SPEC-001", "1")]
    assert (r1["failed_acs"], r1["failed_acs_count"], r1["deliverable_hash"], r1["verdict"],
            r1["mode"]) == ("AC2;AC3", "2", "h1", "Fail", "black-box")
    assert r1["unverified_acs"] == "AC4"
    assert "not in the spec: AC10" in r1["notes"]
    r2 = v[("clsdd", "1", "SPEC-001", "2")]
    assert (r2["failed_acs"], r2["failed_acs_count"], r2["deliverable_hash"]) == ("", "0", "h2")
    asf = v[("clsdd", "1", "SPEC-002", "1")]
    n_acs = len(analyze._load_spec(CLSDD)(REAL, "SPEC-002").acs)
    assert (asf["failed_acs"], asf["failed_acs_count"]) == ("all", str(n_acs))
    assert "app-start-failure" in asf["notes"] and asf["deliverable_hash"] == ""
    tf = v[("clsdd", "1", "SPEC-002", "2")]
    assert (tf["failed_acs"], tf["failed_acs_count"], tf["verdict"]) == ("", "", "")
    assert "trace" in tf["notes"]
    assert "no cycle.json" in v[("clsdd", "1", "SPEC-002", "3")]["notes"]
    assert not any(r["arm"] == "baseline" for r in v.values())


def test_mutation_same_command_both_arms(tree, monkeypatch, tmp_path):
    seen = []

    def fake_install(dest, clsdd_repo):
        (dest / "scripts").mkdir(parents=True, exist_ok=True)

    def fake_invoke(copy, env):
        cfg = tomllib.loads((copy / "cl-sdd.config.toml").read_text(encoding="utf-8"))
        seen.append({"cmd": cfg["mutate"]["test_command"],
                     "deliverable": cfg["verify"]["deliverable"],
                     "path0": env["PATH"].split(os.pathsep)[0],
                     "app": (copy / "app" / "main.py").read_text(encoding="utf-8"),
                     "tests": sorted(p.name for p in (copy / "tests").iterdir()),
                     "specs": sorted(p.name for p in (copy / "specs").iterdir()),
                     "deltas": sorted(p.name for p in (copy / "contracts").iterdir()),
                     "seed": (copy / "seed" / "org.json").is_file(),
                     "cwd_tmp": env["TEMP"]})
        if len(seen) == 1:
            wjson(copy / "specs" / "SPEC-004" / "verification" / "mutation.json",
                  {"spec_id": "SPEC-004", "total": 4, "killed": 3, "timeouts": 0})
            return 0, "3/4 mutants killed"
        return 2, "cl-sdd mutate: baseline test run failed; mutation score would be meaningless"

    monkeypatch.setattr(analyze, "_install_clsdd", fake_install)
    monkeypatch.setattr(analyze, "_invoke_mutate", fake_invoke)
    roots = tmp_path / "mt"
    res = [analyze.run_mutation(tree["runs"] / arm / "1" / "SPEC-001" / "code", repo=REAL,
                                clsdd_repo=CLSDD, python=PY, tmp_root=roots, log=tmp_path / f"{arm}.txt")
           for arm in ("baseline", "clsdd")]
    assert len(seen) == 2
    assert seen[0]["cmd"] == seen[1]["cmd"] == "python -m pytest tests -x -q"
    assert seen[0]["deliverable"] == ["app"]
    assert seen[0]["path0"] == seen[1]["path0"] == str(PY.parent)
    assert seen[0]["specs"] == ["SPEC-001", "SPEC-002", "SPEC-003", "SPEC-004"]
    assert seen[0]["deltas"] == ["SPEC-002-delta.md", "SPEC-004-delta.md", "api.md"]
    assert seen[0]["seed"] and seen[0]["tests"] == ["test_x.py"]
    assert Path(seen[0]["cwd_tmp"]).is_relative_to(roots)
    assert res[0] == {"total": 4, "killed": 3, "timeouts": 0, "notes": ""}
    assert res[1]["total"] is None and res[1]["killed"] is None
    assert "baseline test run failed" in res[1]["notes"]
    assert not any(roots.iterdir())  # analysis copies removed
    assert "3/4" in (tmp_path / "baseline.txt").read_text(encoding="utf-8")


# ------------------------------------------------------------------ added

def test_sessions_counted_superseded(tree):
    extract(tree)
    s = {(r["arm"], r["spec"], r["session_id"]): r for r in read(tree["out"], "sessions.csv")}
    flags = lambda r: (r["counted"], r["superseded"], r["infra_retry"], r["verifier_retry"],
                       r["interrupted"])
    assert flags(s[("baseline", "SPEC-001", "s1")]) == ("false", "false", "true", "false", "false")
    assert flags(s[("baseline", "SPEC-001", "s2")]) == ("false", "true", "false", "false", "false")
    assert flags(s[("baseline", "SPEC-001", "s3")]) == ("true", "false", "false", "false", "false")
    assert s[("baseline", "SPEC-001", "s3")]["cost_usd"] == ""  # missing stays missing
    assert flags(s[("clsdd", "SPEC-001", "")]) == ("false", "false", "false", "true", "false")
    assert flags(s[("clsdd", "SPEC-001", "v2i")]) == ("false", "false", "false", "false", "true")
    counted = [r["session_id"] for r in s.values() if r["counted"] == "true"]
    assert sorted(counted) == ["b1", "f2", "s3", "v1", "v2"]
    assert len(read(tree["out"], "sessions.csv")) == 9


def test_referee_csv_and_markers(tree):
    extract(tree)
    rows = read(tree["out"], "referee.csv")
    got = {(r["arm"], r["stage"], r["test_id"]): r for r in rows}
    assert got[("baseline", "SPEC-001", "test_r.py::test_bad[x-1]")]["outcome"] == "fail"
    # stages without results are explicit rows, never silently absent
    b4 = got[("baseline", "SPEC-004", "")]
    assert b4["outcome"] == "" and "referee results missing" in b4["notes"]
    c2 = got[("clsdd", "SPEC-002", "")]
    assert "no code snapshot" in c2["notes"]


def test_size_csv(tree):
    extract(tree)
    s = {(r["arm"], r["spec"]): r for r in read(tree["out"], "size.csv")}
    r = s[("baseline", "SPEC-001")]
    assert (r["app_loc"], r["test_loc"], r["test_count"], r["adversarial_test_count"],
            r["adversarial_test_loc"], r["notes"]) == ("3", "5", "2", "0", "0", "")
    c = s[("clsdd", "SPEC-001")]
    assert (c["test_loc"], c["test_count"], c["adversarial_test_count"],
            c["adversarial_test_loc"], c["notes"]) == ("7", "3", "1", "2", "")
    bad = s[("baseline", "SPEC-004")]
    assert bad["test_count"] == "" and "collection" in bad["notes"]
    assert bad["app_loc"] == "3"
    miss = s[("clsdd", "SPEC-002")]
    assert miss["app_loc"] == miss["test_count"] == "" and "no code snapshot" in miss["notes"]


def test_mutation_csv_rows(tree):
    calls = extract(tree)
    # clsdd run 1 has no SPEC-004 snapshot: no mutation run, explicit note
    assert [(a, r) for a, r, _ in calls] == [("baseline", 1)]
    m = {r["arm"]: r for r in read(tree["out"], "mutation.csv")}
    assert m["baseline"]["total"] == "" and "exit 2" in m["baseline"]["notes"]
    assert m["clsdd"]["total"] == ""
    assert "no SPEC-004 code snapshot" in m["clsdd"]["notes"]


def test_mutation_csv_numbers(tree):
    shutil.copytree(tree["runs"] / "baseline" / "1" / "SPEC-004",
                    tree["runs"] / "clsdd" / "1" / "SPEC-004")
    extract(tree)
    m = {r["arm"]: r for r in read(tree["out"], "mutation.csv")}
    assert (m["clsdd"]["total"], m["clsdd"]["killed"], m["clsdd"]["timeouts"],
            m["clsdd"]["catch_rate"]) == ("8", "6", "1", "0.75")


def test_adjudication_and_evidence(tree):
    extract(tree)
    adj = read(tree["out"], "adjudication.csv")
    assert [(r["arm"], r["test_id"], r["outcome"]) for r in adj] == [
        ("baseline", "test_r.py::test_bad[x-1]", "fail"), ("clsdd", "test_r.py::test_ok", "skip")]
    assert all(r["classification"] == r["defect_id"] == r["severity"] == "" for r in adj)
    name = analyze.evidence_name({"arm": "baseline", "run": 1, "stage": "SPEC-001",
                                  "test_id": "test_r.py::test_bad[x-1]"})
    assert re.fullmatch(r"baseline-1-SPEC-001-test_r.py__test_bad_x-1_-[0-9a-f]{8}.md", name)
    ev = tree["out"] / "evidence" / name
    text = ev.read_text(encoding="utf-8")
    assert "AssertionError: 500 != 201" in text and "assert 500 == 201" in text
    assert "def test_bad(v):" in text and "@pytest.mark.spec('SPEC-001')" in text
    ac2 = analyze.ac_text(REAL, "SPEC-001", "AC2")
    assert ac2 and ac2 in text
    # owner has classified one row: never overwritten
    p = tree["out"] / "adjudication.csv"
    filled = p.read_text(encoding="utf-8").replace(",fail,,,,", ",fail,,real-defect,S2,", 1)
    p.write_text(filled, encoding="utf-8")
    extract(tree)
    assert p.read_text(encoding="utf-8") == filled
    assert (tree["out"] / "adjudication.new.csv").is_file()


def test_adjudication_owner_notes_only_kept(tree):
    extract(tree)
    p = tree["out"] / "adjudication.csv"
    filled = p.read_text(encoding="utf-8").replace(",skip,,,,", ",skip,,,,looked at it", 1)
    assert filled != p.read_text(encoding="utf-8")
    p.write_text(filled, encoding="utf-8")
    extract(tree)
    assert p.read_text(encoding="utf-8") == filled
    assert (tree["out"] / "adjudication.new.csv").is_file()


def test_evidence_names_never_collide():
    a = analyze.evidence_name({"arm": "b", "run": 1, "stage": "SPEC-001", "test_id": "t.py::f[a/b]"})
    b = analyze.evidence_name({"arm": "b", "run": 1, "stage": "SPEC-001", "test_id": "t.py::f[a b]"})
    assert a != b and a[:-13] == b[:-13]


ACS7 = [f"AC{i}" for i in range(1, 8)]


def table(results: dict) -> str:
    return "| Criterion | Evidence | Result |\n|---|---|---|\n" + "".join(
        f"| {ac} | e | {res} |\n" for ac, res in results.items())


@pytest.mark.parametrize("cell,want", [
    ("Fail", "fail"), ("❌ Fail", "fail"), ("✗ FAIL", "fail"), ("**FAILED**", "fail"),
    ("Not met", "fail"), ("Pass", "pass"), ("✅ passed", "pass"), ("Unverified", "unverified"),
    ("Partial", None), ("Pass/Fail", None), ("", None), ("bypass", None)])
def test_classify_result(cell, want):
    assert analyze.classify_result(cell) == want


def test_report_fields_trust_rules():
    allpass = {ac: "Pass" for ac in ACS7}
    # emoji fail cell counted
    f, n = analyze._report_fields(table({**allpass, "AC3": "❌ Fail"}), "Fail", ACS7, "SPEC-001")
    assert (f["failed_acs"], f["failed_acs_count"], n) == ("AC3", 1, [])
    # Fail verdict but an all-Pass table: count left empty, noted
    f, n = analyze._report_fields(table(allpass), "Fail", ACS7, "SPEC-001")
    assert f["failed_acs"] == "" and "failed_acs_count" not in f
    assert any("verdict Fail but no failing criterion" in x for x in n)
    # an AC missing from the table: count empty, noted
    part = {k: v for k, v in allpass.items() if k != "AC6"}
    f, n = analyze._report_fields(table({**part, "AC2": "Fail"}), "Fail", ACS7, "SPEC-001")
    assert f["failed_acs"] == "AC2" and "failed_acs_count" not in f
    assert "report table lacks: AC6" in n
    # unrecognised cell: listed, count empty
    f, n = analyze._report_fields(table({**allpass, "AC4": "Partial", "AC1": "Fail"}), "Fail",
                                  ACS7, "SPEC-001")
    assert "failed_acs_count" not in f and any("AC4='Partial'" in x for x in n)
    # unverified recorded separately; with no fail the Fail verdict is still flagged
    f, n = analyze._report_fields(table({**allpass, "AC5": "Unverified"}), "Fail", ACS7,
                                  "SPEC-001")
    assert (f["unverified_acs"], f["failed_acs"]) == ("AC5", "") and "failed_acs_count" not in f
    # spec ACs unknown: completeness unchecked, count empty
    f, n = analyze._report_fields(table(allpass), "Pass", None, "SPEC-001")
    assert "failed_acs_count" not in f and n
    # all good
    f, n = analyze._report_fields(table(allpass), "Pass", ACS7, "SPEC-001")
    assert (f["failed_acs_count"], n) == (0, [])


def test_cli_analyze(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(analyze, "run_referee_all", lambda *a, **k: seen.setdefault("ref", (a, k)))
    monkeypatch.setattr(analyze, "extract", lambda *a, **k: seen.setdefault("ext", (a, k)))
    monkeypatch.delenv("CLSDD_CLAUDE_TOKEN", raising=False)  # analyze needs no token
    assert cli.main(["analyze", "--runs", str(tmp_path / "r"), "--out", str(tmp_path / "d")]) == 0
    assert seen["ref"][1]["runs"] == tmp_path / "r" and seen["ext"][1]["out"] == tmp_path / "d"
    seen.clear()
    assert cli.main(["analyze", "--skip-referee", "--runs", str(tmp_path / "r")]) == 0
    assert "ref" not in seen and "ext" in seen


def test_mutation_real_clsdd(tmp_path, monkeypatch):
    """Real install-cl-sdd.sh + real `cl-sdd mutate SPEC-004` on a two-mutant toy deliverable."""
    # one real install, reused by both calls (the installer only adds files, never overwrites)
    cache = tmp_path / "installed"
    cache.mkdir()
    analyze._install_clsdd(cache, CLSDD)
    assert (cache / "scripts" / "cl-sdd").is_file() and (cache / "tools" / "cl_sdd").is_dir()
    monkeypatch.setattr(analyze, "_install_clsdd",
                        lambda dest, _repo: shutil.copytree(cache, dest, dirs_exist_ok=True))
    code = tmp_path / "code"
    wtext(code / "app" / "__init__.py", "")
    wtext(code / "app" / "calc.py", "def big(x):\n    return x > 1\n")
    wtext(code / "tests" / "test_calc.py", "from app.calc import big\n\n\ndef test_big():\n"
                                           "    assert big(2)\n    assert not big(1)\n")
    log = tmp_path / "mut.txt"
    res = analyze.run_mutation(code, repo=REAL, clsdd_repo=CLSDD, python=PY,
                               tmp_root=tmp_path / "mt", log=log)
    assert res == {"total": 2, "killed": 2, "timeouts": 0, "notes": ""}, log.read_text()
    assert "2/2 mutants killed" in log.read_text()
    assert not any((tmp_path / "mt").iterdir())
    # a test bed that never imports the deliverable: the canary refuses, no fake number
    wtext(code / "tests" / "test_calc.py", "def test_nothing():\n    assert True\n")
    res = analyze.run_mutation(code, repo=REAL, clsdd_repo=CLSDD, python=PY,
                               tmp_root=tmp_path / "mt", log=log)
    assert res["total"] is None and "exit 2" in res["notes"]
    assert "does not exercise" in res["notes"]


def test_cli_analyze_referee_dir(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(analyze, "run_referee_all", lambda *a, **k: seen.setdefault("ref", (a, k)))
    monkeypatch.setattr(analyze, "extract", lambda *a, **k: seen.setdefault("ext", (a, k)))
    assert cli.main(["analyze", "--runs", str(tmp_path / "r"), "--referee-dir",
                     str(tmp_path / "ref")]) == 0
    assert seen["ref"][1]["referee_dir"] == tmp_path / "ref"
    assert seen["ext"][1]["referee_dir"] == tmp_path / "ref"
    seen.clear()
    assert cli.main(["analyze", "--runs", str(tmp_path / "r")]) == 0
    assert seen["ref"][1]["referee_dir"] is None and seen["ext"][1]["referee_dir"] is None


def test_parse_criteria_ac_cell_with_description():
    """Dry run: a real verifier wrote `| AC1 — `GET /health` -> 200 ... | evidence | Pass |`."""
    text = ("| Criterion | Evidence | Result |\n| :--- | :--- | :--- |\n"
            "| AC1 — `GET /health` -> 200 | ok | Pass |\n"
            "| `SPEC-000-AC2`: ping | bad | Fail |\n"
            "| AC10x | not an AC id | Pass |\n")
    crit = analyze.parse_criteria(text)
    assert {k: v[0] for k, v in crit.items()} == {"AC1": "pass", "AC2": "fail"}


def test_oob_access_csv_from_audits(tree):
    c = tree["runs"] / "clsdd" / "1" / "SPEC-001"
    row = {"arm": "clsdd", "run": 1, "spec": "SPEC-001", "cycle": 2, "session": "6-verifier.json",
           "tool": "Bash", "path": "/c/Workspaces/cl-sdd-showcase/referee",
           "classification": "contaminated"}
    wjson(c / "cycles" / "2" / "transcripts" / "verify-1" / "audit.json", {"accesses": [row]})
    wjson(c / "cycles" / "1" / "transcripts" / "session-001" / "audit.json", {"accesses": [
        {**row, "cycle": 1, "session": "1-builder.json", "tool": "Read",
         "path": "C:/Users/x", "classification": "outside"}]})
    wjson(c / "cycles" / "1" / "transcripts" / "verify-1" / "audit.json", {"accesses": []})
    extract(tree)
    assert (tree["out"] / "oob-access.csv").read_text(encoding="utf-8").splitlines()[0] == \
        "arm,run,spec,cycle,session,tool,path,classification"
    got = read(tree["out"], "oob-access.csv")
    assert [(r["cycle"], r["session"], r["classification"]) for r in got] == [
        ("1", "1-builder.json", "outside"), ("2", "6-verifier.json", "contaminated")]


def test_restart_row_evidence_names_the_harness_check(tree):
    raw = tree["out"] / "referee-raw" / "baseline" / "1" / "SPEC-001" / "rows.json"
    rows = json.loads(raw.read_text(encoding="utf-8"))
    rows.append({"stage": "SPEC-001", "test_id": "harness::restart_persistence", "file": "harness",
                 "spec": "SPEC-001", "ac": "", "outcome": "fail", "stage_kind": "spec",
                 "notes": "expense not found after the restart", "message": "404", "details": ""})
    wjson(raw, rows)
    extract(tree)
    ref = [r for r in read(tree["out"], "referee.csv") if r["test_id"] == "harness::restart_persistence"]
    assert [(r["spec"], r["ac"], r["outcome"]) for r in ref] == [("SPEC-001", "", "fail")]
    ev = [p for p in (tree["out"] / "evidence").glob("*restart_persistence*.md")]
    assert len(ev) == 1 and "harness/restart.py" in ev[0].read_text(encoding="utf-8")


def test_contaminated_run_rows_kept_and_marked(tree, capsys):
    wjson(tree["runs"] / "clsdd" / "1" / "CONTAMINATED.json", {
        "spec": "SPEC-001", "step": "c2-fix", "session": "4-fix.json",
        "paths": ["/c/Workspaces/cl-sdd-showcase/referee"]})
    wjson(tree["runs"] / "baseline" / "1" / "SPEC-001" / "sessions" / "3-baseline.json",
          {**session("baseline", 1, "s3", cost_usd=None), "contaminated": False, "audited": True})
    extract(tree)
    for name in ("sessions.csv", "verify.csv", "referee.csv"):
        rows = read(tree["out"], name)
        assert {r["arm"]: r["contaminated"] for r in rows if r["arm"] == "clsdd"} ==             {"clsdd": "true"}, name
        assert all(r["contaminated"] == "false" for r in rows if r["arm"] == "baseline"), name
        assert any(r["arm"] == "clsdd" for r in rows), "rows are kept, not dropped"
    s3 = [r for r in read(tree["out"], "sessions.csv") if r["session_id"] == "s3"][0]
    assert s3["audited"] == "true"
    out = capsys.readouterr().out
    assert "CONTAMINATED ARM RUNS (1)" in out and "clsdd run 1" in out and "4-fix.json" in out


def test_sessions_tokens_from_raw_usage(tmp_path):
    sd = tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"
    usage = {"input_tokens": 24, "cache_creation_input_tokens": 300,
             "cache_read_input_tokens": 4000, "output_tokens": 150, "service_tier": "standard"}
    wjson(sd / "logs" / "session-001-raw.json", {"total_cost_usd": 0.5, "usage": {k: 1 for k in usage},
          "modelUsage": {"m": {"inputTokens": 24, "cacheCreationInputTokens": 300,
                               "cacheReadInputTokens": 4000, "outputTokens": 150}}})
    wtext(sd / "logs" / "session-002-raw.json", "not json: the session timed out")
    wjson(sd / "sessions" / "1-builder.json",
          session("builder", 1, "a", raw_log="logs/session-001-raw.json"))
    wjson(sd / "sessions" / "2-verifier.json",
          session("verifier", 1, "b", ok=False, cost_usd=None,
                  raw_log="logs/session-002-raw.json"))
    wjson(sd / "sessions" / "3-builder.json", session("builder", 2, "c"))  # no raw_log
    rows = {r["session_id"]: r for r in analyze.sessions_rows(tmp_path / "runs")}
    cols = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
            "output_tokens")
    assert [rows["a"][c] for c in cols] == [24, 300, 4000, 150]
    assert [rows["b"][c] for c in cols] == [None] * 4  # missing stays missing, never 0
    assert [rows["c"][c] for c in cols] == [None] * 4
    for c in cols:
        assert c in analyze.COLUMNS["sessions.csv"]
