# OLA DI-OS — MASTER CHECKLIST

Reconciled: 2026-12-20  
Canonical repository: https://github.com/ola-di-os/OLA  
Authoritative task registry: `.ola/continuity/registry.json`  
Current state summary: `STATE.md`

## Rules

- `ola-di-os/OLA` is the only canonical repository.
- Historical links to `krzysztofcieciwa07-ship-it/OLA` remain provenance/recovery references; do not delete or archive the historical repository until full inventory and integrity checks are complete.
- Preserve the existing registry task records. Do not create a parallel tracker or invent a mapping to T1–T9 before reconciliation.
- Never infer completion from a merged PR or CI on a different SHA.
- Every completion requires exact SHA, exact test/workflow run, result and scope.
- Preserve NINA, IGOR, Human Gate, ledger, signing, nonce and evidence architecture unless a separately reviewed change proves necessary.
- No production payment, migration, key provisioning, deployment or weakening of security gates during reconciliation. Stripe trials remain test mode.
- Physical Windows/Ollama actions require evidence from that machine; GitHub CI is not laptop proof.

## Repository baseline

| Item | Observed value |
|---|---|
| Canonical repo | `ola-di-os/OLA` |
| Default branch | `main` |
| `main` HEAD observed | `f0a568b61b26836e66b138fb5b8ee61f5dd112b0` |
| Recovery branch | `recovery/historical-mainline-20261220` |
| B5 code integration commit | `bb2252452095e1e4006fe9f735bcd323c9c98038` |
| Recovery vs main | 420 ahead / 0 behind |
| Recovery diff vs main | 158 files; +19,406 / -582 |
| B5 source PR | [#2](https://github.com/ola-di-os/OLA/pull/2), merged to security branch |
| B5 integration PR | [#5](https://github.com/ola-di-os/OLA/pull/5), rebase-merged to recovery branch |
| PR #5 source head | `264fd8b96441f43ababf43861040d9374460e16c` |
| Main changed? | No |

## PR #5 CI evidence

All 20 workflow statuses for PR head `264fd8b9…` ended SUCCESS. One optional NINA/OpenAI workflow skipped its actual runtime/IGOR steps because no OpenAI credential was configured. Product Gate and E2E also skipped optional OpenAI-specific steps; E2E explicitly deferred Stripe.

### Executed PASS

- [x] Windows Validation — full application suite and offline signed-approval contract.
- [x] Python Package CI.
- [x] Paid-order PostgreSQL contract — concurrency, append-only evidence, V5 downgrade protection, membership and nonce controls.
- [x] Evidence Graph v0.1.
- [x] Evidence Cryptography V4 Contract.
- [x] Evidence Cryptography V5 Contract.
- [x] Decision Evidence Gate.
- [x] NINA TDD.
- [x] NINA/IGOR Gate.
- [x] Project Continuity Guard.
- [x] Local Staging Rehearsal — 11 checks; tamper rejection, restart persistence and backup restore; local CI only.
- [x] Provenance Mutation Gate — modified evidence and wrong source commit rejected.
- [x] Provenance Gate Final.
- [x] State Continuity and Stability — checkpoint 8 restored after restart; next execution advanced to 16.
- [x] Runtime Stress — 120 requests, concurrency 12, 100% availability, 0 errors, p95 21.8 ms / p99 37.3 ms.
- [x] Revenue Surface — checkout honestly unavailable; Stripe not configured; production revenue not proven.
- [x] E2E — legacy JSON invoice route; not B5 original-PDF paid flow; transfer not sent.
- [x] Product Gate — deterministic product/runtime checks and healthy container.
- [x] Ollama Real Runtime — six actual model invocations and independent verifier using `qwen2.5:0.5b-instruct`; generic six-agent runtime only.

### Conditional or limited coverage — do not overclaim

- [ ] NINA Real Runtime Provenance: workflow status SUCCESS, but OpenAI-dependent runtime/IGOR steps skipped.
- [ ] Product Gate: OpenAI-dependent real six-agent and NINA→IGOR→Human Gate steps skipped.
- [ ] E2E: real OpenAI step not established; Stripe revenue gate deferred; invoice scenario is legacy JSON `/business-invoice-run`.
- [ ] Ollama CI used `qwen2.5:0.5b-instruct`, not local `qwen3.5:4b`, and did not execute B5 `invoice.verify`.

## B5 integration — completed on recovery branch

- [x] Confirm PR #2 merged into security branch, not main.
- [x] Compare historical security/IGOR branches against recovered mainline; do not cherry-pick superseded fixes wholesale.
- [x] Integrate B5 invoice PDF service into newer signed-Human-Gate mainline.
- [x] Preserve Stripe invoice-only checkout behavior.
- [x] Preserve Revolut generic `safe_expression` compatibility and route canonical invoice intents exclusively to `invoice.verify`.
- [x] Preserve NINA capability allowlist, signed execution approval, independent signed report review, PostgreSQL nonce ledger and requester-only release.
- [x] Pass PR #5 CI suite and rebase-merge to recovery branch.
- [ ] Run final exact-head CI and production/supply-chain gate on the PR from recovery to main.

## Product acceptance — still open

- [ ] Real Model A extraction quality on an original PDF using local `qwen3.5:4b`.
- [ ] Full Stripe/Revolut test-mode paid flow through signed Human Gate, `invoice.verify`, IGOR, independent signed report review and requester-only delivery.
- [ ] Reviewer preview before approval; current signed challenge binds digest but does not return report content.
- [ ] Tracked synthetic customer example artifact.
- [ ] Physical Windows/Ollama validation on the user's machine.
- [ ] Production revenue transaction; current Revenue Surface Gate explicitly reports Stripe not configured and revenue not proven.

## Security/privacy follow-ups

- [ ] Add a safe preview endpoint for report reviewers, bound to the exact report digest and independent reviewer identity; no release before signed approval.
- [ ] Redact raw task text from legacy `POST /audit` evidence; preserve a task hash/length instead.
- [ ] Decide whether tenant-wide `GET /evidence` is strictly an internal tenant-admin surface or needs requester/order filtering before any customer-facing use.
- [ ] Keep legacy `/business-invoice-run` documented as JSON-only and outside paid PDF acceptance.
- [ ] Keep `/nina-run` generic; invoice.verify must remain blocked without paid execution context.
- [ ] Confirm main branch protection, signed commits, required checks and independent reviewer. Settings were not re-verified in this session.

## Final integration into main

Do not merge to `main` until:
1. Recovery branch and registry/state/history/checklist agree on exact heads and task states.
2. Final PR targets `main` and includes the recovered historical mainline plus B5 integration.
3. Gitleaks CLI supply-chain workflow, CodeQL, PostgreSQL contract and all required exact-head workflows pass.
4. `OLA FINAL PRODUCTION GATE` validates the exact source SHA and build provenance.
5. Every skipped/optional check is explicitly accepted as a limitation, not reported as executed PASS.
6. No unexplained changed/deleted path or security regression remains.
7. Branch protection/reviewer requirements are confirmed.

## Current decision

**B5 is integrated into the recovery branch only. `main` is unchanged.** Inventory remains incomplete. The product is not yet production-ready or revenue-generating. The next controlled step is the final PR to `main` after exact-head final gates and branch governance are verified.


## Final PR #6 — Gitleaks follow-up

- [x] Review all three full-history Gitleaks findings at their exact commit/path/line.
- [x] Confirm findings are test-only placeholders: deterministic API-key pepper fixture and legacy checkout idempotency identifier; no live credential identified.
- [x] Add only the three exact fingerprints to `.gitleaksignore`.
- [x] Add a workflow assertion that the allowlist contains exactly those three fingerprints and no additional entries.
- [ ] Re-run full-history Gitleaks on the updated PR #6 head and require PASS.
- [ ] Re-run the exact-head Supply Chain Evidence Gate and final production gate.
