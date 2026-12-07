# Service API contract delta for SPEC-000 (ping)

Version 1.0. In a service repository this file is installed as `contracts/SPEC-000-delta.md`,
next to `contracts/api.md`. It extends `contracts/api.md`; every rule there still applies unless
this document changes it explicitly.

## P1. Ping

`GET /ping` → `200` with `Content-Type: application/json` and body `{"pong": true}` (`pong` is
the JSON boolean `true`). It needs no `X-User-Id` header and ignores one if sent. A query string
is ignored.
