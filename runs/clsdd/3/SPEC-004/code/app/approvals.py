"""Pure approval rules (contracts/SPEC-002-delta.md D1, D5, D6)."""
from decimal import Decimal


def chain(users, uid):
    """Management chain of uid (manager, manager's manager, ...). uid excluded."""
    out, seen = [], {uid}
    m = users[uid].get("manager_id")
    while m is not None and m not in seen:
        out.append(m)
        seen.add(m)
        m = users[m].get("manager_id")
    return out


def can_see(users, caller, submitter):
    return caller == submitter or caller in chain(users, submitter)


def within_limit(exact_usd, limit):
    return Decimal(exact_usd) <= Decimal(limit)


def exact_usd(amount, rate):
    return Decimal(amount) * Decimal(rate)


def approvals_required(exact, threshold):
    """SPEC-004 E2: 2 if the exact USD amount is >= threshold, else 1."""
    if threshold is None:
        return 1
    return 2 if Decimal(exact) >= Decimal(threshold) else 1
