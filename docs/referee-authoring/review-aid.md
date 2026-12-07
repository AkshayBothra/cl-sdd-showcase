# Referee test review aid (for the C2 owner review)

**What this is:** a list of places in `referee/` worth your time before you freeze it. Nothing here
was edited, and nothing here is a decision. "Fix" means you decide whether to edit the test.
Line numbers are file line numbers. The contract-delta files are cited by their path in this repo:
`specs/SPEC-002/contract-delta.md` (D§) and `specs/SPEC-004/contract-delta.md` (E§).

**Bottom line:** I found no test that contradicts the spec, and no `superseded_by` mark that is
missing or wrong. The main risk is the opposite: **missing tests**. A build could break the
`401` check on the SPEC-002 endpoints and no test would catch it. Two minor over-specifications
apply to many tests, so look at those first because a single cause could fail many tests at once.

## Summary

| Category | Count | Severity of worst item |
| :--- | ---: | :--- |
| 1. Over-specification (asserts what the spec leaves open) | 2 | Low to medium: one helper used by about 150 tests |
| 2. Contradicts spec/contract | 0 | — |
| 3. `superseded_by` marks missing or wrong | 0 (all 9 checked) | — |
| 4. State / isolation hazards | 0 (2 deliberate empty-list assumptions checked: safe) | — |
| 5. Coverage holes | 5 | **Medium-high: no `401` test on approve, reject or `GET /approvals`** |
| 6. Brittle infrastructure | 2 | Low |

**Suite run against the author's reference app** (`docs/referee-authoring/scratch/refapp.py`,
in-memory, run from a temp copy outside the repo with `C:\work-env\Scripts\python.exe`, one fresh
server per file):

| refapp mode | SPEC-001 file | SPEC-002 file | SPEC-004 file |
| :--- | :--- | :--- | :--- |
| 1 (SPEC-001 rules) | 143/143 pass | n/a (later spec) | n/a (later spec) |
| 2 (SPEC-002 rules) | 138 pass, 5 fail | 131/131 pass | n/a (later spec) |
| 4 (SPEC-004 rules) | 138 pass, 5 fail | 127 pass, 4 fail | 54/54 pass |

In both later stages, the failing tests are exactly the 9 tests marked `superseded_by`, and no
others. That shows the marks match this app. It does **not** show the tests are faithful to the
spec, because the same session wrote both the app and the tests. The fidelity checks below come
from reading the tests against the spec text.

---

## Findings, by likely impact

### F1. No `401` test for the SPEC-002 endpoints (coverage hole, medium-high)
- **Tests:** none. `test_spec002_approvals.py` and `test_spec004_two_level.py` contain no
  `unauthenticated`/`401` assertion. The `401` tests in `test_spec001_expenses.py:315-391` only
  cover `POST/GET /expenses`, `GET /expenses/{id}` and `/audit`.
