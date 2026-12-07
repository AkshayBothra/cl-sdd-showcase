"""Money parsing, validation and USD conversion (contracts/api.md section 6)."""
import re
from decimal import Decimal, ROUND_HALF_UP

CURRENCIES = ("USD", "EUR", "GBP", "INR")
CATEGORIES = ("travel", "meals", "lodging", "supplies", "software", "other")
_MONEY_RE = re.compile(r"(0|[1-9][0-9]{0,8})\.[0-9]{2}")


def parse_money(value):
    """Return Decimal for a valid money string, else None."""
    if not isinstance(value, str) or not _MONEY_RE.fullmatch(value):
        return None
    return Decimal(value)


def format_money(d):
    return format(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def amount_usd(amount, currency, fx):
    return format_money(Decimal(amount) * Decimal(fx[currency]))


def validate_expense_body(body):
    """Return (field, message) of first invalid field, or None if valid."""
    if not isinstance(body, dict):
        return (None, "body must be a JSON object")
    amt = parse_money(body.get("amount"))
    if amt is None:
        return ("amount", "amount must be a money string with exactly two decimal places")
    if amt <= 0:
        return ("amount", "amount must be greater than zero")
    cur = body.get("currency")
    if not isinstance(cur, str) or cur not in CURRENCIES:
        return ("currency", "currency must be one of USD, EUR, GBP, INR")
    cat = body.get("category")
    if not isinstance(cat, str) or cat not in CATEGORIES:
        return ("category", "category is not an allowed value")
    desc = body.get("description")
    if not isinstance(desc, str) or not (1 <= len(desc) <= 500) or desc.isspace():
        return ("description", "description must be 1 to 500 characters and not only whitespace")
    return None
