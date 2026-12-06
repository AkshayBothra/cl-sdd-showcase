# Design — CL-SDD v1.4: closing the gaps, and a controlled showcase

*Status: draft for owner approval (builder check done) · 2026-12-06*

## 1. Intent

CL-SDD v1.3 is persuasive prose with thin enforcement. An independent review (this session) found that the framework *describes* blind verification, traceability and signed gates, but the repository *enforces* only a spec ID in PR titles and test runs. It also lacks a lightweight path for solo/exploratory work and has no real evidence that it works.

**Audience for the result:** engineering leaders deciding whether to pilot CL-SDD in their team. They will ask four things:

1. Does it catch defects we would otherwise ship?
2. What does it cost (time, human attention, tokens/money)?
3. Can my team adopt it tomorrow — is there tooling, not just prose?
4. Will it stand up to audit and security review?

**Success:** a leader can read one report, see real numbers from a controlled comparison, re-run it themselves, and install the tooling into a repo in under an hour.

## 2. Goals, non-goals, anti-goals

**Goals**
- Turn the core rules (P1 spec-first, P3 blind verification, P6 evidence) into tooling that runs locally and in CI.
- Fix the remaining review gaps in the framework document (spike track, acceptance at agent speed, living behaviour docs, claim accuracy, single-source rule packs, core + profiles).
- Build a small but realistic app twice — baseline vs CL-SDD — from identical specs, and publish an honest evidence report.

**Non-goals**
- A hosted service, dashboard or SaaS. Tooling is a CLI plus GitHub Actions.
- Supporting every agent vendor now. The runner is vendor-neutral by configuration; only the Claude Code adapter is built and tested.
- Implementing the heavy Section 14 infrastructure (microVMs, SPIFFE, WORM storage). Those stay documented reference controls.

**Anti-goals (failure even if it "works")**
- Staging, seeding or cherry-picking defects in either comparison arm to make CL-SDD look good.
- Any number in the report that does not trace to a raw data file in the repo.
- Leaking the referee tests, or CL-SDD instructions, into the baseline arm (or the referee tests into the CL-SDD arm).
- Tooling that claims to enforce something it does not (the v1.3 problem, repeated).
- Framework prose growing heavier for solo users.

## 3. Constraints

- Development machine: Windows 11, Git Bash and PowerShell. Tooling must also run on `ubuntu-latest` GitHub runners.
- Python 3.12+. The `cl-sdd` tool uses the **standard library only**, so adopters `pip install` nothing to run it (the existing `scripts/build-docx.py` keeps its python-docx dependency; it is a maintainer tool).
- Only agent CLI available: **Claude Code 2.1.263** (`claude -p`, supports `--output-format json`, `--model`, `--max-budget-usd`, `--allowed-tools`, `--permission-mode`). Codex/Gemini are not installed, so cross-vendor verification cannot be demonstrated.
- Agent runs use the owner's **Claude subscription** (no per-run bill; subject to usage limits). Cost is reported as the API-equivalent `total_cost_usd` Claude Code emits, labelled as such.
- Existing repo layout from v1.3 stays: `specs/SPEC-###/`, `tests/{fast,integration,e2e}`, `docs/templates/Appendix-*.md`, `scripts/new-spec.sh`, `scripts/run-suite.sh`.
- **Config moves from `cl-sdd.config.yaml` to `cl-sdd.config.toml`** (stdlib `tomllib`; no hand-rolled YAML parser). `run-suite.sh`, the installer and CI switch with it. The repo has been public only hours; a migration note goes in the CHANGELOG.

## 4. Approaches considered

| | Approach | Trade-off | Decision |
|---|---|---|---|
| 1 | **Vendor-neutral `cl-sdd` CLI in the repo; agents run locally; free checks in CI** | Reproducible, cheap, adopter-friendly. Agent verification in CI is opt-in (needs an API key secret). | **Chosen by owner** |
| 2 | Same CLI, agents run inside GitHub Actions on every PR | Looks more "enterprise", but every PR costs money, needs secrets, slow to iterate. | Rejected — friction kills pilots |
| 3 | The orchestrating session plays builder and verifier via subagents | Cheapest, but the orchestrator sees both arms, which breaks the independence the report rests on; not re-runnable. | Rejected |

