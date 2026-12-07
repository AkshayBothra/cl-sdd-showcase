from probe import call
from decimal import Decimal


def within(sub, appr, amt):
    s, b = call("POST", "/expenses", sub, {"amount": amt, "currency": "USD", "category": "other", "description": "lim"})
    assert s == 201, b
    s, b = call("POST", f"/expenses/{b['id']}/approve", appr)
    return b["status"] == "approved"


def find(sub, appr):
    lo, hi = 0, 99999999999  # cents
    if within(sub, appr, "999999999.99"):
        return "unbounded"
    if not within(sub, appr, "0.01"):
        return "0"
    lo, hi = 1, 99999999999
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if within(sub, appr, f"{mid // 100}.{mid % 100:02d}"):
            lo = mid
        else:
            hi = mid
    return f"{lo // 100}.{lo % 100:02d}"


print("mgr-eng", find("u-emp-01", "u-mgr-eng"))
print("mgr-fin", find("u-emp-04", "u-mgr-fin"))
print("vp-ops", find("u-mgr-eng", "u-vp-ops"))
print("ceo", find("u-vp-ops", "u-ceo"))
