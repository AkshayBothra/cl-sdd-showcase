"""Referee runner: hash check, applicability, app lifecycle, junit -> rows (stdlib toy app)."""
import hashlib
import json
import os
import socket
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from harness import referee
from harness.referee import RefereeError

PY = Path(sys.executable)

TOY_APP = '''\
"""Toy app for the referee tests: stdlib only."""
import argparse, http.server, json, os, subprocess, sys

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, required=True)
p.add_argument("--db", required=True)
p.add_argument("--seed", required=True)
a = p.parse_args()
MODE = {mode!r}
if MODE == "exit":
    print("toy: refusing to start", file=sys.stderr)
    sys.exit(3)
assert os.path.isfile(a.seed), a.seed
assert not os.path.exists(a.db), "db must be fresh"
open(a.db, "w").close()
pids = os.environ.get("TOY_PIDS")
if pids:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    with open(pids, "a") as f:
        f.write(json.dumps({{"app": os.getpid(), "child": child.pid, "port": a.port}}) + "\\n")


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            code = 500 if MODE == "unhealthy" else 200
        elif self.path == "/die":
            os._exit(5)
        elif self.path == "/ok":
            code = 200
        else:
            code = 404
        body = b"{{}}"
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *x):
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
'''

REF_HEAD = '''\
import os
import urllib.error
import urllib.request

import pytest

BASE = os.environ["REFEREE_BASE_URL"]


def get(path):
    try:
        return urllib.request.urlopen(BASE + path, timeout=5).status
    except urllib.error.HTTPError as e:
        return e.code
'''

REF_BASIC = REF_HEAD + '''

@pytest.mark.spec("SPEC-001")
@pytest.mark.ac("AC1")
def test_health():
    assert get("/health") == 200


@pytest.mark.spec("SPEC-001")
@pytest.mark.ac("AC2")
def test_missing_is_200():
    assert get("/missing") == 200, "expected 200 for /missing"


@pytest.fixture
def broken():
    raise RuntimeError("fixture exploded")


@pytest.mark.spec("SPEC-001")
@pytest.mark.ac("AC3")
def test_errors(broken):
    pass


@pytest.mark.spec("SPEC-001")
@pytest.mark.ac("AC4")
def test_skipped():
    pytest.skip("not today")


@pytest.mark.spec("SPEC-002")
@pytest.mark.ac("AC1")
@pytest.mark.parametrize("path,code", [("/ok", 200), ("/nope", 404)])
def test_param(path, code):
    assert get(path) == code


@pytest.mark.spec("SPEC-002")
@pytest.mark.ac("AC2")
class TestGroup:
    def test_in_class(self):
        assert get("/ok") == 200
'''

REF_SUPERSEDE = REF_HEAD + '''

@pytest.mark.spec("SPEC-001")
@pytest.mark.ac("AC5")
@pytest.mark.superseded_by("SPEC-004")
def test_old_rule():
    assert get("/ok") == 200


@pytest.mark.spec("SPEC-001")
@pytest.mark.ac("AC6")
def test_plain_001():
    assert get("/ok") == 200


@pytest.mark.spec("SPEC-002")
@pytest.mark.ac("AC3")
@pytest.mark.superseded_by("SPEC-003")
def test_changed_by_003():
    assert get("/ok") == 200


@pytest.mark.spec("SPEC-004")
@pytest.mark.ac("AC1")
def test_new_004():
    assert get("/ok") == 200
'''