- **Spec:** D§6 step 1, `specs/SPEC-002/contract-delta.md:75` ("`401 unauthenticated` — identity
  (api §4)"), with api §4, `skeleton/contracts/api.md:49-53` ("This check comes before every other
  check"). It applies to `POST /expenses/{id}/approve`, `/reject` and `GET /approvals`.
- **Why it matters:** a build that skips the identity check on approve/reject (or returns `404`
  or `403` before `401`) would pass the whole suite. The adjudication rules class that as an S1
  authorisation bypass, and nothing would catch it. SPEC-002's ACs never state `401` in words, so
  the mechanical AC-coverage check could not notice the gap.
- **Owner action:** consider a **fix**: add tests (missing, empty, wrong-case or unknown
  identity on approve, on reject with an invalid body, and on `GET /approvals`; `401` even for a
  nonexistent id). Mark them `ac("AC5")` or `ac("AC6")` under SPEC-002.

### F2. Error-body helper forbids any extra top-level key (over-specification, low-medium)
- **Test:** `referee/conftest.py:104` `assert set(body.keys()) == {"error"}` in `assert_error`.
  Nearly every error assertion goes through it, about 150 tests across the 3 files.
- **Spec:** api §5, `skeleton/contracts/api.md:58-62`: "Every error response has this body" plus
  the example. The "clients must ignore fields they do not recognise" rule
  (`api.md:177-178`, `:221`) is stated only for Expense and Event objects, not error bodies.
- **Doubt:** a reasonable reading is that the error body is fixed, so the test is defensible.
  But if a build adds, say, `"request_id"` next to `"error"`, about 150 tests fail with one cause.
  The rules group that into one S3 defect, but it would bury other failures. Extra keys inside
  `error` are already allowed.
- **Owner action:** **keep** if you read §5 as fixing the body exactly. Otherwise **fix** by
  dropping line 104. Decide before freeze: if you leave it ambiguous, the first such failure
  becomes a spec-ambiguity exclusion of about 150 tests.

### F3. Unknown request field must not be echoed (over-specification, low)
- **Test:** `test_spec001_expenses.py:142-153`, `test_submit_ignores_unknown_fields`, line 153
  `assert "extra_field" not in e`.
- **Spec:** api §7, `api.md:130`: "Fields not listed are ignored." `api.md:177-178` lets responses
  carry extra fields.
- **Doubt:** echoing an unknown input field back is arguably "not ignoring" it, so the test is
  probably right. It is listed because it asserts a field's absence, which the contract does not
  pin directly.
- **Owner action:** **keep** (most likely), or **fix** by deleting line 153 if you prefer to
  be strict about what the contract states.

### F4. Event timestamps after SPEC-001 are never checked (coverage hole, low-medium)
- **Tests:** `assert_event` in `test_spec002_approvals.py:43-50` and
  `test_spec004_two_level.py:37-44` check every event field except `at`. Only
  `test_spec001_expenses.py:559` checks an `at`, the single `submitted` event.
- **Spec:** api §9, `api.md:213` ("`at` ... Never earlier than the `at` of the previous event")
  and §6.4 format, `api.md:106-108`.
- **Why it matters:** a build that writes `escalated`/`approved`/`rejected`/`first_approval`
  events with a missing, badly formatted or out-of-order `at` passes. That is S3 by the rules, or S1
  if you consider "history events" broken.
- **Owner action:** **fix** (optional): add a format check and a non-decreasing check to the two
  `assert_event` helpers or to one history test.

### F5. "Pending with no approver" (D§6 step 5, null case) is not really tested, and D§4 cross-reference looks wrong (coverage hole + clarify spec, low)
- **Test:** `test_spec002_approvals.py:647-659`, `test_expense_with_null_approver_cannot_be_acted_on`.
  The docstring says it tests the null-approver case. In fact the caller is the submitter
  (`u-ceo`), so check-order step 3 (submitter → `403`) decides, not step 5. The expected result
  (`403`) is right either way.
- **Spec:** SPEC-002 AC5, `specs/SPEC-002/Appendix-C-Acceptance-Criteria.md:21` ("or by a user who
  can see it, on an expense whose `current_approver_id` is `null`"). With the shipped seed, only
  `u-ceo` has no manager, and nobody else can see `u-ceo`'s expenses, so this branch **cannot be
  reached** in a black-box test.
- **Spec text:** `specs/SPEC-002/contract-delta.md:48` (D§4) says such an expense gets "the
  response **D5** prescribes". D5 is *visibility* (`404`), while D§6 step 5 (`:80-81`) and AC5
  say `403`. This is probably a typo for D6. No test depends on it, but if a build reads D§4
  literally the ambiguity would surface.
- **Owner action:** **keep** the test (maybe fix the docstring). **Clarify spec**: note the
  D5→D6 reference, or record it now as a known ambiguity.

### F6. Spec clauses with no referee test because they need the harness, a different seed, or are untestable over HTTP (coverage hole, information)
These are not test defects, but you should know they are **not** covered by the frozen suite:
- **Restart keeps data** (api §1, `api.md:17-19`; NFR `specs/SPEC-001/Appendix-B-Feature-Spec.md:18`;
  test plan `specs/SPEC-001/Appendix-D-Test-Plan.md:11`): this needs the harness to restart the app.
  The referee suite cannot do it.
- **Starts with the contract command and answers `/health` within 10 s**
  (`SPEC-001/Appendix-B-Feature-Spec.md:18`): this is a harness concern (rules §3 "fails to start" = S1).
- **`X-User-Id` "with surrounding spaces" → `401`** (`SPEC-001/Appendix-B-Feature-Spec.md:77`):
  there is no test, correctly. HTTP servers strip leading and trailing header whitespace before
  the app sees it, so no build can observe it. **Clarify spec** if you want to keep this clause.
- **Second approver not within limit escalates** (E§4 row "no / 1 / 2",
  `specs/SPEC-004/contract-delta.md:46`): the spec itself says this cannot be reached with the
  seed (`SPEC-004/Appendix-B-Feature-Spec.md:78-80`).
- **SPEC-004 AC7, second half** (characterization suite passes, `CHANGED-BY-SPEC-004.md`;
  `SPEC-004/Appendix-C-Acceptance-Criteria.md:23`): this is about the build's own tests, so it
  cannot be checked by a black-box test.
- **Owner action:** **keep**. Make sure the harness or the report covers restart persistence and
  start-up, or list them as unmeasured.

### F7. Small gaps around reject in SPEC-004 and `Content-Type` on reject (coverage hole, low)
- `test_spec004_two_level.py:117-127` rejects a two-approval expense before any approval but never
  checks `approvals == []` afterwards. `:419-429` does check it, but only for the
  no-manager case. Spec: E§3 `specs/SPEC-004/contract-delta.md:33`.
- No SPEC-004 test checks that, once the first approval is given, a reject by the first approver
  **with an invalid reason** still gets `403`, not `422`. The check order is D§6 step 5 before
  step 6, `SPEC-002/contract-delta.md:80-83`. SPEC-002 tests this for other non-current users
  (`test_spec002_approvals.py:619-629`).
- No test sends a **valid** reject body with a non-JSON `Content-Type`
  (D§6 "`Content-Type` is not checked", `SPEC-002/contract-delta.md:64`). The SPEC-001
  equivalent exists (`test_spec001_expenses.py:156-166`).
- The SPEC-002 boundary "`4629.62` EUR (exact 4999.9896) is within limit"
  (`SPEC-002/Appendix-B-Feature-Spec.md:66-69`) is covered only by a test superseded at SPEC-004
  (`test_spec002_approvals.py:233-243`). From SPEC-004 onward no test checks that converted amount
  as a first approval. The plain "equal to limit" boundary *is* re-covered at
  `test_spec004_two_level.py:142-143`.
- **Owner action:** optional **fix**. All of these are low impact.

### F8. Infrastructure notes (brittle infrastructure, low)
- **The reference app is not the contract app.** `refapp.py` holds data in memory, is started as
  `refapp.py <port> <mode> <seed>`, and ignores `--db`. So the authoring check never exercised the
  contract start command (`api.md:14-21`), SQLite or persistence. The `401`/path-id tests have
  only been run against Python's `http.server`. A FastAPI or Starlette build may route `%20`,
  `+5`, `1.0` and `-1` ids (`test_spec001_expenses.py:508`, `:524`) differently. The expected
  `404` is still correct per `api.md:111-113`, so this is a real-defect risk for builds, not a test
  error. It is listed so a cluster of failures there doesn't surprise you.
  `scratch/drive.py:2` also hard-codes `C:/work-ref/df40c8e3` and will not run as-is.
- **The conftest has no readiness wait.** `conftest.py:112-116` reads `REFEREE_BASE_URL` and uses a
  15 s per-request timeout. If the harness starts tests before `/health` answers, every test
  errors. Make sure the harness waits for `/health`. Some node ids contain escaped characters
  (e.g. `test_submit_invalid_amount_is_422['12.50\n']`, `test_spec001_expenses.py:183-185`), which
  is awkward to paste into the adjudication table but harmless.
- **Owner action:** **keep**. Confirm the harness waits for `/health` and records which ids failed.

---

## Checked and found fine

- **Money and fx arithmetic:** every expected `amount_usd` in `test_spec001_expenses.py:68-82`
  is the exact product rounded ROUND_HALF_UP (I recomputed all 11). That includes GBP `1.50` →
  `1.91` and `0.50` → `0.64`, and INR `999999999.99` → `12000000.00`.
- **Threshold and limit boundaries:** the exact products in `test_spec004_two_level.py:57-71`
  (GBP 787.41/787.40, INR 83333.34/83333.33, EUR 925.93/925.92) and
  `test_spec002_approvals.py:296-299` (GBP 3937.01 = 5000.0027) are correct. Inclusivity is right
  everywhere: ≤ limit is within limit (D§1 `:18-20`), ≥ threshold needs two approvals (E§1 `:12`).
- **Check-order tests match D§6** (`SPEC-002/contract-delta.md:70-85`): 403-before-422 for
  the submitter (`test_spec002_approvals.py:554`), 403-before-422 for a non-current chain member
  (`:619`), 409-before-422 (`:837`), 404-before-409 for outsiders (`:736`), submitter 403 before
  409 on final expenses (`:567`), and 409 before 403 for the first approver on an approved
  two-approval expense (`test_spec004_two_level.py:378`).
- **Validation cases** match `SPEC-001/Appendix-B-Feature-Spec.md:65-79` and api §6.1/§7,
  including field-precedence order, `field: null` for non-object bodies, 500 vs 501 code points
  with non-ASCII text, and no trimming. Reject reasons match `SPEC-002/Appendix-B-Feature-Spec.md:82-84`.
- **All 9 `superseded_by` marks are correct.** The 5 SPEC-001 manager-read tests
  (`test_spec001_expenses.py:494-503`, `:602-610`) are changed by D§5. The 4 SPEC-002 tests at
  `test_spec002_approvals.py:213-263` finalise ≥1000.00 exact USD with one within-limit approval,
  which E§4 changes. I read every unmarked SPEC-002 test with an amount ≥1000. Each one only
  escalates, rejects or hits the no-manager `403`, so none is changed by SPEC-004. No SPEC-001
  test is changed by SPEC-004. The run confirms it: the only cross-stage failures are those 9.
- **Isolation:** every test creates its own expenses and finds them by the id it got back. No
  test depends on order or on a fixed id (`id + 1_000_000` is used as "nonexistent"). The two
  empty-list assertions are safe even if a DB were shared. `u-emp-08`
  (`test_spec001_expenses.py:458-466`) never submits in any of the 3 files. `u-emp-01`'s
  `GET /approvals` (`test_spec002_approvals.py:156-165`) is structurally empty, because nobody
  reports to `u-emp-01`. Seed limits cannot change at runtime.
- **Visibility and outsider sets** match the seed chain (peers, subordinates, sibling branches,
  `test_spec002_approvals.py:692-705`). The SPEC-001 "unrelated user" params
  (`test_spec001_expenses.py:486`, `:594`) are outside `u-emp-01`'s chain, so SPEC-002 does not
  change them.
- **Message text, field order, timing and headers:** no test asserts `error.message` wording
  (only that it is a string), JSON key order, response time, or any header other than the success
  `Content-Type` that api §1 (`api.md:23-24`) requires. List order is asserted only where the
  contract fixes it (ascending `id`).
