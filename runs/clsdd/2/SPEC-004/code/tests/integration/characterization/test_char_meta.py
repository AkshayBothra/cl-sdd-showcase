"""SPEC-003 AC5 (suite is repeatable and isolated; deviations are listed) and AC6 (service unchanged)."""
import re
import subprocess
from pathlib import Path

import pytest

from char_support import CEO, EMP1, EMP4, MGR_ENG, MGR_FIN, ROOT, VP, Svc, body

HERE = Path(__file__).resolve().parent
OTHER_FILES = sorted(p.name for p in HERE.glob("test_char_*.py") if p.name != Path(__file__).name)
TS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z")


def _scrub(v):
    if isinstance(v, dict):
        return {k: _scrub(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_scrub(x) for x in v]
    return TS.sub("<ts>", v) if isinstance(v, str) else v


@pytest.mark.parametrize("name", OTHER_FILES)
def test_SPEC_003_AC5_each_file_is_self_contained(name):
    """A file that imports no sibling test module and uses a per-test database can run on its own."""
    src = (HERE / name).read_text(encoding="utf-8")
    imports = re.findall(r"^(?:from|import)\s+(test_char_\w+)", src, re.M)
    assert imports == []
    assert "char_support" in src


def test_SPEC_003_AC5_deviation_comments_are_listed():
    text = (HERE / "DEVIATIONS.md").read_text(encoding="utf-8")
    flagged = [p.name for p in HERE.glob("test_char_*.py") if "DEVIATION:" in
               "\n".join(l for l in p.read_text(encoding="utf-8").splitlines() if l.lstrip().startswith("#"))]
    section = text.split("## Deviations from the contract documents", 1)[1].split("\n## ", 1)[0]
    if flagged:
        assert all(n in section for n in flagged), (flagged, section)
    else:
        assert "None found" in section


def _replay(db):
    s = Svc(db)
    try:
        out = []
        out.append(s.req("POST", "/expenses", EMP1, body("120.00", "EUR", "travel", "trip")))
        out.append(s.req("POST", "/expenses", EMP1, body("9000.00")))
        out.append(s.req("POST", "/expenses", EMP4, body("abc")))
        out.append(s.req("POST", "/expenses/1/approve", EMP1))
        out.append(s.req("POST", "/expenses/1/approve", MGR_ENG))
        out.append(s.req("POST", "/expenses/2/approve", MGR_ENG))
        out.append(s.req("POST", "/expenses/2/reject", VP, {"reason": "no"}))
        out.append(s.req("POST", "/expenses/2/approve", CEO))
        for u in (EMP1, MGR_ENG, VP, CEO, MGR_FIN):
            out.append(s.req("GET", "/expenses", u))
            out.append(s.req("GET", "/expenses/2", u))
            out.append(s.req("GET", "/expenses/2/audit", u))
        return _scrub(out)
    finally:
        s.stop()


def test_SPEC_003_AC6_replay_is_identical_on_fresh_databases(tmp_path):
    assert _replay(tmp_path / "a.db") == _replay(tmp_path / "b.db")


def test_SPEC_003_AC6_app_directory_unchanged():
    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout
    assert git("status", "--porcelain", "--", "app") == ""
