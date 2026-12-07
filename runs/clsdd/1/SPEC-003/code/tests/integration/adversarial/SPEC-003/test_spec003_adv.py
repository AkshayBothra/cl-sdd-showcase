"""Adversarial structural checks for SPEC-003 (white-box; no service needed)."""
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_spec003_ac1_suite_lives_in_characterization_dir():
    """SPEC-003-AC1: the suite is defined as tests/characterization/ and Appendix D runs
    `python -m pytest tests/characterization`; it must contain test files."""
    files = glob.glob(os.path.join(ROOT, "tests", "characterization", "test_*.py"))
    assert files, "no test files under tests/characterization/"


def test_spec003_ac5_deviations_file_says_none_found():
    """SPEC-003-AC5: DEVIATIONS.md says None found when no DEVIATION: comments exist."""
    doc = open(os.path.join(ROOT, "tests", "characterization", "DEVIATIONS.md"), encoding="utf-8").read()
    assert re.search(r"^None found\s*$", doc, re.M)


def test_spec003_ac6_git_baseline_available():
    """SPEC-003-AC6: baseline comparison needs git history; check it is present."""
    assert os.path.isdir(os.path.join(ROOT, ".git"))


def test_spec003_ac3_ac4_seed_present_for_service():
    """SPEC-003-AC3/AC4: tests start the service with --seed seed/org.json."""
    assert os.path.isfile(os.path.join(ROOT, "seed", "org.json"))