Showcase design was a separate choice: **controlled comparison (chosen by owner)** over "CL-SDD only with seeded defects" or "walkthrough only", because leaders will ask "compared to what?".

## 5. Part A — Framework v1.4

### A1. The `cl-sdd` CLI (gap: enforcement)

Location: `tools/cl_sdd/` (Python package), invoked as `python -m cl_sdd <command>` or the wrapper `scripts/cl-sdd`. Installed into adopter repos by `install-cl-sdd.sh`.

| Command | What it does | Enforced where |
|---|---|---|
| `cl-sdd trace SPEC-###` | Reads acceptance-criterion IDs from the spec (`AC1`, `AC2`, …). Finds tests that declare them via a tag `SPEC-###-AC#` (pytest marker, test name, or comment — any test file under `tests/`). Writes the Appendix H.1 matrix to `specs/SPEC-###/traceability.md`. **Exits non-zero if any criterion has no test.** | CI, on every PR (blocking, free) |
| `cl-sdd verify SPEC-###` | **Blind verifier runner.** Builds a clean temporary workspace containing only an allowlist: the spec (Appendix B), acceptance criteria (C), test plan (D), referenced ADRs, and the deliverable. Never copies `.git`, commit messages, PR text, builder logs or builder notes. Runs the configured agent adapter in that workspace with a fixed verifier prompt. Collects the Verification Report (Appendix E) and adversarial tests back into `specs/SPEC-###/verification/`. Writes a manifest: every file the verifier could see (with SHA-256), the deliverable's git tree hash, model, prompt hash, duration, cost. | Local; CI opt-in |
| `cl-sdd verify --black-box` | Tier 1 mode: the deliverable's source is **not** copied. The runner starts the app with the configured command and gives the verifier only the API contract and a base URL. | Local; CI opt-in |
| `cl-sdd gates SPEC-###` | Shows each gate's status from GitHub primitives (table below) via `gh api`. | Local; CI summary |
| `cl-sdd mutate SPEC-###` | **Verifier/test-bed check (gap: who verifies the verifier).** Applies simple mutations (flip comparisons, off-by-one, drop a `not`, remove an authorization check) to files in the spec's Context Manifest, runs the spec's tests (builder + verifier adversarial) against each mutant, reports the catch rate. No agent calls; deterministic and free. | Local; CI optional |
| `cl-sdd sync-rules` | Generates `CLAUDE.md`, `AGENTS.md`, `.cursor/rules/cl-sdd.mdc` from one source `rules/cl-sdd-rules.md`. `--check` fails if they are out of sync. | CI (blocking) |
| `cl-sdd new-spec` | Port of `new-spec.sh` (the shell script stays as a thin wrapper). | — |

**Agent adapter** (vendor-neutral): `cl-sdd.config.yaml` gains

```yaml
agents:
  builder:  { adapter: claude-code, model: "<model id>", max_budget_usd: 5 }
  verifier: { adapter: claude-code, model: "<model id>", max_budget_usd: 5 }
adapters:
  claude-code:
    command: ["claude", "-p", "--output-format", "json", "--model", "{model}",
              "--max-budget-usd", "{budget}", "--permission-mode", "acceptEdits"]
```

(shown in YAML-like form for readability; the real file is TOML.) An adapter is a command template plus a parser for cost/duration from its JSON output. Adding Codex or Gemini later means adding an adapter entry, not code changes.

**Gate 3 binding in CI (free):** the verification manifest records the deliverable's tree hash. CI fails Gate 3 if the PR's current source tree hash differs from the one verified — i.e. code changed after verification.

**Gates mapped to GitHub primitives** (Team and Regulated Enterprise profiles; Solo-Lite variant below)

| Gate | GitHub mechanism | Signer |
|---|---|---|
| 1 Spec | PR that adds `specs/SPEC-###/` merged with required CODEOWNERS approval on `specs/` | Product owner |
| 2 Build | Implementation PR: `cl-sdd trace` check green + required approval from tech reviewer | Tech reviewer |
| 3 Verify | Same PR: verification report present, tree hash matches, verdict Pass; tech reviewer approval | Tech reviewer |
| 4 Accept | Acceptance record committed via PR approved by the product owner | Product owner |
| 5 Release | GitHub Environment `production` with required reviewer | Product owner |

