from probe import call
s, e = call('POST', '/expenses', 'u-emp-01', {'amount': '999999999.99', 'currency': 'USD', 'category': 'other', 'description': 'chain'})
print(s, e)
i = e['id']
cur = e['current_approver_id']
while cur:
    s, r = call('POST', f'/expenses/{i}/approve', cur)
    print(cur, s, r)
    if s != 200 or r['status'] != 'pending':
        break
    cur = r['current_approver_id']
print(call('GET', f'/expenses/{i}/audit', 'u-emp-01'))
