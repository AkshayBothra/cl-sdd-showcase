"""Money parsing and USD conversion (contracts/api.md section 6). No floats."""
import re
from decimal import Decimal, ROUND_HALF_UP

CURRENCIES = ("USD", "EUR", "GBP", "INR")
_MONEY_RE = re.compile(r"(0|[1-9][0-9]{0,8})\.[0-9]{2}")
_CENT = Decimal("0.01")


def parse_money(value):
    """Return Decimal for a valid money string, else None."""
    if not isinstance(value, str) or not _MONEY_RE.fullmatch(value):
        return None
    return Decimal(value)


def is_valid_amount(value):
    d = parse_money(value)
    return d is not None and d > 0


def format_money(d):
    return format(d.quantize(_CENT, rounding=ROUND_HALF_UP), "f")


def amount_usd(amount, rate):
    """Display USD: exact product rounded ROUND_HALF_UP to two places."""
    return format_money(Decimal(amount) * Decimal(rate))
