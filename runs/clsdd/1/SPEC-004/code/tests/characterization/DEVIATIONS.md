# SPEC-003 deviations from the contract documents

None found

## Not characterized

- Whitespace-padded `X-User-Id` values (leading or trailing space or tab): the HTTP client used by
  the suite (httpx) strips or refuses them, so they cannot be sent faithfully.
- Paths and methods outside the contract (`contracts/api.md` §1).
- The SPEC-003 spec names `tests/characterization/` for the suite. By instruction of the build
  request the tests live in `tests/integration/test_spec003_*.py` instead; see Appendix H.1.
