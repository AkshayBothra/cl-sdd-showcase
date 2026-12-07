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
  - A separate author session wrote the referee tests from the specs alone, before any build ran. They were reviewed by the product owner and frozen by hash.
  - No agent in either arm could see them; the per-session audit checked this.
  - Every delivered build was scored against the referee tests at its own stage and at every later stage.
  - The harness also checks that data survives an application restart.
- **Human adjudication.** The product owner classified every referee failure against the spec text, under rules approved before the first run. Only failures classified as real defects count.
- **Acceptance (`Gate 4`).**
  - The owner ran the CL-SDD acceptance scripts against each delivered app.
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
- **The session time cap bound sessions in both arms.** Sessions that hit the cap have no recorded
  cost. Those figures are reported as lower bounds, and comparisons they cannot settle are marked
  undecided. The cap was fixed before the runs and identical for both arms. A longer cap might change
  the CL-SDD verifier outcomes. That would be an exploratory follow-up, not part of this result.
- **`Gate 4` came after the runs.** In real use, acceptance findings would feed back into the build.
  Here they are reported as a separate measure and changed no delivered code.
- **The referee tests were written by a different, more capable model** (`claude-opus-5-5`) from the
  spec text alone. The owner reviewed them before freezing.
- **The dry run is excluded.** The harness was rehearsed on a throwaway spec before the real runs.
  Those results are not part of this report.
- **Bookkeeping.** The first CL-SDD run is recorded with a "dirty harness" flag. The harness code was
  identical by commit. The flag came from an untracked data file the harness itself wrote, which
  was then excluded locally.
