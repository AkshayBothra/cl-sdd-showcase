from probe import call
seen = set()
q = ["u-mgr-eng", "u-mgr-fin"]
while q:
    u = q.pop()
    if u in seen:
        continue
    seen.add(u)
    s, b = call("POST", "/expenses", u, {"amount": "1.00", "currency": "USD", "category": "other", "description": "d"})
    print(u, s, b.get("current_approver_id"), b.get("id"))
    if s == 201 and b["current_approver_id"]:
        q.append(b["current_approver_id"])
