import pytest

from app.money import amount_usd, is_positive_money
from app.server import validate

FX = {"USD": "1", "EUR": "1.0800", "GBP": "1.2700", "INR": "0.0120"}


def test_SPEC_001_AC1_usd_conversion_half_up():
    assert amount_usd("925.93", FX["EUR"]) == "1000.00"
    assert amount_usd("10.05", FX["INR"]) == "0.12"
    assert amount_usd("0.04", FX["INR"]) == "0.00"
    assert amount_usd("0.50", "0.0100") == "0.01"  # exact half rounds up
    assert amount_usd("12.34", FX["USD"]) == "12.34"
    assert amount_usd("999999999.99", FX["GBP"]) == "1269999999.99"


@pytest.mark.parametrize("v", ["0.01", "999999999.99", "12.50", "0.10"])
def test_SPEC_001_AC1_valid_amounts(v):
    assert is_positive_money(v)


@pytest.mark.parametrize(
    "v",
    ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00",
     "12.50\n", 12.5, None, True, ""],
)
def test_SPEC_001_AC2_invalid_amounts(v):
    assert not is_positive_money(v)
    assert validate({"amount": v, "currency": "USD", "category": "travel", "description": "x"})[0] == "amount"


def test_SPEC_001_AC3_validation_order_and_rules():
    ok = {"amount": "1.00", "currency": "USD", "category": "travel", "description": "x"}
    assert validate(ok) is None
    assert validate({**ok, "extra": 1}) is None
    for cur in ("usd", "JPY", "", None, 5):
        assert validate({**ok, "currency": cur})[0] == "currency"
    for cat in ("Travel", "food", None):
        assert validate({**ok, "category": cat})[0] == "category"
    for d in ("", "   ", "a" * 501, 5, None):
        assert validate({**ok, "description": d})[0] == "description"
    assert validate({**ok, "description": "é" * 500}) is None
    assert validate({"amount": "x", "currency": "bad", "category": "bad", "description": ""})[0] == "amount"
    assert validate({**ok, "currency": "bad", "description": ""})[0] == "currency"
    for body in ([], "text", None, 3):
        assert validate(body) == (None, "body must be a JSON object")
    missing = {k: v for k, v in ok.items() if k != "description"}
    assert validate(missing)[0] == "description"