def _sha(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def make_referee(root: Path, files: dict[str, str], sums: bool = True) -> Path:
    d = root / "referee"
    d.mkdir(parents=True)
    for name, text in files.items():
        (d / name).write_text(text, encoding="utf-8")
    if sums:
        (d / "SHA256SUMS").write_text(
            "".join(f"{_sha((d / n).read_bytes())}  referee/{n}\n" for n in sorted(files)),
            encoding="utf-8")
    return d


def make_code(root: Path, mode: str = "ok") -> Path:
    code = root / f"code-{mode}"
    (code / "app").mkdir(parents=True)
    (code / "app" / "__init__.py").write_text("", encoding="utf-8")
    (code / "app" / "__main__.py").write_text(TOY_APP.format(mode=mode), encoding="utf-8")
    (code / "tests").mkdir()
    return code


@pytest.fixture
def env(tmp_path):
    seed = tmp_path / "seed.json"
    seed.write_text('{"org": "toy"}', encoding="utf-8")
    return {"python": PY, "seed": seed, "tmp_root": tmp_path / "wtmp"}


def run(code, stage, out, ref, env, **kw):
    return referee.run_stage(code, stage, out, referee_dir=ref, **env, **kw)


def by_id(rows):
    return {r.test_id: r for r in rows}


# ------------------------------------------------------------------ brief tests

def test_app_start_failure_recorded(tmp_path, env):
    ref = make_referee(tmp_path, {"test_basic.py": REF_BASIC})
    rows = run(make_code(tmp_path, "exit"), "SPEC-001", tmp_path / "out", ref, env)
    assert len(rows) == 4  # every applicable test of the file, none dropped
    assert {r.outcome for r in rows} == {"app-start-failure"}
    assert all("exited with code 3" in r.notes for r in rows)
    assert "refusing to start" in rows[0].details  # the app's own output kept for evidence
    # never healthy (500 on /health): same outcome, after the health timeout
    rows = run(make_code(tmp_path, "unhealthy"), "SPEC-001", tmp_path / "out2", ref, env,
               health_timeout=2.0)
    assert {r.outcome for r in rows} == {"app-start-failure"}
    assert all("not healthy" in r.notes for r in rows)


def test_process_tree_killed_and_port_free(tmp_path, env, monkeypatch):
    pids = tmp_path / "pids.jsonl"
    monkeypatch.setenv("TOY_PIDS", str(pids))
    ref = make_referee(tmp_path, {"test_a.py": REF_SUPERSEDE, "test_basic.py": REF_BASIC})
    rows = run(make_code(tmp_path), "SPEC-001", tmp_path / "out", ref, env)
    assert {r.outcome for r in by_id(rows).values() if r.test_id.startswith("test_a")} == {"pass"}
    starts = [json.loads(ln) for ln in pids.read_text().splitlines()]
    assert len(starts) == 2  # a fresh app per referee file
    for s in starts:
        for pid in (s["app"], s["child"]):
            assert not _alive(pid), f"pid {pid} survived"
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1", s["port"])) != 0
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", s["port"]))


def test_superseded_excluded_at_spec004(tmp_path, env):
    ref = make_referee(tmp_path, {"test_a.py": REF_SUPERSEDE})
    code = make_code(tmp_path)
    rows = {st: run(code, st, tmp_path / st, ref, env)
            for st in ("SPEC-001", "SPEC-002", "SPEC-003", "SPEC-004")}
    got = {st: sorted(r.test_id.split("::")[1] for r in rs) for st, rs in rows.items()}
    assert got["SPEC-001"] == ["test_old_rule", "test_plain_001"]
    assert got["SPEC-002"] == ["test_changed_by_003", "test_old_rule", "test_plain_001"]
    assert got["SPEC-003"] == ["test_old_rule", "test_plain_001"]
    assert got["SPEC-004"] == ["test_new_004", "test_plain_001"]
    assert {r.stage_kind for r in rows["SPEC-003"]} == {"regression"}
    assert {r.stage_kind for r in rows["SPEC-004"]} == {"spec"}
    assert {r.outcome for rs in rows.values() for r in rs} == {"pass"}


def test_hash_mismatch_refuses(tmp_path, env):
    ref = make_referee(tmp_path, {"test_a.py": REF_SUPERSEDE})
    code = make_code(tmp_path)
    # CRLF in the working tree hashes like the committed LF blob: accepted
    p = ref / "test_a.py"
    p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert referee.verify_sums(ref)
    p.write_text(REF_SUPERSEDE + "\n# tampered\n", encoding="utf-8")
    with pytest.raises(RefereeError, match="mismatch"):
        run(code, "SPEC-001", tmp_path / "out", ref, env)
    assert not (tmp_path / "out" / "rows.json").exists()


def test_hash_unlisted_or_missing_refuses(tmp_path):
    ref = make_referee(tmp_path, {"test_a.py": REF_SUPERSEDE})
    (ref / "conftest.py").write_text("", encoding="utf-8")
    with pytest.raises(RefereeError, match="not listed"):
        referee.verify_sums(ref)
    (ref / "conftest.py").unlink()
    (ref / "test_a.py").unlink()
    with pytest.raises(RefereeError, match="missing"):
        referee.verify_sums(ref)
    (ref / "SHA256SUMS").unlink()
    with pytest.raises(RefereeError, match="SHA256SUMS"):
        referee.verify_sums(ref)


# ------------------------------------------------------------------ added

def test_outcomes_mapped_from_junit(tmp_path, env):
    ref = make_referee(tmp_path, {"test_basic.py": REF_BASIC})
    out = tmp_path / "out"
    rows = by_id(run(make_code(tmp_path), "SPEC-002", out, ref, env))
    assert {k: r.outcome for k, r in rows.items()} == {
        "test_basic.py::test_health": "pass",
        "test_basic.py::test_missing_is_200": "fail",
        "test_basic.py::test_errors": "error",
        "test_basic.py::test_skipped": "skip",
        "test_basic.py::test_param[/ok-200]": "pass",
        "test_basic.py::test_param[/nope-404]": "pass",
        "test_basic.py::TestGroup::test_in_class": "pass",
    }
    f = rows["test_basic.py::test_missing_is_200"]
    assert (f.spec, f.ac, f.file, f.stage, f.stage_kind) == (
        "SPEC-001", "AC2", "test_basic.py", "SPEC-002", "spec")
    assert "expected 200 for /missing" in f.message + f.details
    assert "fixture exploded" in rows["test_basic.py::test_errors"].details
    assert (out / "junit-test_basic.xml").is_file()
    saved = json.loads((out / "rows.json").read_text(encoding="utf-8"))
    assert {r["test_id"] for r in saved} == set(rows)


def test_missing_spec_marker_refuses(tmp_path, env):
    ref = make_referee(tmp_path, {"test_x.py": REF_HEAD + "\n\ndef test_unmarked():\n    pass\n"})
    with pytest.raises(RefereeError, match="spec marker"):
        run(make_code(tmp_path), "SPEC-001", tmp_path / "out", ref, env)


@pytest.mark.parametrize("markers,stage,want", [
    ({"spec": "SPEC-001", "superseded_by": []}, "SPEC-000", False),
    ({"spec": "SPEC-001", "superseded_by": []}, "SPEC-001", True),
    ({"spec": "SPEC-002", "superseded_by": ["SPEC-004"]}, "SPEC-003", True),
    ({"spec": "SPEC-002", "superseded_by": ["SPEC-004"]}, "SPEC-004", False),
    ({"spec": "SPEC-002", "superseded_by": ["SPEC-010"]}, "SPEC-009", True),
])
def test_applicable(markers, stage, want):
    assert referee.applicable(markers, stage) is want


def test_bad_stage_refused(tmp_path, env):
    with pytest.raises(RefereeError, match="stage"):
        referee.run_stage(tmp_path, "SPEC-4", tmp_path / "o", referee_dir=tmp_path, **env)


def _alive(pid: int) -> bool:
    if os.name == "nt":
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True,
                           text=True)
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def test_run_referee_all_then_csv(tmp_path, env):
    from harness import analyze
    ref = make_referee(tmp_path, {"test_a.py": REF_SUPERSEDE})
    code = make_code(tmp_path)
    runs = tmp_path / "runs"
    sd = runs / "clsdd" / "2" / "SPEC-001"
    (sd / ".done").mkdir(parents=True)
    (sd / ".done" / "snapshot").write_text("{}", encoding="utf-8")
    import shutil
    shutil.copytree(code, sd / "code")
    (runs / "clsdd" / "2" / "SPEC-002").mkdir()  # not completed: no snapshot
    out = tmp_path / "data"
    analyze.run_referee_all(referee.REPO, runs=runs, out=out, python=PY, referee_dir=ref,
                            tmp_root=env["tmp_root"])
    rows = analyze.referee_rows(runs, out)
    assert [(r["stage"], r.get("test_id"), r.get("outcome")) for r in rows] == [
        ("SPEC-001", "test_a.py::test_old_rule", "pass"),
        ("SPEC-001", "test_a.py::test_plain_001", "pass"),
        # 8-prep (g): the harness's restart-persistence row; the toy app has no POST /expenses
        ("SPEC-001", "harness::restart_persistence", "fail"),
        ("SPEC-002", None, None)]
    rp = rows[2]
    assert (rp["spec"], rp["ac"], rp["stage_kind"]) == ("SPEC-001", "", "spec")
    assert "no code snapshot" in rows[-1]["notes"]
    # tampered suite: refused before any app starts, earlier results untouched
    (ref / "test_a.py").write_text("tampered", encoding="utf-8")
    with pytest.raises(RefereeError):
        analyze.run_referee_all(referee.REPO, runs=runs, out=out, python=PY, referee_dir=ref,
                                tmp_root=env["tmp_root"])
    assert (out / "referee-raw" / "clsdd" / "2" / "SPEC-001" / "rows.json").is_file()


