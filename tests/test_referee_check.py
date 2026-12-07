"""harness.referee_check on small fixture suites (no real referee tests involved)."""
import sys
from pathlib import Path

import pytest

from harness import referee_check as rc

REQ = {"SPEC-001": ["AC1", "AC2"], "SPEC-002": ["AC1"], "SPEC-004": ["AC1"]}
PY = Path(sys.executable)


def good_markers():
    return {
        "test_spec001_a.py::t1": {"spec": ["SPEC-001"], "ac": ["AC1"], "superseded_by": []},
        "test_spec001_a.py::t2": {"spec": ["SPEC-001"], "ac": ["AC2"], "superseded_by": ["SPEC-002"]},
        "test_spec002_a.py::t1": {"spec": ["SPEC-002"], "ac": ["AC1"], "superseded_by": ["SPEC-004"]},
        "test_spec004_a.py::t1": {"spec": ["SPEC-004"], "ac": ["AC1"], "superseded_by": []},
    }


def test_evaluate_good():
    problems, counts = rc.evaluate(good_markers(), REQ)
    assert problems == [] and counts["SPEC-001"] == {"AC1": 1, "AC2": 1}


def test_evaluate_flags_each_defect():
    m = good_markers()
    del m["test_spec001_a.py::t2"]
    m["x.py::nospec"] = {"spec": [], "ac": ["AC1"], "superseded_by": []}
    m["x.py::noac"] = {"spec": ["SPEC-002"], "ac": [], "superseded_by": []}
    m["x.py::spec3"] = {"spec": ["SPEC-003"], "ac": ["AC1"], "superseded_by": []}
    m["x.py::early"] = {"spec": ["SPEC-004"], "ac": ["AC1"], "superseded_by": ["SPEC-002"]}
    m["x.py::badac"] = {"spec": ["SPEC-001"], "ac": ["AC9"], "superseded_by": []}
    text = "\n".join(rc.evaluate(m, REQ)[0])
    for needle in ("SPEC-001 AC2: no test", "nospec: needs exactly one", "noac: no ac marker",
                   "spec3: spec 'SPEC-003'", "early: superseded_by SPEC-002 is not later",
                   "badac: SPEC-001 has no AC9"):
        assert needle in text, needle


def test_evaluate_zero_tests():
    assert "collected 0 tests" in rc.evaluate({}, REQ)[0]


def test_structure(tmp_path):
    (tmp_path / "test_spec001_a.py").write_text("")
    (tmp_path / "conftest.py").write_text("")
    assert rc.check_structure(tmp_path) == []
    (tmp_path / "pytest.ini").write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "helper.py").write_text("")
    text = "\n".join(rc.check_structure(tmp_path))
    assert "pytest.ini" in text and "sub/" in text and "helper.py" in text


@pytest.mark.parametrize("src,bad", [
    ('import os\nU = os.environ["REFEREE_BASE_URL"]\n', False),
    ('import os\nU = os.environ.get("REFEREE_BASE_URL", "x")\n', False),
    ('import os\nU = os.getenv("REFEREE_BASE_URL")\n', False),
    ('import os\nU = os.environ["HOME"]\n', True),
    ('import os\nU = os.getenv("PATH")\n', True),
    ('import os\nU = dict(os.environ)\n', True),
    ('import os\nk = "A"\nU = os.environ[k]\n', True),
    ('from os import environ\nU = environ.get("X")\n', True),
    ('from os import getenv as g\nU = g("HOME")\n', True),
    ('from os import getenv as g\nU = g("REFEREE_BASE_URL")\n', False),
    ('from os import environ as E\nU = E["HOME"]\n', True),
    ('from os import environ as E\nU = E.get("REFEREE_BASE_URL")\n', False),
    ('import os as o\nU = o.getenv("HOME")\n', True),
])
def test_env_use(tmp_path, src, bad):
    f = tmp_path / "test_x.py"
    f.write_text(src)
    assert bool(rc.check_env_use(f)) is bad


def _suite(tmp_path, body):
    d = tmp_path / "suite"
    d.mkdir()
    (d / "conftest.py").write_text(
        "def pytest_configure(config):\n"
        "    for n in ('spec', 'ac', 'superseded_by'):\n"
        "        config.addinivalue_line('markers', n + '(x)')\n")
    (d / "test_spec001_a.py").write_text(body)
    return d


def test_run_checks_end_to_end(tmp_path):
    d = _suite(tmp_path, "import pytest\n"
               "@pytest.mark.spec('SPEC-001')\n@pytest.mark.ac('AC1')\ndef test_a():\n    pass\n"
               "@pytest.mark.spec('SPEC-001')\n@pytest.mark.ac('AC2')\n"
               "@pytest.mark.superseded_by('SPEC-002')\ndef test_b():\n    pass\n")
    res = rc.run_checks(d, PY, {"SPEC-001": ["AC1", "AC2"]})
    assert res["ok"], res["problems"]
    assert res["tests"] == 2 and res["superseded_by"] == {"test_spec001_a.py::test_b": ["SPEC-002"]}
    assert not list(d.rglob("__pycache__")), "suite dir left untouched"


def test_run_checks_collection_error_and_missing_ac(tmp_path):
    d = _suite(tmp_path, "import pytest\n"
               "@pytest.mark.spec('SPEC-001')\n@pytest.mark.ac('AC1')\ndef test_a():\n    pass\n")
    res = rc.run_checks(d, PY, {"SPEC-001": ["AC1", "AC2"]})
    assert not res["ok"] and any("SPEC-001 AC2: no test" in p for p in res["problems"])
    (d / "test_spec001_b.py").write_text("def test(:\n")
    res = rc.run_checks(d, PY, {"SPEC-001": ["AC1"]})
    assert not res["ok"] and any("syntax error" in p or "collection failed" in p
                                 for p in res["problems"])


def test_evaluate_refuses_bare_superseded_by():
    m = good_markers()
    m["test_spec001_a.py::t2"]["superseded_by"] = [None]
    text = "\n".join(rc.evaluate(m, REQ)[0])
    assert "test_spec001_a.py::t2: bare superseded_by()" in text
