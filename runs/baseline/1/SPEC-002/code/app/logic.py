import re
from decimal import Decimal, ROUND_HALF_UP

MONEY_RE = re.compile(r"(0|[1-9][0-9]{0,8})\.[0-9]{2}")
CURRENCIES = ("USD", "EUR", "GBP", "INR")
CATEGORIES = ("travel", "meals", "lodging", "supplies", "software", "other")


class ValidationError(Exception):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field
        self.message = message


def is_money(v):
    return isinstance(v, str) and MONEY_RE.fullmatch(v) is not None


def usd_display(amount, rate):
    exact = Decimal(amount) * Decimal(rate)
    return str(exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def validate_expense(body):
    if not isinstance(body, dict):
        raise ValidationError(None, "body must be a JSON object")
    a = body.get("amount")
    if not is_money(a) or Decimal(a) <= 0:
        raise ValidationError("amount", "amount must be a money string with two decimals, greater than zero")
    c = body.get("currency")
    if not isinstance(c, str) or c not in CURRENCIES:
        raise ValidationError("currency", "unsupported currency")
    cat = body.get("category")
    if not isinstance(cat, str) or cat not in CATEGORIES:
        raise ValidationError("category", "invalid category")
    d = body.get("description")
    if not isinstance(d, str) or not (1 <= len(d) <= 500) or d.isspace():
        raise ValidationError("description", "description must be 1-500 characters, not blank")
    try:
        d.encode("utf-8")
    except UnicodeEncodeError:
        raise ValidationError("description", "description is not valid text")
    return a, c, cat, d


def validate_reason(body):
    if not isinstance(body, dict):
        raise ValidationError(None, "body must be a JSON object")
    r = body.get("reason")
    if not isinstance(r, str) or not (1 <= len(r) <= 500) or r.isspace():
        raise ValidationError("reason", "reason must be 1-500 characters, not blank")
    try:
        r.encode("utf-8")
    except UnicodeEncodeError:
        raise ValidationError("reason", "reason is not valid text")
    return r
