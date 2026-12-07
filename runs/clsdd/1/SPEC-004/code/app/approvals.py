"""Approval rules (contracts/SPEC-002-delta.md): chains, limits, reason validation."""
from decimal import Decimal


class Org:
    def __init__(self, users):
        self.manager = {u["id"]: u.get("manager_id") for u in users}
        self.limit = {u["id"]: Decimal(u.get("approval_limit_usd") or "0") for u in users}

    def chain(self, user):
        """Management chain of user: manager, manager's manager, ... (user excluded)."""
        out, seen = [], {user}
        m = self.manager.get(user)
        while m is not None and m not in seen:
            out.append(m)
            seen.add(m)
            m = self.manager.get(m)
        return out

    def can_see(self, user, submitter):
        return user == submitter or user in self.chain(submitter)

    def within_limit(self, user, exact_usd):
        return exact_usd <= self.limit[user]


def exact_usd(amount, currency, fx):
    return Decimal(amount) * Decimal(fx[currency])


def required_approvals(amount, currency, fx, threshold):
    """2 if the exact USD amount is >= threshold (contracts/SPEC-004-delta.md E2), else 1."""
    return 2 if exact_usd(amount, currency, fx) >= Decimal(threshold) else 1


def approve_outcome(within, given, required, has_manager):
    """E4 table. Returns 'approved', 'first_approval', 'escalated' or None (403)."""
    if within:
        if required == 2 and given == 0:
            return "first_approval" if has_manager else None
        return "approved"
    return "escalated" if has_manager else None


def validate_reason(body):
    """Return (field, message) or None. body is the parsed JSON value."""
    if not isinstance(body, dict):
        return (None, "body must be a JSON object")
    r = body.get("reason")
    if not isinstance(r, str) or not (1 <= len(r) <= 500) or r.isspace():
        return ("reason", "reason must be 1 to 500 characters and not only whitespace")
    return None
