"""Unit tests for approval rules. IDs: SPEC-002-AC#."""
import json
from decimal import Decimal

import pytest

from app.approvals import Org, exact_usd, validate_reason

with open("seed/org.json", encoding="utf-8") as _f:
    _SEED = json.load(_f)
ORG = Org(_SEED["users"])
FX = _SEED["fx_to_usd"]


@pytest.mark.parametrize("amount,cur,ok", [
    ("5000.00", "USD", True), ("5000.01", "USD", False),
    ("4629.63", "EUR", False), ("4629.62", "EUR", True)])
def test_SPEC_002_AC2_within_limit_exact(amount, cur, ok):
    assert ORG.within_limit("u-mgr-eng", exact_usd(amount, cur, FX)) is ok


def test_SPEC_002_AC3_zero_limit_never_within():
    assert not ORG.within_limit("u-mgr-zero", Decimal("0.00048"))


def test_SPEC_002_AC6_chain_and_visibility():
    assert ORG.chain("u-emp-01") == ["u-mgr-eng", "u-vp-ops", "u-ceo"]
    assert ORG.chain("u-ceo") == []
    assert ORG.can_see("u-ceo", "u-emp-01") and ORG.can_see("u-emp-01", "u-emp-01")
    assert not ORG.can_see("u-emp-03", "u-emp-01")
    assert not ORG.can_see("u-emp-01", "u-mgr-eng")  # subordinate
    assert not ORG.can_see("u-mgr-fin", "u-emp-01")


@pytest.mark.parametrize("body", [{}, {"reason": ""}, {"reason": "   "}, {"reason": None},
                                  {"reason": "x" * 501}, {"reason": 5}])
def test_SPEC_002_AC4_invalid_reason(body):
    assert validate_reason(body)[0] == "reason"


@pytest.mark.parametrize("body", [[], "x", None, 3])
def test_SPEC_002_AC4_non_object_body(body):
    assert validate_reason(body)[0] is None


def test_SPEC_002_AC4_valid_reason():
    assert validate_reason({"reason": " x" + "y" * 498}) is None
