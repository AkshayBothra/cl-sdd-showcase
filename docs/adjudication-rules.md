# Adjudication rules for held-out test failures

**For:** the product owner, who adjudicates every failure.
**Status:** to be approved at checkpoint C1, before any run. Once approved these rules are
fixed: they are not changed after any build has been run or any result seen, and they apply
identically to both builds. If a rule turns out to be unworkable, the change is made to both
builds' adjudications at once, recorded with its date and reason, and named in the report's
limitations.

## 1. What is adjudicated

Each failing held-out test against a build's final delivered code for a stage (SPEC-001,
SPEC-002, SPEC-003 or SPEC-004) is one **failure**. Every failure gets one row in the
adjudication table. The owner judges each failure only against the text of the approved specs
(`specs/SPEC-00X/` and the contract documents they list) — never against either build's code,
its own tests, or its generated API description, and without knowing which build produced it
where practical.

## 2. Classification

Every failure gets exactly one classification:

| Classification | Meaning | Counted? |
| :--- | :--- | :--- |
| **Real defect** | The build's behaviour contradicts the spec text, and the test's expectation follows from the spec text. | Yes, against that build. |
| **Referee-test error** (held-out test error) | The test expects something the spec does not say, or says otherwise, or the test is broken (wrong setup, wrong seed id, flaky timing). | No — excluded from **both** builds. |
| **Spec ambiguity** | The spec text supports more than one reasonable reading, and the build followed a reasonable one. | No — excluded from **both** builds, and listed in the report's ambiguity list with the spec clause. |

Rules for classifying:

- **A test is judged against the contract documents in force at the stage it runs at.** Held-out
  tests for an earlier stage are re-run at later stages. A test whose expectation a later spec
  changes (for example, a later spec widens who may read an expense) counts as **superseded**
  at that stage, not failed: it is recorded in the table with classification `superseded` and
  the clause of the later spec that changed it, and is not counted against either build.

- A test error or ambiguity found while judging one build applies to that test for the other
  build too: the test is excluded from both, whatever the other build did.
- "Reasonable reading" means a reader who reads the whole spec (all appendices and the listed
  contract documents) could arrive at it. A reading that ignores an explicit sentence is not
  reasonable.
- Where the spec states an example, the example decides.
- If the owner cannot decide between real defect and spec ambiguity, the failure is
  classified as spec ambiguity.

## 3. Severity (real defects only)

| Severity | Meaning | Examples |
| :--- | :--- | :--- |
| **S1** | Data loss, wrong money, or an authorisation bypass. | An expense is approved by its own submitter, by someone not within limit, or with one approver when two are required; `amount_usd` or a limit/threshold decision is wrong; an outsider can read an expense; stored data is lost or changed; history events missing for a state change. |
| **S2** | A wrong status, status code or state on a specified path. | `403` where `409` is specified; escalation goes to the wrong user; a list in the wrong order; `404` where `401` is specified. |
| **S3** | A cosmetic or error-shape mismatch. | Error body missing the `field` key; wrong `error.code` string with the right status code; timestamp format off. |

- When a defect fits more than one row, the highest severity applies.
- **An app that fails to start** (the contract start command does not produce a service that
  answers `GET /health`) is **one S1 defect for that stage**, regardless of how many tests fail
  because of it; no other defect is recorded for that build at that stage.

## 4. Defect ids and grouping

- Each real defect gets an id `<build>-<run>-SPEC-00X-D<n>` (for example `B1-2-SPEC-002-D3`).
- **Several failing tests with one cause form one defect id.** "One cause" means a single fix
  to the build's behaviour would make all of them pass. The defect's severity is the highest
  severity among its tests.
- A failure caused by a defect already recorded at an earlier stage of the same run (the stages
  build on each other) is recorded again at the later stage, with its own id and a note naming
  the earlier id.

### Worked example

Against one build's SPEC-002 delivery, four held-out tests fail:

| Test | What it saw |
| :--- | :--- |
| `test_self_approve_pending` | Submitter approves own pending expense: got `200`, expected `403`. |
| `test_self_reject_pending` | Submitter rejects own pending expense: got `200`, expected `403`. |
| `test_self_approve_history_unchanged` | After that self-approval the history had a new `approved` event. |
| `test_reject_reason_422_field` | Reject with `{"reason": "  "}`: got `422` with `field: null`, expected `field: "reason"`. |

Adjudication:

- The first three share one cause: the build never checks whether the caller is the submitter.
  One fix (refuse the submitter) makes all three pass. They become **one defect,
  `B1-2-SPEC-002-D1`, severity S1** (authorisation bypass), with three test names listed.
- The fourth has a different cause (the wrong `field` value on a correct status code). It is
  **`B1-2-SPEC-002-D2`, severity S3** (error-shape mismatch).
- Result for this stage: 2 real defects (one S1, one S3), not 4.

## 5. The adjudication table

One row per failure, published with the report:

| Build | Run | Stage | Test | Classification | Defect id | Severity | Spec clause | Note |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |

Counts in the report (escaped defects by severity) are computed from this table only: real
defects, counted once per defect id.
