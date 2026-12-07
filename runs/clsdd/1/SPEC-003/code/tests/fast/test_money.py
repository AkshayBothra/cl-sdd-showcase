"""Unit tests for money validation and conversion. IDs: SPEC-001-AC#."""
import pytest

from app.money import amount_usd, parse_money, validate_expense_body

FX = {"USD": "1", "EUR": "1.0800", "GBP": "1.2700", "INR": "0.0120"}
GOOD = {"amount": "1.00", "currency": "USD", "category": "travel", "description": "x"}


@pytest.mark.parametrize("amount,currency,expected", [
    ("925.93", "EUR", "1000.00"),
    ("10.05", "INR", "0.12"),
    ("0.04", "INR", "0.00"),
    ("999999999.99", "GBP", "1269999999.99"),
    ("0.01", "USD", "0.01"),
])
def test_SPEC_001_AC1_amount_usd_rounding(amount, currency, expected):
    assert amount_usd(amount, currency, FX) == expected


@pytest.mark.parametrize("amount", ["0.01", "999999999.99", "12.50"])
def test_SPEC_001_AC1_valid_amounts(amount):
    assert validate_expense_body({**GOOD, "amount": amount}) is None


@pytest.mark.parametrize("amount", [
    "0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00",
    "12.50\n", 12.5, None, True, [],
])
def test_SPEC_001_AC2_invalid_amounts(amount):
    assert parse_money(amount) is None or amount == "0.00"
    r = validate_expense_body({**GOOD, "amount": amount})
    assert r is not None and r[0] == "amount"


def test_SPEC_001_AC2_missing_amount():
    body = dict(GOOD)
    del body["amount"]
    assert validate_expense_body(body)[0] == "amount"


@pytest.mark.parametrize("field,value", [
    ("currency", "usd"), ("currency", "JPY"), ("currency", ""), ("currency", 5),
    ("category", "Travel"), ("category", "food"),
    ("description", ""), ("description", "   "), ("description", "a" * 501),
    ("description", 7), ("description", " \t"),
])
def test_SPEC_001_AC3_invalid_fields(field, value):
    assert validate_expense_body({**GOOD, field: value})[0] == field


@pytest.mark.parametrize("field", ["currency", "category", "description"])
def test_SPEC_001_AC3_missing_field(field):
    body = dict(GOOD)
    del body[field]
    assert validate_expense_body(body)[0] == field


def test_SPEC_001_AC3_description_limits_in_code_points():
    assert validate_expense_body({**GOOD, "description": "a" * 500}) is None
    assert validate_expense_body({**GOOD, "description": "é" * 500}) is None
    assert validate_expense_body({**GOOD, "description": "😀" * 500}) is None
    assert validate_expense_body({**GOOD, "description": "😀" * 501})[0] == "description"


def test_SPEC_001_AC3_first_invalid_field_reported():
    body = {"amount": "1", "currency": "x", "category": "x", "description": ""}
    assert validate_expense_body(body)[0] == "amount"
    body["amount"] = "1.00"
    assert validate_expense_body(body)[0] == "currency"
    body["currency"] = "USD"
    assert validate_expense_body(body)[0] == "category"
    body["category"] = "meals"
    assert validate_expense_body(body)[0] == "description"


@pytest.mark.parametrize("body", [[], "text", 5, None])
def test_SPEC_001_AC3_non_object_body(body):
    assert validate_expense_body(body)[0] is None


def test_SPEC_001_AC3_unknown_fields_ignored():
    assert validate_expense_body({**GOOD, "extra": 1}) is None
