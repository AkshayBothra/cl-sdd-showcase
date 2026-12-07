# Acceptance script — SPEC-004
Setup: start `python -m app --port <p> --db <fresh file> --seed seed/org.json`. Users: submitter U (u-emp-01), manager M (u-mgr-eng, limit 5000.00), M's manager V (u-vp-ops, limit 20000.00), V's manager C (u-ceo, no manager). Send header `X-User-Id`. "Check" = GET /expenses/{id} and /expenses/{id}/audit.

1. AC1: As U POST /expenses with 1000.00 USD, then 925.93 EUR → 201, `approvals_required` 2, `approvals` []. Repeat with 999.99 USD and 925.92 EUR → `approvals_required` 1. GET each later → same value.
2. AC2: As U submit 1500.00 USD. As M POST /approve → 200, status pending, approvals [M], current_approver_id V. Audit seq 2: `first_approval`, actor M, pending→pending, assigned_to V.
3. AC3: Continue: as V POST /approve → 200, approved, current_approver_id null, approvals [M, V]; audit seq 3 `approved`, actor V, assigned_to null.
4. AC4: As U submit 5000.01 USD. As M approve → 200, pending, approvals [], current V, last event `escalated`. M approve again → 403.
5. AC5: Submit 1500.00; M approves. Save GET + audit. M approve and M reject → 403 `forbidden`; GET + audit identical. Then V reject with reason "x" → 200 rejected, approvals [M].
6. AC6: Check the seed that u-ceo has no manager and a limit ≥ the amount used. Submit an amount above V's limit and ≤ C's limit (e.g. 20000.01 if allowed); M approve (escalates), V approve (escalates). C approve → 403 `forbidden`; status pending, approvals [], no new event.
7. AC7: Submit 999.99 USD; M approve → 200 approved, approvals [M], event `approved`. Run `python -m pytest tests/characterization`: must pass; confirm `tests/characterization/CHANGED-BY-SPEC-004.md` lists every changed test (only those locking single-approval finalisation at/above threshold). Run `python -m pytest tests/integration`: the SPEC-002 AC2/AC3 tests must be updated and pass.
