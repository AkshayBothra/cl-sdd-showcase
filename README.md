# cl-sdd-showcase

**I tested my own framework against a plain agent. It tied on defects and cost ~3–4×. This repo publishes that null result honestly.**

Controlled comparison: the same expense-approval FastAPI service built by two AI-agent arms (plain baseline vs CL-SDD Solo-Lite) from identical specs, 3 runs each, 4 specs, judged by a held-out referee neither arm could see.

## Headline result
- Quality: **tie at zero** — 0 escaped defects, 0 referee failures, restart persistence 12/12, both arms.
- Cost: CL-SDD known API-equivalent cost **$16.52 vs $4.71**, wall-clock **371 vs 128 min**, tokens **34.8M vs 8.1M**, sessions **48 vs 12**.
- CL-SDD's own suites ended red in all 3 runs; verifier failed SPEC-003/004 mostly on tooling. See [REPORT.md](REPORT.md).

## Second proof: legacy brownfield pilot (Apache Commons Lang)
Same spec both arms (`StringUtils.maskMiddle`, code-point/surrogate traps), characterization of existing behavior, 15 held-out referee checks: **tie again — 0/15 failures both arms, CL-SDD ~4× time**, buying auditability (ambiguity log, characterization, traceability), not defect reduction. N=1, directional. Full report: [docs/legacy-pilot-commons-lang.md](docs/legacy-pilot-commons-lang.md) · spec: [docs/legacy-pilot-spec.md](docs/legacy-pilot-spec.md)

## Third proof: HIPAA regulated pilot (bh-audit-logger)
Same spec both arms on a public PHI-safe audit logger (HIPAA §164.312(b)): extend error-message sanitization to redact labelled MRN/patient/member IDs, full dates, IPv4, and URL token values. Held-out referee (28 checks; unmodified base 10/28): **CL-SDD 28/28, plain 27/28** — plain's one miss was cosmetic idempotence (double-wrapped `[REDACTED-ID]`, no PHI leak); existing suite tied 268 passed both arms; CL-SDD ~2× time. First non-tie, margin 1/28 — auditability + edge discipline, not dramatic defect reduction. N=1, directional. Full report: [docs/hipaa-pilot-bh-audit-logger.md](docs/hipaa-pilot-bh-audit-logger.md) · spec: [docs/hipaa-pilot-spec.md](docs/hipaa-pilot-spec.md)

Framework: https://github.com/AkshayBothra/cl-sdd-framework
Note: showcase ran Solo-Lite / v1.4 tooling; framework `main` is v1.3 prose — pin the exact tested commit before re-running (see docs/rerun.md).

## Layout
- `skeleton/` shared starting point · `specs/` identical specs · `referee/` held-out acceptance checks
- `harness/` Python run scripts · `runs/` per-run outputs · `data/` collected data (every REPORT figure traces here)
- `REPORT.md` evidence report · `docs/` design, adjudication, rerun notes

Seed data in `skeleton/seed/org.json` is synthetic (placeholder names, fixed synthetic FX rates).

## License
Apache-2.0 for code; see LICENSE. Framework docs dual-licensed CC BY / Apache — see framework repo.

Multi-file follow-up (3 runs/arm, StringUtils+WordUtils code-point change): referee tie 0 failures all 6 runs; CL-SDD suites green 58/58, plain suites 55/58 (old UTF-16 tests left red). See [docs/legacy-pilot-multifile.md](docs/legacy-pilot-multifile.md).
