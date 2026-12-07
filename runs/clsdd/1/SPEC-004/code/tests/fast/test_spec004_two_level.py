"""SPEC-004 fast tests (threshold comparison and the E4 outcomes table)."""
from app.approvals import approve_outcome, required_approvals

FX = {"USD": "1", "EUR": "1.0800"}
T = "1000.00"


def test_spec004_ac1_threshold_boundaries():
    """SPEC-004-AC1: threshold comparison on exact USD"""
    assert required_approvals("1000.00", "USD", FX, T) == 2
    assert required_approvals("999.99", "USD", FX, T) == 1
    assert required_approvals("925.93", "EUR", FX, T) == 2
    assert required_approvals("925.92", "EUR", FX, T) == 1


def test_spec004_ac2_first_approval_with_manager():
    """SPEC-004-AC2: first approval"""
    assert approve_outcome(True, 0, 2, True) == "first_approval"


def test_spec004_ac3_second_approval_finalises():
    """SPEC-004-AC3: second approval finalises"""
    assert approve_outcome(True, 1, 2, True) == "approved"
    assert approve_outcome(True, 1, 2, False) == "approved"


def test_spec004_ac4_not_within_limit_escalates():
    """SPEC-004-AC4: escalation, not an approval"""
    assert approve_outcome(False, 0, 2, True) == "escalated"
    assert approve_outcome(False, 1, 2, True) == "escalated"
    assert approve_outcome(False, 0, 1, True) == "escalated"


def test_spec004_not_within_limit_no_manager_refused():
    """E4 table row: escalation without a manager is refused (SPEC-002 behaviour, no AC tag)."""
    assert approve_outcome(False, 1, 2, False) is None


def test_spec004_ac6_first_approval_without_manager_refused():
    """SPEC-004-AC6: first approval without manager refused"""
    assert approve_outcome(True, 0, 2, False) is None


def test_spec004_ac7_single_approval_unchanged():
    """SPEC-004-AC7: single-approval expense unchanged"""
    assert approve_outcome(True, 0, 1, True) == "approved"
    assert approve_outcome(True, 0, 1, False) == "approved"
