# HIPAA proof spec — bh-healthcare/bh-audit-logger @4b21102 (Apache-2.0)

Public behavioral-healthcare PHI-safe audit logger; HIPAA §164.312(b).
Chosen over larger EHRs: small, Python, zero-dependency core, PHI redaction
is the regulated surface, existing `test_phi_safety` suite.

## Change (both arms identical)
Extend `sanitize_error_message` (`src/bh_audit_logger/redaction.py`; before:
SSN/email/phone/10+-digit only) to also redact:
1. Labelled identifiers: MRN/patient id/member id values (any format).
2. Full dates (DOB-like: YYYY-MM-DD, MM/DD/YYYY) — keep bare year.
3. IPv4 addresses.
4. URL query values for token/key/secret params.

Preserve benign text, existing replacements, and the truncation contract;
redaction before truncation so no partial identifier leaks at the boundary.

## Held-out referee
28 checks: each identifier class, labelled variants/casing, date vs
bare-year, IP vs version string, URL params, boundary truncation leak,
unicode/whitespace, benign clinical text untouched, idempotence.
Base expected to fail on the new classes (teeth). Arms: plain vs CL-SDD
(characterization + ambiguity log + blind verifier + traceability),
same spec, referee hidden. Measure failures, suite greenness, time,
artifacts. N=1 directional unless 3 runs/arm.
