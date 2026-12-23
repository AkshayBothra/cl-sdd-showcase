# CL-SDD HIPAA Proof — bh-healthcare/bh-audit-logger

Date: 2026-12-23. Repo: [bh-healthcare/bh-audit-logger](https://github.com/bh-healthcare/bh-audit-logger) @ `4b21102`, Apache-2.0 — a public PHI-safe audit logger for behavioral healthcare (HIPAA §164.312(b) audit controls). Chosen over larger EHRs: small, Python, zero-dependency core, and PHI redaction is the regulated surface, with an existing `test_phi_safety` suite.

## Design
Same spec both arms ([spec](hipaa-pilot-spec.md)): extend `sanitize_error_message` (`src/bh_audit_logger/redaction.py`; before: SSN/email/phone/10+-digit only) to also redact labelled MRN/patient/member IDs, full dates (keep bare year), IPv4 addresses, and URL `token`/`key`/`secret` query values — preserving benign text, existing replacements, and the truncation contract, with redaction before truncation so no partial identifier leaks at the boundary.

Arms ran in isolated copies (plain vs CL-SDD: characterization + ambiguity log + blind verifier + traceability), same spec, held-out referee (28 checks) hidden from both. N=1 per arm — directional only.

## Results
| Measure | Plain | CL-SDD |
|---|---|---|
| Held-out referee (28 checks) | 27/28 | **28/28** |
| Existing suite | 268 passed, 20 skipped | 268 passed, 20 skipped |
| `test_phi_safety` + `test_public_api` | 29 passed, 2 skipped | 29 passed, 2 skipped |
| Time | ~1–2 min | ~3 min (~2×) |
| Code | `redaction.py` 103→257 lines, no process artifacts | 103→282 lines + 148-line notes (characterization, ambiguity log, traceability), 95/95 self-derived checks |

Referee teeth: the unmodified base scored 10/28 (18 failures, all in the new identifier classes). Suite note: 7 test files excluded in both arms (optional deps moto/typer/boto3/jsonschema not installed).

Plain's sole failure was idempotence: re-sanitizing its own output double-wraps — `MRN: [REDACTED-ID]` → `MRN: [[REDACTED-ID]]`. Cosmetic-grade; no PHI leaked in either arm. The CL-SDD arm caught it via its ambiguity log (item A1–A9 set) before the referee ran.

## Verdict
First non-tie across the CL-SDD pilots, but the margin is 1/28 and cosmetic. Consistent with the showcase null result and the Commons Lang legacy pilots: CL-SDD buys auditability and edge-case discipline at ~2× time on a regulated change, not dramatic defect reduction. N=1 — 3 runs/arm needed before claiming a defect rate.
