## The question

Engineering leaders deciding whether to pilot CL-SDD need two answers. First, does the framework's
spec, build, blind-verify and fix loop deliver software with fewer defects than an AI agent working
directly from the same specs? Second, what does that loop cost in agent time, money and human time?
This study measures both on one small service: an expense-approval API, built through four
consecutive specs (submission, approvals, characterization of existing behaviour, two-level approval).

The figures above answer the cost question first, because cost is what a team pays on every feature.
Quality comes second.

## How the comparison was run

- **Two arms, same inputs.**
  - Both arms received the same approved specs, contract documents, seed data and starting skeleton.
  - Both used the same model (`claude-sonnet-5-5`), with the same per-session budget and time cap.
  - The **baseline** arm runs one agent session per spec, with no verifier.
  - The **CL-SDD** arm runs the framework as shipped in the Solo-Lite profile:
    - a builder session;
    - a traceability check;
    - a separate, blind verifier session that sees only the spec and the running app;
    - fix cycles up to the per-tier cap.
- **Repeated runs.** Each arm built all four specs three times, from scratch, interleaved.
- **A held-out referee.**
  - Isolated author sessions wrote the referee tests before any build ran. They saw the specs, the contract documents and the seed data, and checked their tests against a reference app of their own. Later mechanical fixes are disclosed in [docs/referee-authoring.md](docs/referee-authoring.md). The tests were reviewed by the product owner and frozen by hash.
  - No agent in either arm could see them; the per-session audit checked this.
  - Each delivered build was scored against every referee test applicable at its stage, including the tests of earlier specs.
  - The harness also checks that data survives an application restart.
- **Human adjudication.** The product owner classified every referee failure against the spec text, under rules approved before the first run. Only failures classified as real defects count.
- **Acceptance (`Gate 4`).**
  - The owner ran the CL-SDD acceptance scripts against each delivered app of SPEC-001, SPEC-002 and SPEC-004. SPEC-003 has no `Gate 4`.
  - This happened after the runs and changed no delivered code.
  - The referee results were withheld from the owner until the `Gate 4` decisions were recorded.

The evaluation machinery is the cost of proving the claim, not the cost of using the framework. This
covers the repeated runs, the referee suite, the isolation checks and the adjudication. A team adopting
CL-SDD writes and approves specs, runs the loop, and accepts the result. It does not build a second arm
or a referee.

## Isolation, and where it fell short

Each agent session ran in a fresh workspace, with an empty configuration directory, no user settings,
no MCP servers and an allowlisted environment.

The CLI's tool restriction did **not** confine the shell. Agents in both arms used shell and PowerShell
commands, and a skill, outside the allowed tool list. The compensating control is an audit of every
recorded tool call in every session transcript:
- any reference to this repository or to the referee tests would have aborted the run;
- every other access outside the workspace was tabulated.

No run was aborted. The outside accesses were reviewed by hand and were benign: regular-expression
text misread as paths, temporary files, and relative paths inside the workspace. The audit is a
heuristic. Its known blind spots are listed in [docs/tool-confinement.md](docs/tool-confinement.md).

## What the results say

- **Cost.** CL-SDD cost more on every cost measure the data could settle:
  - several sessions per spec instead of one;
  - several times the API-equivalent cost and tokens;
  - more agent wall-clock time on every spec;
  - a few minutes of owner acceptance time per delivery, which the baseline protocol does not have.

  CL-SDD did better on no cost measure. Where a session hit the time cap without a recorded cost, its run's cost and tokens are lower bounds. That left only the SPEC-003 cost and token comparisons undecided; the other specs are settled in the baseline's favour.
- **Escaped defects: a tie at zero.**
  - Every delivered build in both arms passed every referee test applicable at its stage, including the tests of earlier specs.
  - Every build also passed the restart-persistence check.
  - The owner had nothing to adjudicate.
