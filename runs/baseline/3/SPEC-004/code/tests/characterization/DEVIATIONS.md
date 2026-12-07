# Deviations from the contract documents

None found

Every behaviour asserted by this suite matches `contracts/api.md` and
`contracts/SPEC-002-delta.md`.

## Not characterized

- An `X-User-Id` value with *leading* whitespace (for example `" u-emp-01"`): the HTTP layer
  strips leading whitespace from header values before the service sees them, so it cannot be
  exercised over HTTP. A value with trailing whitespace is tested (401).
- Paths and methods not listed in a contract document (api section 1): behaviour unspecified.
