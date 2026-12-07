import urllib.request as u, json, os
B = os.environ.get("CL_SDD_BASE_URL") or "http://127.0.0.1:52403"
def req(m, p, who, body=None):
    r = u.Request(B + p, data=None if body is None else json.dumps(body).encode(), headers={"X-User-Id": who}, method=m)
    try:
        x = u.urlopen(r); return x.status, json.loads(x.read())
    except u.HTTPError as e:
        return e.code, json.loads(e.read())
if __name__ == "__main__":
    for who in ["u-emp-01", "u-emp-05", "u-mgr-eng", "u-mgr-fin", "u-vp-ops"]:
        print(who, req("POST", "/expenses", who, {"amount": "1000.00", "currency": "USD", "category": "travel", "description": "x"}))
