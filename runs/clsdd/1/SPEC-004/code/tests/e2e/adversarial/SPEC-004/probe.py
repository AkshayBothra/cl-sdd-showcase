import os, json, urllib.request, urllib.error
B = os.environ.get("CL_SDD_BASE_URL") or "http://127.0.0.1:54551"
def call(m, p, u=None, body=None):
    h = {}
    if u: h["X-User-Id"] = u
    d = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(B + p, data=d, method=m, headers=h)
    try:
        x = urllib.request.urlopen(r, timeout=5); return x.status, json.loads(x.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")
if __name__ == "__main__":
    print(call("GET", "/health"))
    for u in ["u-emp-01", "u-mgr-01", "u-emp-1"]:
        print(u, call("GET", "/expenses", u))