# ------------------------------------------------------------------ fix round 1

def test_nested_test_file_refused(tmp_path, env):
    ref = make_referee(tmp_path, {"test_a.py": REF_SUPERSEDE})
    (ref / "sub").mkdir()
    (ref / "sub" / "test_b.py").write_text(REF_SUPERSEDE, encoding="utf-8")
    sums = ref / "SHA256SUMS"
    sums.write_text(sums.read_text(encoding="utf-8")
                    + f"{_sha((ref / 'sub' / 'test_b.py').read_bytes())}  referee/sub/test_b.py\n",
                    encoding="utf-8")
    with pytest.raises(RefereeError, match="top-level"):
        run(make_code(tmp_path), "SPEC-001", tmp_path / "out", ref, env)


def test_zero_tests_refused(tmp_path, env):
    ref = make_referee(tmp_path, {"test_empty.py": "X = 1\n"})
    with pytest.raises(RefereeError, match="zero tests"):
        run(make_code(tmp_path), "SPEC-001", tmp_path / "out", ref, env)


def test_unreadable_junit_is_error_not_abort(tmp_path, env, monkeypatch):
    import xml.etree.ElementTree as ET

    def broken(path):
        raise ET.ParseError("no element found: line 1, column 0")
    monkeypatch.setattr(referee, "parse_junit", broken)
    ref = make_referee(tmp_path, {"test_a.py": REF_SUPERSEDE})
    rows = run(make_code(tmp_path), "SPEC-001", tmp_path / "out", ref, env)
    assert len(rows) == 2 and {r.outcome for r in rows} == {"error"}
    assert all("junit report unreadable" in r.notes for r in rows)