**Solo-Lite variant** (GitHub forbids approving your own PR): Gate 1 = the owner merges the spec PR; Gates 2+3 = one combined human check — `cl-sdd trace` and the tree-hash-bound verification report must be green before the owner merges; Gate 4 = an acceptance record (`specs/SPEC-###/acceptance.md`, committed by the owner, with the acceptance-script results); Gate 5 = GitHub Environment `production` with the owner as required reviewer. `cl-sdd gates` reads whichever variant the configured profile uses.

The Markdown sign-off log (Appendix H.2) becomes a *generated view* of these records, not the record itself.

### A2. Framework document changes

| Gap | Change |
|---|---|
| Exploration (G3) | New **Spike** work type and short template (Appendix P): time-boxed, lives in `spikes/`, no gates, can never ship; its only output is a spec or a recorded "no". CI fails if production code imports from `spikes/`. |
| Acceptance at agent speed (G4) | Spec size guidance (aim ≤ 7 acceptance criteria). The verifier produces an **acceptance script** (exact steps/URLs per criterion) so the product owner's live check takes minutes. Tier 3 and low-risk Tier 2 criteria may be accepted by sampling (state the rule). |
| Current-state picture (G5) | **Living behaviour docs**: `docs/behaviour/<area>.md`, one per feature area, updated as part of Gate 4. Specs declare their area; `cl-sdd trace` warns if the behaviour doc was not touched. |
| Evidence (G6) | The showcase (Part B) replaces the empty SPEC-018 example; `examples/` links to it. |
| Claim accuracy (G7) | Accounting: "can support ASC 350-40 capitalisation evidence; confirm with your auditors". OWASP agentic labels checked against the published list and corrected. Section 14 infrastructure marked as reference controls adopted per profile. |
| Single-source rules (G8) | `rules/cl-sdd-rules.md` + `cl-sdd sync-rules` (A1). |
| Universality (G9) | Restructure into **Core** (P1–P7, the loop, blind verifier, cumulative test bed, three levels of done) and **Profiles**: Solo-Lite, Team, Regulated Enterprise, Exploratory, Open Source. A table states which gates, appendices and tools each profile uses. `cl-sdd.config.yaml` gains `profile:`; tools read it (e.g. Solo-Lite: Gates 2+3 merge into one human check, verifier still blind). |

Version becomes **v1.4**; the .docx is regenerated with `scripts/build-docx.py`; a CHANGELOG entry lists every change.

## 6. Part B — Showcase: controlled comparison

### B1. The app

**Expense approval service**, Python 3.12 + FastAPI + SQLite, HTTP API only (no UI).

| Spec | Scope | Tier |
|---|---|---|
| SPEC-001 | Submit an expense (amount, currency, category, description); list my expenses; validation (positive amounts, two-decimal money, allowed currencies) | Tier 2 |
| SPEC-002 | Approval: managers approve/reject expenses of their direct reports up to their approval limit; nobody approves their own; above-limit escalates; full audit trail | Tier 1 |
| SPEC-003 | Brownfield change: two-level approval above a threshold. Run as a Legacy Characterization spec over the SPEC-001/002 code first, then the change spec | Tier 1 |

Specs are written once, approved at Gate 1, and used unchanged by both arms. Each spec pins a full **interface contract** in its Interface Contracts field: endpoint paths, request/response JSON shapes, status and error codes, identity via an `X-User-Id` header naming a seeded user (no real auth), a fixed seed file (`seed/org.json`: users, managers, approval limits), and a fixed start command (`python -m app --port <p> --db <path> --seed seed/org.json`). The referee tests, the black-box verifier and both arms all code against this contract — never against an arm's generated OpenAPI.

### B2. Arms

