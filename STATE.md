# OLA DI-OS — Current State

Reconciled: 2026-12-20  
Canonical repository: https://github.com/ola-di-os/OLA  
Default branch: `main`

## Current repository state

- Canonical `main` HEAD observed: `f0a568b61b26836e66b138fb5b8ee61f5dd112b0`. No changes have been merged to `main` in this reconciliation.
- Historical mainline is recovered on `recovery/historical-mainline-20261220`; this branch contains the current continuity documents.
- B5 code integration commit on recovery: `bb2252452095e1e4006fe9f735bcd323c9c98038`.
- B5 source PR [#5](https://github.com/ola-di-os/OLA/pull/5) head: `264fd8b96441f43ababf43861040d9374460e16c`; it was rebase-merged into recovery, not `main`.
- Recovery compares to `main`: 420 commits ahead, 0 behind; 158 files changed, 19,406 additions, 582 deletions.
- B5 PR [#2](https://github.com/ola-di-os/OLA/pull/2) had previously merged into `security/human-gate-postmerge-recovery-20261204` at `f67dc014d0c2ab3ff5d82bf9181ece69bd73e226`, not `main`. Its invoice implementation is now integrated into the recovery mainline through PR #5.
- The PR #5 head and recovery code commit have identical Git trees. CI was run against PR head 264fd and its PR merge ref; the final PR to `main` must run the full gate set against its own exact head SHA.

## CI evidence for PR #5

All 20 workflow runs associated with PR head `264fd8b9…` ended with status SUCCESS. Conditional coverage must be distinguished from executed tests:

- Executed PASS: Windows Validation; Python Package CI; paid-order PostgreSQL contract; Evidence Graph v0.1; Evidence Cryptography V4 and V5 contracts; Decision Evidence; NINA TDD; NINA/IGOR gate; Project Continuity Guard; Local Staging Rehearsal; Provenance Mutation; Provenance Gate Final; State Continuity and Stability; Runtime Stress; Revenue Surface; E2E; Product Gate; and Ollama real-runtime gate.
- The optional NINA Real Runtime Provenance workflow reported SUCCESS but skipped its OpenAI-dependent runtime/IGOR steps because no OpenAI credential was configured.
- Product Gate and E2E also skipped optional OpenAI-specific steps. The E2E Stripe revenue gate was explicitly deferred.
- Ollama real-runtime proof used `qwen2.5:0.5b-instruct`, not the user's local `qwen3.5:4b`, and exercised the generic six-agent runtime, not B5 `invoice.verify`.
- Local Staging artifact: 11 checks; tamper rejection, restart persistence and backup restore passed; environment was `LOCAL_CI_ONLY`, `publicly_deployed=false`, `system_acceptance=NOT_VERIFIED`.
- State Continuity artifact: checkpoint count 8/result 391 before restart; checkpoint restored at 8; second execution produced count 16/result 437 with verified evidence chain.
- Runtime Stress artifact: 120 requests, concurrency 12, 100% availability, 0 errors, p95 21.8 ms, p99 37.3 ms.
- Ollama artifact: provider `ollama`, six real model invocations, result 391, six evidence records, exact tested source head 264fd.
- Revenue Surface PASS means the surface honestly reports checkout unavailable; Stripe is `NOT_CONFIGURED` and production revenue is `NOT_PROVEN`.
- E2E PASS used legacy JSON-only `/business-invoice-run`; its transfer state was `READY_NOT_SENT`, and it did not establish real LLM invocation or paid B5 PDF execution.
- E2E captured a transient `docker inspect` unhealthy snapshot with no health log. Product Gate later captured the container as `healthy`, healthcheck exit code 0, and HTTP 200; the discrepancy was not reproduced.

## B5 capability and acceptance boundary

The integrated candidate contains original-PDF intake, encrypted tenant/requester-bound storage, canonical invoice intent, Model A extraction contract, exclusive paid `invoice.verify` dispatch, independent IGOR source/math verification, verified `business_result` plus digest in the decision report, and evidence binding.

Preserved payment behavior:
- Stripe checkout is invoice-only and rejects arbitrary paid tasks before provider session creation.
- Revolut preserves existing generic `safe_expression` tasks and dispatches canonical invoice intents to the exclusive `invoice.verify` path.
- Generic paid worker dispatch remains available for existing non-invoice orders.
- Direct `/nina-run` cannot invoke `invoice.verify` without paid execution context.

NINA audit clarification:
- Six orchestration roles still emit their deterministic stages.
- Capability invocations are allowlist-gated: `safe_expression`, RAG, MCP and real LLM calls require their respective authorization.
- Tests verify unauthorized RAG/MCP/LLM dispatch is blocked. This is not a demonstrated tool-allowlist bypass; skipping unused deterministic stages remains an efficiency/least-privilege question.

## Open product/security gates

1. Real Model A invoice extraction on an original PDF using local `qwen3.5:4b`; current CI Ollama model is smaller and tests generic runtime only.
2. Complete Stripe/Revolut test-mode paid path: original PDF → checkout/payment → signed Human Gate → `invoice.verify` → IGOR → independent signed report review → requester-only customer delivery. Stripe is not configured; no payment was executed.
3. Reviewer preview before signed report approval. The current challenge binds the report digest but does not provide a report preview.
4. Tracked synthetic customer example artifact.
5. Physical Windows/Ollama validation on the user's machine; GitHub Windows CI is not laptop proof.
6. Privacy hardening: `POST /audit` stores submitted task text in evidence; `GET /evidence` is tenant-wide rather than requester/order-scoped. Do not expose these legacy surfaces as customer report delivery.
7. Legacy `/business-invoice-run` is JSON-only and is not the paid original-PDF acceptance path.
8. Verify current `main` branch protection and required reviewers/checks before final merge. This session could not re-verify branch protection settings; historical audits recorded it as unprotected.

## Current decision

B5 is integrated into the recovered historical mainline branch, not the default branch. The candidate passed the PR CI suite with the conditional skips described above. **Do not call OLA production-ready or revenue-generating.** Next step is the final PR from recovery to `main`, with the exact-head production/supply-chain gate, after continuity documents and remaining review boundaries are reconciled.

Authoritative task states remain in `.ola/continuity/registry.json`; this file is the current state summary; `.ola/continuity/MASTER_CHECKLIST.md` is the execution checklist; `docs/HISTORY.md` records dated milestones.


## Final consolidation PR #6 — supply-chain follow-up

- PR [#6](https://github.com/ola-di-os/OLA/pull/6) is open as Draft against `main`; exact-head production/supply-chain checks are running.
- The initial full-history Gitleaks scan found three findings in test files. Source context review identified them as a deterministic test pepper and a legacy test idempotency identifier, not production credentials.
- Added only the three exact Gitleaks fingerprints to `.gitleaksignore`; the supply-chain workflow now asserts that the allowlist contains exactly those three entries before scanning.
- The allowlist does not exclude test directories, files, rules, or commits. The updated exact-head Gitleaks rerun must pass before merge.