REF_DIE = REF_HEAD + '''

@pytest.mark.spec("SPEC-001")
@pytest.mark.ac("AC1")
def test_kills_app():
    try:
        get("/die")
    except Exception:
        pass


@pytest.mark.spec("SPEC-001")
@pytest.mark.ac("AC2")
def test_after():
    assert get("/ok") == 200
'''


def test_app_death_during_run_noted(tmp_path, env):
    ref = make_referee(tmp_path, {"test_die.py": REF_DIE})
    rows = by_id(run(make_code(tmp_path), "SPEC-001", tmp_path / "out", ref, env))
    assert rows["test_die.py::test_after"].outcome == "fail"
    assert all("app exited with code 5 during the run" in r.notes for r in rows.values())


def test_run_captured_timeout_kills_tree(tmp_path):
    code, _ = referee.run_captured([sys.executable, "-c", "import time; time.sleep(60)"],
                                   tmp_path, dict(os.environ), timeout=1)
    assert code is None
    code, text = referee.run_captured([sys.executable, "-c", "print('hi')"], tmp_path,
                                      dict(os.environ), timeout=30)
    assert (code, text.strip()) == (0, "hi")


def test_relative_paths(tmp_path, env, monkeypatch):
    """Dry-run bug: a relative `out` made pytest (cwd = the referee copy) write the junit report
    somewhere else, so a passing test was recorded as `error: no junit report`."""
    ref = make_referee(tmp_path, {"test_basic.py": REF_BASIC})
    make_code(tmp_path)
    monkeypatch.chdir(tmp_path)
    rows = by_id(referee.run_stage(Path("code-ok"), "SPEC-001", Path("out"),
                                   referee_dir=Path("referee"), **env))
    assert rows["test_basic.py::test_health"].outcome == "pass"
    assert (tmp_path / "out" / "junit-test_basic.xml").is_file()
