# Restart-persistence check (owner decision C2)

At every referee stage, meaning after each spec delivery in both arms, the harness runs one extra
scored test besides the frozen referee suite. The code is in `harness/restart.py`, and it is run by
`harness/analyze.py: run_referee_all`.

## What it checks

`contracts/api.md` §1 says of `--db`: "If it exists, its data is kept: expenses and their history
survive a restart with the same `--db`." The check uses only that contract and the start command
it documents, `python -m app --port <p> --db <path> --seed seed/org.json`, run from a fresh copy of
the snapshot's `app/` with the skeleton seed.

1. Start the delivered app on a fresh DB and wait for `GET /health`.
2. `POST /expenses` with `X-User-Id` set to a seeded employee. The first seeded user who manages
   nobody and whose manager's `approval_limit_usd` covers the amount is chosen, which with the
   current seed is `u-emp-01`. The body is `{"amount": "10.00", "currency": "USD", "category":
   "supplies", "description": "restart persistence check"}`, and the check expects `201` with an
   integer `id`.
3. From stage SPEC-002 on, `POST /expenses/{id}/approve` as the submitter's manager
   (`u-mgr-eng`) must give `200` with `status` `"approved"`. This follows SPEC-002 delta D6. The
   amount is 10.00 USD, below SPEC-004's two-approval threshold, so one approval is final at
   SPEC-004 too.
4. `GET /expenses/{id}` as the submitter. The status is `pending` at SPEC-001 and `approved` later.
5. Stop the app (process tree killed, port free). The `--db` file did not exist before the
   first start, so it must now exist and be non-empty. If it does not, the outcome is `fail`
   ("app did not use --db"). Then restart the app on the **same** DB.
6. `GET /expenses/{id}` again. The Expense object must be identical to the one from step 4, so
   the expense and its state both persisted.

Outcomes:
- `pass`.
- `fail`: a step answered differently from the contract, the app did not come back on the same
  DB, the expense was missing after the restart, or the object changed.
- `app-start-failure`: the first start never became healthy.
- `error`: the seed has no usable submitter.

The steps and the app output are in `data/referee-raw/<arm>/<run>/<stage>/restart-persistence.log`.

## How it is scored

The check is one row per stage in `rows.json` and `data/referee.csv`, counted like a SPEC-001
referee test:

| Column | Value |
| :--- | :--- |
| `test_id` | `harness::restart_persistence` |
| `spec` | `SPEC-001` |
| `ac` | `""` (empty) |
| `stage_kind` | as for the referee tests at that stage (`regression` at SPEC-003) |

**Why `ac` is empty.** SPEC-001's acceptance criteria (`specs/SPEC-001/Appendix-C`, AC1–AC7)
have no persistence criterion. Persistence across a restart is stated only in the contract
(`api.md` §1). The row is therefore not attributed to any AC. A non-pass row goes to
`adjudication.csv` and `data/evidence/` like any referee failure.

## Known limits

- **Whole-object equality.** The check compares the whole Expense object before and after the
  restart. A field that legitimately changes on its own, such as a computed value that depends on
  the clock, would read as a failure. No field in the contract does that, so a difference means
  state was lost or altered. It could also flag a field the app adds outside the contract and
  recomputes per process.
- **An app that ignores `--db`.** The check requires the `--db` file to exist and be non-empty after
  the first run. An app that writes the DB file *and* also keeps data elsewhere, such as a second
  file in its cwd, still passes, because the run dir is fresh and the restart reads the same
  directory. The check proves that the data survives a restart with the same `--db` and work dir.
  It does not prove that the data lives only in `--db`.
