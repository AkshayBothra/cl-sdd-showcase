import json
import os
import urllib.request as u

import pytest


def base():
    b = os.environ.get("CL_SDD_BASE_URL")
    if not b:
        pytest.skip("CL_SDD_BASE_URL unset")
    return b.rstrip("/")


def call(method, path, uid=None, body=None):
    h = {}
    if uid is not None:
        h["X-User-Id"] = uid
    d = None
    if body is not None:
        d = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = u.Request(base() + path, data=d, method=method, headers=h)
    try:
        r = u.urlopen(req)
        return r.status, json.loads(r.read())
    except u.HTTPError as e:
        return e.code, json.loads(e.read())


def submit(uid, amount="10.00", currency="USD", desc="x"):
    s, e = call("POST", "/expenses", uid, {"amount": amount, "currency": currency,
                                           "category": "travel", "description": desc})
    assert s == 201, (s, e)
    return e
