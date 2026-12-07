import sys
sys.path.insert(0, "tests/adversarial")
from test_spec004_adversarial import sub, rq

e = sub("u-vp-ops", "1000.00")
c = e["current_approver_id"]
print("vp-ops manager:", c)
print(rq("POST", "/expenses/%d/approve" % e["id"], c))
e = sub("u-vp-ops", "30000.00")
c = e["current_approver_id"]
print(rq("POST", "/expenses/%d/approve" % e["id"], c))
