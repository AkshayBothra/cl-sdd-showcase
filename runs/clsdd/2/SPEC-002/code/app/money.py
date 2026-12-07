"""Money parsing, validation and USD conversion (contracts/api.md section 6)."""
import re
from decimal import Decimal, ROUND_HALF_UP

MONEY_RE = re.compile(r"(0|[1-9][0-9]{0,8})\.[0-9]{2}")
CURRENCIES = ("USD", "EUR", "GBP", "INR")
CATEGORIES = ("travel", "meals", "lodging", "supplies", "software", "other")


def is_money_string(value) -> bool:
    return isinstance(value, str) and MONEY_RE.fullmatch(value) is not None


def is_positive_money(value) -> bool:
    return is_money_string(value) and Decimal(value) > 0


def amount_usd(amount: str, rate: str) -> str:
    """Exact product, rounded ROUND_HALF_UP to two places, formatted as money."""
    exact = Decimal(amount) * Decimal(rate)
    return format(exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")
