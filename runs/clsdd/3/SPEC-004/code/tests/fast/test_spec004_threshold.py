"""SPEC-004 fast tests: threshold comparison on exact USD amounts."""
import pytest

from app.approvals import approvals_required, exact_usd

T = "1000.00"


@pytest.mark.parametrize("amount,rate,need", [
    ("1000.00", "1", 2), ("999.99", "1", 1),
    ("925.93", "1.0800", 2), ("925.92", "1.0800", 1),
])
def test_SPEC_004_AC1_threshold_boundary(amount, rate, need):
    assert approvals_required(exact_usd(amount, rate), T) == need


def test_SPEC_004_AC7_no_threshold_means_one():
    assert approvals_required(exact_usd("999999.00", "1"), None) == 1
