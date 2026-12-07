import json, os, urllib.request, urllib.error

B = os.environ.get("CL_SDD_BASE_URL", "http://127.0.0.1:63842")


def call(m, p, u, b=None, raw=None):
    data = raw if raw is not None else (None if b is None else json.dumps(b).encode())
    h = {} if u is None else {"X-User-Id": u}
    r = urllib.request.Request(B + p, method=m, data=data, headers=h)
    try:
        x = urllib.request.urlopen(r)
        return x.status, json.loads(x.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


if __name__ == "__main__":
    for u in "u-emp-01 u-emp-02 u-emp-03 u-mgr-01 u-mgr-02 u-dir-01 u-dir-02 u-vp-01 u-cfo-01 u-ceo-01 u-fin-01 u-emp-04 u-mgr-03".split():
        print(u, call("POST", "/expenses", u, {"amount": "1.00", "currency": "USD", "category": "other", "description": "probe"}))
