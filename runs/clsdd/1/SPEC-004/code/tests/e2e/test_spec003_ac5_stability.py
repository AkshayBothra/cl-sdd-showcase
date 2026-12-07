"""SPEC-003-AC5: the characterization suite passes on the unchanged service three runs in a row
and file by file; deviations are declared (or 'None found')."""
import glob
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FILES = sorted(glob.glob(os.path.join(ROOT, "tests", "integration", "test_spec003_ac[1-4]_*.py")))
DEVIATIONS = os.path.join(ROOT, "tests", "characterization", "DEVIATIONS.md")


def run_pytest(*targets):
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *targets],
                          cwd=ROOT, capture_output=True, text=True, timeout=900)


def test_spec003_ac5_suite_files_exist():
    """SPEC-003-AC5"""
    assert len(FILES) == 4


@pytest.mark.parametrize("n", [1, 2, 3])
def test_spec003_ac5_full_suite_run(n):
    """SPEC-003-AC5: three consecutive full runs"""
    r = run_pytest(*FILES)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]


@pytest.mark.parametrize("path", FILES, ids=[os.path.basename(f) for f in FILES])
def test_spec003_ac5_each_file_alone(path):
    """SPEC-003-AC5: each file on its own"""
    r = run_pytest(path)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]


def test_spec003_ac5_deviations_consistent():
    """SPEC-003-AC5: DEVIATION: comments and DEVIATIONS.md agree"""
    with open(DEVIATIONS, encoding="utf-8") as f:
        doc = f.read()
    marked = []
    for path in FILES + [os.path.join(ROOT, "tests", "integration", "spec003_helpers.py")]:
        with open(path, encoding="utf-8") as f:
            marked += re.findall(r"#\s*DEVIATION:.*", f.read())
    if marked:
        for line in marked:
            assert line.split("DEVIATION:", 1)[1].strip()[:20] in doc
    else:
        assert re.search(r"^None found\s*$", doc, re.M)
