# cl-sdd-showcase

A controlled comparison: the same expense-approval FastAPI service built by two
AI-agent arms from identical specs. This repo is private and in progress.

## Layout

- `skeleton/` - shared starting point both arms copy (seed data, contract, pinned requirements)
- `specs/` - the identical specs given to both arms
- `referee/` - the acceptance checks, kept out of the skeleton
- `harness/` - Python run scripts
- `runs/` - per-run outputs
- `data/` - collected data
- `REPORT.md` - write-up
- `docs/` - design notes

## Seed data

`skeleton/seed/org.json` is entirely synthetic: names are placeholders, money values
are decimal strings, and the `fx_to_usd` rates (EUR, GBP, INR) are fixed synthetic
rates, not market data.
