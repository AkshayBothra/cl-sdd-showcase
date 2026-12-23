# CL-SDD Multi-file Legacy Pilot — Commons Lang, 3 runs/arm

Date 2026-12-23. Base 9f8fbc0. Spec SPEC.md: code-point semantics across
StringUtils.abbreviate/abbreviateMiddle + WordUtils.wrap (2 files, behavioral,
regression risk). 3 plain + 3 CL-SDD runs in parallel isolated copies.

## Referee (held out, referee/Referee.java, 25 checks)
Base fails (wrap emoji lines) — referee has teeth.
All 6 runs: **0 failures** (plain 3/3, CL-SDD 3/3). Tie on defects again.

## Existing suite referee (StringUtilsAbbreviateTest+WordUtilsTest, 58 tests)
Maven could not run: commons-parent:108 unreachable through egress proxy
(ClientProtocolException; curl reaches Central, Maven HTTP client does not).
Same test classes run via JUnit Platform Console + javac (JDK21):
- Plain 1/2/3: **55 pass / 3 fail each** — left old UTF-16 surrogate tests red,
  flagged in report but did not update tests.
- CL-SDD 1/2/3: **58/58 pass each** — characterization/ambiguity process
  surfaced spec-vs-test contradiction and updated only surrogate expectations.

## Time / artifacts
Parallel wall-clock to completion approx: plain ~4-5 min/run, CL-SDD ~5-10 min/run
(contention-shared, directional; token cost not metered in this harness).
CL-SDD each produced characterization, traceability, ambiguity log (7-10 items),
blind-verifier checklist, gates sign-off. Plain produced code + probe harness only.
Offset-unit ambiguity: plain3 kept UTF-16 offset, other 5 used code-point offset;
referee did not discriminate — spec gap, disclosed.

## Verdict
Third tie on escaped defects. Difference this time: **suite greenness** —
CL-SDD arms shipped a green suite, plain arms shipped red-by-design tests.
That is process/audit value, not defect reduction. Still no evidence CL-SDD
reduces defects where plain agent saturates; value case remains regulated/
audit/high-risk change. Maven-full-suite referee remains unrun (proxy), rerun
where Central reachable: mvn -Dtest=StringUtilsAbbreviateTest,WordUtilsTest test