| | Baseline arm | CL-SDD arm |
|---|---|---|
| Model | Same model as CL-SDD arm (isolates process from model strength) | Same model for builder and verifier |
| Input | The same spec documents (including SPEC-003's characterization spec) + "implement it, write tests, make them pass" | Same spec documents + builder rule pack |
| Sessions | Exactly one agent session per spec document; it may run and fix its own tests inside that session | Builder session → `cl-sdd trace` → `cl-sdd verify` (blind; black-box for Tier 1) → defects back to builder → re-verify, max 3 cycles (2 for Tier 1) |
| Workspace | Fresh copy of a bare app skeleton (seed file, contract, empty `app/`), no CL-SDD files, no referee tests | Same skeleton with CL-SDD installed via `install-cl-sdd.sh` |
| Chaining | SPEC-002 builds on that arm's own SPEC-001 output, etc. | Same |

Each arm is run **N = 3 times** to show variance, not a single lucky run. If subscription usage limits intervene, drop to N = 2 for both arms rather than drop SPEC-003. Every agent role uses **Sonnet 5.5** (`claude-sonnet-5-5`) — the model teams typically build with, and the same across arms so the comparison isolates process.

**Location:** a separate repo, `AkshayBothra/cl-sdd-showcase`, **private until the report is final**. Layout: `skeleton/` (the shared start), `specs/`, `referee/` (frozen tests + hash), `harness/` (run scripts), `runs/<arm>/<n>/` (each run's final code, logs, agent JSON), `data/` (extracted metrics), `REPORT.md`. Each arm runs in a temp copy outside the repo, so neither can see `referee/` or the other arm.

### B3. Referee (held-out) tests

- Written **before either arm runs** by a separate agent session that sees only the specs, as black-box HTTP tests.
- Reviewed by the product owner for fidelity to the spec; then frozen. Their SHA-256 is committed before the first arm run.
- Never visible to either arm.
- **Escaped defect** = a referee test failing against an arm's final delivered code.
- Every referee failure is **adjudicated** (real defect / referee-test error / spec ambiguity) under the same written rules for both arms, and the adjudication table is published. Referee errors are excluded from both arms equally.

### B4. Measures (all from raw files)

Escaped defects by severity · defects caught by the CL-SDD verifier before delivery · `cl-sdd mutate` catch rate of each arm's own test suite · agent wall-clock time · human time at gates (logged by the product owner) · tokens and USD from the agent's JSON output · first-pass Gate 3 yield · lines of code and tests.

### B5. Report

- `REPORT.md` in the showcase repo plus a Claude artifact page (private until the owner shares it) that links to the raw data files in the repo.
- Sections: question, method, results (per spec, per arm, with variance), defect adjudication table, cost/time, what a pilot looks like, **limitations** (same vendor; small N; the orchestrator designed specs and harness — with the mitigations above), and how to re-run.
- Every figure links to its raw data file. If CL-SDD does not win on a measure, the report says so.

## 7. What is decided vs left to the builder

**Decided:** approach 1; **Solo-Lite profile for the showcase, the owner signs every human gate**; owner's subscription with Sonnet 5.5 everywhere; TOML config; separate private showcase repo; pinned interface contracts per spec; vendor-neutral adapter with Claude Code as the only built adapter; stdlib-only CLI; same model for every agent role in the comparison; black-box verification for Tier 1; referee tests frozen before arm runs; adjudication published; the app and its three specs; gate-to-GitHub mapping; profiles list.

**Left to the builder:** internal module layout of `tools/cl_sdd/`; exact mutation operators; verifier prompt wording (but it must be committed and hashed); report layout; how the test tag is parsed (marker vs name vs comment — support at least the pytest marker).

## 8. Owner decisions and time

- **Gate signer:** the owner, for all human gates (Solo-Lite). The report states that it demonstrates the solo setup; the Team variant is implemented in tooling but not exercised end-to-end.
- **Budget:** owner's Claude subscription; no dollar cap; usage limits govern N (3, or 2 if limited).
- **Owner tasks (≈4–5 h total, spread out):** set the adjudication rules and severity scale *before any run* (15 min); review referee tests (≈1 h); Gate 1 for 3–4 spec documents (≈30 min); Gate 4 acceptance per CL-SDD-arm delivery using the verifier's acceptance script (≈9 × 10 min); adjudicate referee failures (≈1 h); log human time per task.
- **Adjudication is the owner's**, under rules written before the first run; the orchestrator prepares evidence but does not decide.
