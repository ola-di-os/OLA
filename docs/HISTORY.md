# OLA DI-OS — Project History

This file records verified repository-level milestones. It does not replace Git commit history, CI logs, or the task registry.

## 2026-12-20 — Canonical repository and B5 reconciliation

- Canonical repository confirmed as [ola-di-os/OLA](https://github.com/ola-di-os/OLA), default branch `main`.
- Observed `main` HEAD: `f0a568b61b26836e66b138fb5b8ee61f5dd112b0`.
- B5 PR [#2](https://github.com/ola-di-os/OLA/pull/2), “B5 — invoice verification, IGOR report and 24-case spike”, was closed and merged to `security/human-gate-postmerge-recovery-20261204`, not `main`.
- PR #2 head SHA: `eb54c7c027b7507a655e90962ec773996aa6c96c`; merge SHA: `f67dc014d0c2ab3ff5d82bf9181ece69bd73e226`.
- The historical source repository `krzysztofcieciwa07-ship-it/OLA` remains a provenance/recovery reference, not a second canonical repository.
- The existing registry was found on `main`; its bootstrap inventory remains incomplete. The canonical source URL is corrected here without rewriting historical task links.
- `STATE.md` was not found on `main` at audit time. This branch adds a concise state file tied to the exact observed repository baseline.

## 2026-12-20 — B5 integrated into recovered mainline

- B5 integration PR [#5](https://github.com/ola-di-os/OLA/pull/5) was rebase-merged into `recovery/historical-mainline-20261220`, not `main`.
- PR #5 source head: `264fd8b96441f43ababf43861040d9374460e16c`; B5 code integration commit: `bb2252452095e1e4006fe9f735bcd323c9c98038`. The recovery commit has the same tree and parent as the tested PR head; the final PR to `main` must still run exact-head production checks.
- Recovery branch compares to `main` at 420 commits ahead / 0 behind, 158 changed files, +19,406 / -581.
- All 20 workflow statuses associated with PR #5 head ended SUCCESS. Conditional OpenAI-specific runtime/IGOR steps were skipped where no credential was configured; E2E Stripe was deferred.
- Executed gates included Windows Validation, Python Package CI, PostgreSQL paid-order contract, Evidence Graph, Evidence Cryptography V4/V5, Decision Evidence, NINA TDD, NINA/IGOR, Project Continuity, Local Staging, Provenance Mutation, Provenance Final, State Continuity, Runtime Stress, Revenue Surface, E2E, Product Gate and Ollama Real Runtime.
- Local Staging verified 11 checks, tamper rejection, restart persistence and backup restore, but its artifact explicitly says `LOCAL_CI_ONLY`, `publicly_deployed=false`, `system_acceptance=NOT_VERIFIED`.
- State Continuity restored checkpoint count 8 after restart and advanced to 16 on the next execution.
- Runtime Stress passed 120 requests at concurrency 12, 100% availability, 0 errors, p95 21.8 ms and p99 37.3 ms.
- Ollama proof used `qwen2.5:0.5b-instruct` for six generic-agent model invocations and independent verification; it is not proof of B5 invoice extraction on `qwen3.5:4b`.
- Revenue Surface reported checkout unavailable, Stripe not configured and production revenue not proven.
- E2E used legacy JSON-only `/business-invoice-run`; transfer remained `READY_NOT_SENT`, with no real payment or B5 original-PDF acceptance.
- Product Gate captured a healthy container and HTTP 200. An earlier E2E docker-inspect snapshot showed unhealthy with no health log; this was not reproduced by Product Gate.
- Remaining acceptance: real original-PDF Model A extraction on local `qwen3.5:4b`; full Stripe/Revolut test-mode paid path through signed Human Gate, IGOR, signed report review and requester delivery; reviewer preview; synthetic customer artifact; physical Windows/Ollama validation; legacy audit/evidence privacy hardening.
- No production payment, deployment, migration, key provisioning or customer report release was performed.

## 2026-12-20 — Continuity state consolidated on recovery branch

- Added `STATE.md`, `.ola/continuity/MASTER_CHECKLIST.md`, and the current reconciliation note in `.ola/continuity/registry.json` to the recovery branch.
- Preserved the existing 10 registry task records and all historical source links; inventory remains incomplete.
- The final PR to `main` has not yet been created. `main` remains unchanged.


## 2026-12-20 — Gitleaks false-positive triage on final PR #6

- The initial full-history Gitleaks scan on final PR #6 reported three `generic-api-key` findings in test files.
- Exact source review identified the values as a deterministic test-only API-key pepper fixture and a legacy checkout idempotency test identifier; no production credential was identified.
- Added the three exact report fingerprints to `.gitleaksignore`; no file, directory, commit range or rule is broadly excluded.
- Added a supply-chain workflow assertion requiring exactly those three fingerprints before the full-history scan.
- The new PR #6 head must pass a fresh full-history Gitleaks scan and the final production gate before merge.
