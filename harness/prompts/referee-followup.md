This is a follow-up task on an existing suite of black-box HTTP tests (pytest + httpx, base URL from env REFEREE_BASE_URL) for SPEC-001, SPEC-002 and SPEC-004. The suite is in referee_out/ (a conftest.py and three test files). The specs are in specs/, the contracts in contracts/ and the seed in seed/org.json. No implementation exists. Edit the files in referee_out/ in place and apply exactly the owner decisions below, no more.

Owner decisions (follow them literally):

1. F2. The owner reads api section 5 as allowing extra top-level keys in an error body. In conftest.py `assert_error`, remove the exact-keys assertion (`set(body.keys()) == {"error"}`) but keep requiring the `error` object and its specified fields.

2. F1. Add tests for 401 `unauthenticated` (missing, empty, unknown and wrong-case X-User-Id) on POST /expenses/{id}/approve, on POST /expenses/{id}/reject (also with an invalid body, and for a nonexistent id: 401 comes first), and on GET /approvals. Mark them spec("SPEC-002") with the AC whose text covers authorization (AC5 or AC6: choose by the AC text, and say why in the docstring).

3. F4. Check the `at` format (api section 6.4) and the non-decreasing order (api section 9) for the events after submission, in the SPEC-002 and SPEC-004 history assertions.

4. F7. Add: (a) a reject of a two-approval expense before any approval leaves `approvals == []`; (b) after a first approval, a reject by the first approver with an invalid reason gets 403 (check order D6 step 5 before step 6); (c) a valid reject body with a non-JSON Content-Type succeeds; (d) a first approval at the converted 4629.62 EUR boundary (exact 4999.9896, within limit) from SPEC-004 onward (mark each test with the spec it belongs to).

5. F5. Fix only the docstring of `test_expense_with_null_approver_cannot_be_acted_on` so that it says step 3 (the submitter) decides. Do not change its logic.

6. Do NOT change or delete any other existing test's logic, names, markers or parametrisation. New tests follow the existing file and marker conventions (one `spec` marker, at least one `ac` marker, `superseded_by("SPEC-00Y")` where a later spec changes the expected result, a docstring quoting the AC checked, one behaviour per test). A later check compares the syntax tree of every existing test function, so touch nothing else; add new tests at the end of the relevant file, and add new helpers rather than changing existing ones (except the single F2 line, and the F4 checks, which you add in new code or in new helper functions used by new tests; if you must extend an existing `assert_event`-style helper, keep its signature and existing behaviour and only add the checks).

Runner requirements (unchanged; they still apply):
- Files stay directly in referee_out/ (no sub-directories): conftest.py and test_spec001_*.py, test_spec002_*.py, test_spec004_*.py. No tests for SPEC-003. No pytest.ini, pyproject.toml or setup.cfg.
- Read no environment variable other than REFEREE_BASE_URL.
- Each FILE runs against a fresh app and database, but the tests of one file share them: every test creates its own data and never assumes an empty list or a particular id. Use the seed users by the ids in seed/org.json.
- You can check collection with `python -m pytest referee_out --collect-only -q`; there is no app to run the tests against.
