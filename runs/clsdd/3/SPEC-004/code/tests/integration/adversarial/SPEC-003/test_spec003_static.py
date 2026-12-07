"""Adversarial static checks for SPEC-003 (no running app needed)."""
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
IMPL = os.path.join(ROOT, "tests", "integration", "test_spec003_characterization.py")


def _suite_files():
    return glob.glob(os.path.join(ROOT, "tests", "characterization", "**", "test_*.py"), recursive=True)


def test_SPEC_003_AC1_suite_lives_under_tests_characterization():
    """SPEC-003-AC1: the suite must be under tests/characterization/ (Appendix C preamble, B scope)."""
    assert _suite_files(), "no test files under tests/characterization/"


def test_SPEC_003_AC5_pytest_tests_characterization_collects_tests():
    """SPEC-003-AC5: Appendix D runs `python -m pytest tests/characterization`; it must collect tests."""
    assert _suite_files(), "pytest tests/characterization would collect nothing"


def test_SPEC_003_AC4_each_d6_step_has_test_in_suite():
    """SPEC-003-AC4: steps 1-7 each have a named test (wherever the suite is)."""
    src = open(IMPL, encoding="utf-8").read()
    for n in range(1, 8):
        assert re.search(rf"def test_SPEC_003_AC4_step{n}_", src)


def test_SPEC_003_AC4_unchanged_after_refusal_asserted():
    """SPEC-003-AC4: refusal tests re-check expense+history via _unchanged()."""
    src = open(IMPL, encoding="utf-8").read()
    body = src[src.index("def test_SPEC_003_AC4_step1"):]
    assert body.count("_unchanged(") >= 7
