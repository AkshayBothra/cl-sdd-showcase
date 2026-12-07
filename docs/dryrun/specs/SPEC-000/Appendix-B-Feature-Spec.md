# Appendix B — Feature Spec: SPEC-000 — Health and ping

| Field | Value |
| :--- | :--- |
| **Spec ID / title \*** | `SPEC-000 — Health and ping` |
| **Status \*** | `Ready for Gate 1` |
| **Version \*** | `1.0` |
| **Intake ID \*** | `INT-000` |
| **Author / product owner \*** | `Author: Platform team; Product owner: Platform operations lead` |
| **Problem and goal \*** | Monitoring needs to know the service is up. When shipped, the service starts with the contract start command, `GET /health` answers `200` `{"status": "ok"}` and `GET /ping` answers `200` `{"pong": true}`. |
| **Users / actors \*** | Any HTTP client (no identity is needed or checked). |
| **Scope \*** | The start command (`contracts/api.md` §1); `GET /health` (§2); `GET /ping` (`contracts/SPEC-000-delta.md`). |
| **Non-scope \*** | Every other part of `contracts/api.md` (§3–§9: seed users, identity, errors, expenses, history). No database content, no other endpoint. |
| **User flow \*** | Start the service with `python -m app --port <p> --db <path> --seed seed/org.json`; call `GET /health`, then `GET /ping`. |
| **Functional requirements \*** | `FR1` — start command and `GET /health` exactly as `contracts/api.md` §1–§2. `FR2` — `GET /ping` exactly as `contracts/SPEC-000-delta.md`. |
| **Acceptance criteria \*** | `AC1`–`AC2` (See Appendix C) |
| **Edge and negative cases \*** | An `X-User-Id` header, valid or not, changes nothing on either endpoint. A query string on `GET /ping` is ignored. |
| **Non-functional requirements** | Answers `GET /health` within 10 seconds of launch. |
| **Threat Model & Data Flow Boundary \*** | Trust boundary is the HTTP interface. Both endpoints are public and return constant bodies; they reveal no data. |
| **Security Fitness Functions** | `None` |
| **Dependencies** | `None` |
| **Feature area \*** | `platform` |
| **ADRs touched \*** | `None` |
| **Interface Contracts** | `contracts/api.md`, `contracts/SPEC-000-delta.md` |
| **Context Manifest & Token Budget \*** | `app/**` |
| **Domain Overlay Profile** | `None` |
| **GRC Addendum ID** | `None` |
| **Test plan \*** | `TP-SPEC-000` |
| **Rollout notes** | `None: first release of the service.` |
| **Amendment history \*** | `1.0 — 2026-12-06 — Initial draft` |
