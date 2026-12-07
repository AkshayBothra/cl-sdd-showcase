"""Adversarial structural checks for SPEC-003 (white-box; the service cannot start here: seed/org.json is absent from the workspace)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_SPEC_003_AC5_suite_at_specified_path():
    """SPEC-003-AC5: Appendix B/D place the suite at tests/characterization/."""
    assert (ROOT / "tests" / "characterization").is_dir()


def test_SPEC_003_AC5_deviations_file_at_specified_path():
    """SPEC-003-AC5: DEVIATIONS.md must be tests/characterization/DEVIATIONS.md."""
    assert (ROOT / "tests" / "characterization" / "DEVIATIONS.md").is_file()


def test_SPEC_003_AC4_every_step_has_a_test():
    """SPEC-003-AC4: steps 1-7 each named by a test."""
    src = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").rglob("test_char_refusals.py"))
    for n in range(1, 8):
        assert re.search(rf"AC4_step{n}_", src), n


def test_SPEC_003_AC6_app_check_not_vacuous():
    """SPEC-003-AC6: the 'app unchanged' test relies on git; with no git repo it passes vacuously."""
    src = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").rglob("test_char_meta.py"))
    assert "git" not in src or (ROOT / ".git").exists()
