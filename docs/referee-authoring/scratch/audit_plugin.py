import collections


def pytest_collection_finish(session):
    cov = collections.defaultdict(set)
    problems = []
    sup = collections.Counter()
    for it in session.items:
        specs = [m.args for m in it.iter_markers("spec")]
        acs = [m.args for m in it.iter_markers("ac")]
        if len(specs) != 1 or len(specs[0]) != 1:
            problems.append(("spec", it.nodeid, specs))
        if not acs or any(len(a) != 1 for a in acs):
            problems.append(("ac", it.nodeid, acs))
        if not (it.function.__doc__ or "").strip():
            problems.append(("doc", it.nodeid))
        for a in acs:
            cov[specs[0][0]].add(a[0])
        for m in it.iter_markers("superseded_by"):
            sup[(specs[0][0], m.args[0])] += 1
    print("\nPROBLEMS", problems[:10], len(problems))
    for k in sorted(cov):
        print(k, sorted(cov[k]))
    print("SUPERSEDED", dict(sup))