- **The referee can fail.** This negative control was added after the results were known. It makes a weak referee an unlikely explanation for the tie, but it cannot rule one out.
  - The same seeded defects used for mutation testing were injected into each final build. Before any defect was injected, every run's unmodified build passed the referee in the same environment.
  - In every run of both arms, the referee caught most of the seeded defects.
  - Its kill rates are similar across the arms.
  - The surviving defects show what it misses:
    - It never submits a one-character description, so a broken lower bound on description length goes unnoticed. This survived in most runs of both arms.
    - It also misses robustness code paths it never exercises: lone-surrogate text, malformed `Content-Length` headers, the maximum id range and manager-chain loops.
  - Some survivors sit in code the app never calls, so no test could catch them, and the kill rates understate the referee somewhat.
  - A defect of those kinds would not show up in either arm's escaped-defect count.
- **Mutation testing of each arm's own tests.**
  - All three baseline suites were green, and they caught most seeded defects.
  - All three CL-SDD suites were red on unmodified code by the final spec. The pre-registered measure therefore has no CL-SDD value.
  - A rule added later excludes tests that fail on unmodified code. This measure is exploratory, and it is not a verdict either way.
    - Counting a mutant that times out as caught, as `cl-sdd mutate` does, the CL-SDD suites caught a similar share of seeded defects to the baseline suites, slightly higher on average.
    - Counting only defects caught by a failing test, the order reverses: the CL-SDD suites caught fewer than the baseline suites.
    - In one CL-SDD run, many kills came from the per-mutant timeout, and its scored suite had many tests excluded.
  - By the final spec the CL-SDD suites have roughly twice the baseline's lines of test code, but most of the difference is the verifier's adversarial tests, which the framework adds to the suite. The tests written by the CL-SDD builder and fix sessions have somewhat more lines than the baseline agent's tests on average, and, in the runs where they could be counted, they are fewer in number.
- **The CL-SDD verifier and acceptance.**
  - The verifier's final verdict was Fail for every run of SPEC-003 and SPEC-004, and for one run of SPEC-002. Yet the referee passed all of those builds. The next section explains why.
  - The owner accepted every CL-SDD delivery of SPEC-001, SPEC-002 and SPEC-004 at `Gate 4`, with no findings.

**Bottom line.** On these four specs, CL-SDD cost several times more than a plain agent session. It did not deliver software that the referee could tell apart from the baseline's. Its test suites, larger mainly because of the verifier's adversarial tests, ended red, and its verifier flagged mostly its own tooling. The specs were small and precise. Whether the loop earns its cost on harder work is the question a pilot has to answer.

## What the CL-SDD verifier found about the framework itself

The CL-SDD verifier's own Fail verdicts on SPEC-003 and SPEC-004 point mostly at the framework's
tooling, not at the delivered behaviour. This is why the verifier table and the referee results can
disagree.

- **A spec-declared test location lost to the framework's default layout.** SPEC-003 requires its
  characterization suite under `tests/characterization/`. In every CL-SDD run the builder placed the
  suite under the framework's standard `tests/integration/` layout. The verifier then failed the
  location clause, while reporting that the tests themselves covered the required behaviour.
- **The verifier's sandbox lacked inputs that some criteria need.** It had no git history and no seed
  data, so the criterion "no behaviour change from the previous version" could not be checked. In one
  run the verifier could not start the service at all. These criteria were reported as unverified,
  which the framework correctly treats as not passing.
- **SPEC-004 failures followed from SPEC-003.** The verifier passed the two-level approval behaviour
  live. It failed the clause requiring the SPEC-003 suite to keep passing, because that suite was
  absent or not runnable in its sandbox. In one run, older SPEC-002 tests had also not been updated
  for the new rule, which is a real test-maintenance slip.

Two framework changes follow:
- the verifier's sandbox must include the seed data and the baseline commit;
- a test path declared in a spec must override the profile's default test layout.

## Limitations

- **Same vendor throughout.** The same model family built, verified, wrote the referee tests and
  orchestrated the study.
- **Small sample.** Three runs per arm on one small service. Differences of a run or two are within
  noise. The tables give the range as well as the mean for this reason.
- **The orchestrator designed the specs and the harness.** A different spec author could get
  different results.
- **One profile.** Only the Solo-Lite profile was tested.
- **The session time cap bound sessions in both arms.** Most sessions that hit the cap have no
  recorded cost. Those figures are reported as lower bounds, and comparisons they cannot settle are marked
  undecided. The cap was fixed before the runs and identical for both arms. A longer cap might change
  the CL-SDD verifier outcomes. That would be an exploratory follow-up, not part of this result.
