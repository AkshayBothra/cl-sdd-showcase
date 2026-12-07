"""SPEC-003 AC5 / AC6 checks (tests tagged SPEC-003-AC5, SPEC-003-AC6)."""
import os
import re
import subprocess
import sys
import time

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests", "integration"))
from test_http import VALID, free_port  # noqa: E402

SUITE = "tests/integration/test_spec003_characterization.py"
BASELINE = "b249e9c"  # commit that added SPEC-003 (app/ as delivered before this spec)


def run_pytest(*args):
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args],
                          cwd=ROOT, capture_output=True, text=True, timeout=600)


def test_SPEC_003_AC5_suite_repeatable_three_times_and_alone():
    for _ in range(3):
        r = run_pytest(SUITE)
        assert r.returncode == 0, r.stdout + r.stderr
    # the suite file run entirely on its own (single file, no other test modules collected)
    r = run_pytest(SUITE, "-k", "SPEC_003")
    assert r.returncode == 0, r.stdout + r.stderr


def test_SPEC_003_AC5_deviations_listed():
    text = open(os.path.join(ROOT, "tests", "characterization", "DEVIATIONS.md"), encoding="utf-8").read()
    src = open(os.path.join(ROOT, SUITE), encoding="utf-8").read()
    if re.search(r"#\s*DEVIATION:", src):
        assert "None found" not in text.split("\n## ")[0]
    else:
        assert "None found" in text


def test_SPEC_003_AC6_app_unchanged_since_before_spec():
    r = subprocess.run(["git", "diff", "--stat", BASELINE, "--", "app"], cwd=ROOT,
                       capture_output=True, text=True, check=True)
    assert r.stdout.strip() == ""


def _scrub(o):
    if isinstance(o, dict):
        return {k: ("<ts>" if k.endswith("_at") or k == "at" else _scrub(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [_scrub(v) for v in o]
    return o


STEPS = [
    ("GET", "/health", None, None),
    ("POST", "/expenses", "u-mgr-eng", VALID),
    ("POST", "/expenses", "u-mgr-eng", dict(VALID, amount="0")),
    ("POST", "/expenses", None, VALID),
    ("GET", "/expenses", "u-mgr-eng", None),
    ("GET", "/expenses/1", "u-vp-ops", None),
    ("GET", "/approvals", "u-vp-ops", None),
    ("POST", "/expenses/1/approve", "u-mgr-eng", None),
    ("POST", "/expenses/1/approve", "u-vp-ops", None),
    ("GET", "/expenses/1/audit", "u-mgr-eng", None),
    ("GET", "/expenses/1/audit", "u-mgr-fin", None),
]


def _replay(base):
    out = []
    for m, p, u, body in STEPS:
        h = {"X-User-Id": u} if u else {}
        r = httpx.request(m, base + p, headers=h, json=body, timeout=5)
        try:
            b = _scrub(r.json())
        except ValueError:
            b = r.text
        out.append((r.status_code, b))
    return out


def _start(cwd, db):
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db", str(db),
                             "--seed", os.path.join(ROOT, "seed", "org.json")], cwd=cwd)
    base = f"http://127.0.0.1:{port}"
    end = time.time() + 10
    while time.time() < end:
        try:
            if httpx.get(base + "/health", timeout=1).status_code == 200:
                return proc, base
        except httpx.HTTPError:
            time.sleep(0.1)
    proc.terminate()
    raise RuntimeError("service did not start")


def test_SPEC_003_AC6_replay_same_responses_as_baseline(tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    tar = subprocess.run(["git", "archive", BASELINE, "app"], cwd=ROOT, capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(old)], input=tar.stdout, check=True)
    p1, b1 = _start(old, tmp_path / "a.db")
    p2, b2 = _start(ROOT, tmp_path / "b.db")
    try:
        r1, r2 = _replay(b1), _replay(b2)
        assert r1 == r2
        assert r1[1][0] == 201
    finally:
        for p in (p1, p2):
            p.terminate()
            p.wait(10)
