# SPEC-003 deviations list

None found

## Not characterized

- The seed field `two_level_threshold_usd` is not part of any contract document and has no
  observable effect today; the suite only asserts (in `test_SPEC_003_AC3_single_approval_finalises_any_amount`)
  that a single within-limit approval finalises amounts above 1000 USD.

The characterization tests live in `tests/integration/test_spec003_characterization.py`
(location chosen by the build instruction; Appendix B names `tests/characterization/`).