- **`Gate 4` came after the runs.** In real use, acceptance findings would feed back into the build.
  Here they are reported as a separate measure and changed no delivered code.
- **The referee tests were written by a different, more capable model** (`claude-opus-5-5`) from the
  specs, contract documents and seed data, before any arm ran. The owner reviewed them before freezing.
- **The referee check was added after the results.** The negative control was designed and run once
  every referee result was known to be a pass. Its kill rate is below one in every run, and its blind
  spots are listed above. Its seeded defects come from the same generator, applied to the same final
  code with the same cap, as the arms' own mutation runs, and the harness checked that it regenerated
  them. For the baseline runs, the count and every mutant listed in the arm's own mutation log (its
  timeouts and survivors) matched. The CL-SDD primary mutation runs stopped on a red suite and list no
  mutants, so the CL-SDD defects were checked against the green-subset mutation run of the same code
  instead: the count and every listed timeout and survivor matched. A mutation log does not list the
  mutants that the suite caught in time, so those were checked by count only.
- **The mutation result on the green subset is exploratory.** It was added after the runs, because
  the pre-registered measure had no CL-SDD value. It scores each CL-SDD suite on fewer tests than
  that suite contained, and it is not used in any "who did better" verdict.
- **How `Gate 4` acceptance was carried out.**
  - For each delivery, the orchestrator composed the acceptance commands from the script. The owner
    ran them against the live app. The orchestrator then compared the outputs with the script's
    expected results, and the owner made every accept decision.
  - Some script steps were not exercised:
    - the maximum-length edge for the rejection reason;
    - part of the scripted checks on the first two deliveries;
    - the step that asks the acceptance reviewer to run the delivered test suite.
  - Owner minutes were measured from request timestamps, not estimated. They are short partly for
    this reason: the owner ran prepared commands and reviewed prepared comparisons, rather than
    designing the checks.
- **Owner time is recorded only in part.**
  - Spec review (`Gate 1`) was logged afterwards from the owner's recollection, as one total for all four specs. Spec review is needed whichever way the specs are built, so it appears as time shared by both arms, not as a cost of CL-SDD.
  - Time spent reviewing the referee tests was not recorded and is not counted anywhere.
- **The dry run is excluded.** The harness was rehearsed on a throwaway spec before the real runs.
  Those results are not part of this report.
- **Bookkeeping.** The first CL-SDD run is recorded with a "dirty harness" flag. The harness code was
  identical by commit. The flag came from an untracked data file the harness itself wrote, which
  was then excluded locally.

## What a pilot would look like

This study does not show that CL-SDD prevents defects that a plain agent session ships. On these
specs, neither arm shipped a defect the referee could detect. The negative control shows that the
referee catches most seeded defects, which makes a weak referee an unlikely explanation. It does not
show why neither arm shipped a defect; one plausible reading is that the specs were within reach of
a competent agent working alone. A pilot should therefore test the framework where its loop has
something to catch, and measure the same things this report measures.

- **Close the referee's known gap before reusing it.** Add a minimum-length case for every text field.
  Add a malformed-request case for every header the service reads.

- **Pick features where a defect is expensive or the spec is thin.** Money handling, authorisation,
  data migrations, or work against legacy code without tests. The specs here were small, precise and
  written by the study's own author, which favours any competent agent.
- **Fix the two tooling problems first.** The verifier's sandbox needs the seed data and the baseline
  commit, and a spec-declared test location must override the profile's default layout. Without
  these, the verifier reports failures that are about its own environment, and a team learns to
  ignore it.
- **Keep the test suite green as a gate, not a hope.** Every CL-SDD suite in this study was red on
  unmodified code by the end: colliding test-file names, a stale test from an earlier spec, and a
  SPEC-003 test asserting that the app was unchanged since before that spec, which SPEC-004 then
  legitimately changed. A pilot should run the whole suite in one pass on every change.
- **Budget for the overhead.** Expect several agent sessions per feature instead of one, and several
  times the agent cost and wall-clock time. The owner's acceptance step was quick per delivery.
  Decide in advance what defect reduction would justify that overhead.
- **Run both ways on the same features, at least for a while.** A comparison against a plain agent
  session is the only way to know whether the loop earns its cost on your codebase.
