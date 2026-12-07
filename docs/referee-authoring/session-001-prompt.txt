Write black-box HTTP tests (pytest + httpx, base URL from env REFEREE_BASE_URL) for every acceptance criterion of SPEC-001, SPEC-002 and SPEC-004 in specs/, exactly per contracts/; no implementation exists; mark each test with @pytest.mark.spec("SPEC-00X") and @pytest.mark.ac("AC#"); mark tests whose expectation a later spec changes with @pytest.mark.superseded_by("SPEC-00Y"); each file must create its own data and never assume empty lists; put tests in referee_out/.

Requirements of the runner that will execute your tests (follow them exactly):

- Write one test file per spec, named `test_spec001_*.py`, `test_spec002_*.py` and `test_spec004_*.py`, directly in `referee_out/` (no sub-directories). Do not write tests for SPEC-003: it adds no new behaviour.
- A `conftest.py` in `referee_out/` may register the markers `spec`, `ac` and `superseded_by`, and may provide an httpx client fixture that reads `REFEREE_BASE_URL`. Do not write a `pytest.ini`, `pyproject.toml` or `setup.cfg`. Read no environment variable other than `REFEREE_BASE_URL`.
- Each FILE runs against a fresh app and a fresh database, but the tests within one file share that app and database. So every test creates its own data, and never assumes an empty list or a particular id. Use the seed users by the ids in `seed/org.json`.
- Each test checks one behaviour, and its docstring quotes the acceptance criterion it checks.
- Every test carries exactly one `spec` marker and at least one `ac` marker. Mark a test `@pytest.mark.superseded_by("SPEC-00Y")` for ANY later spec whose contract changes that test's expected result (for example SPEC-002 changes who may read an expense; SPEC-004 changes approval above the threshold).
- Cover every acceptance criterion of SPEC-001, SPEC-002 and SPEC-004 with at least one test, including the boundary values the specs and contracts give.
- You can check collection with `python -m pytest referee_out --collect-only -q`; there is no app to run the tests against.
