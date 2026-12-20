# OLA DI-OS — MASTER CHECKLIST

Reconciled: 2026-12-20  
Canonical repository: https://github.com/ola-di-os/OLA  
This checklist is an execution view; `.ola/continuity/registry.json` remains the task registry.

## Rules

- Historical links to `krzysztofcieciwa07-ship-it/OLA` remain provenance/recovery references, not a second canonical repository.
- Never infer completion from a merged PR or CI on a different SHA.
- Every completion requires exact SHA, exact test/workflow run, result and scope.
- Preserve NINA, IGOR, Human Gate, ledger and evidence architecture unless a separately reviewed change proves necessary.
- No production payment, deployment, migration, key provisioning or weakening of security gates during reconciliation. Stripe trials remain test mode.
- Physical Windows/Ollama actions require evidence from that machine; GitHub CI is not laptop proof.

## Repository baseline

| Item | Observed value |
|---|---|
| Canonical repo | `ola-di-os/OLA` |
| Default branch | `main` |
| `main` HEAD observed 2026-12-20 | `f0a568b61b26836e66b138fb5b8ee61f5dd112b0` |
| B5 security branch HEAD | `f67dc014d0c2ab3ff5d82bf9181ece69bd73e226` |
| B5 PR | [#2](https://github.com/ola-di-os/OLA/pull/2), closed and merged |
| PR #2 base | `security/human-gate-postmerge-recovery-20261204` |
| PR #2 head | `feature/b5-paid-invoice-e2e-20261207` |
| PR #2 head SHA | `eb54c7c027b7507a655e90962ec773996aa6c96c` |
| PR #2 merge SHA | `f67dc014d0c2ab3ff5d82bf9181ece69bd73e226` |
| `STATE.md` | Present on security branch; absent on `main` at audit time |
| `registry.json` | Present on `main`; canonical source URL corrected on this docs branch |
| `MASTER_CHECKLIST.md` | Created on this docs branch; absent on inspected security branch |

The merge of PR #2 was into the security branch, not `main`. The branch comparison against `main` showed 182 commits ahead for the B5 feature branch in the earlier audit; do not treat that count as a merge plan. The full branch graph and file-level overlap still require review.

## Exact-SHA CI evidence boundary

For merge SHA `f67dc014...`, the Actions query returned two completed successful workflows: **OLA Windows Validation** and **Python package CI**. This does not prove that every workflow listed in the PR body passed on that SHA, or that customer/runtime acceptance is complete.

The PR description identifies earlier green evidence for `382fbb6...` and later candidate SHAs with pending/queued status at the time of those notes. Re-query each exact SHA before relying on any test claim.

## Work checklist

### Continuity and recovery
- [x] Confirm canonical organization/repository/default branch.
- [x] Record exact `main` and B5 merge heads.
- [x] Confirm PR #2 merge target and SHA.
- [x] Preserve legacy repository references as provenance.
- [x] Correct registry canonical source URL without rewriting historical task links.
- [x] Create this master checklist and a dated history record.
- [ ] Reconcile all relevant branches, PRs and issues in canonical and historical repositories.
- [ ] Recover/hash-check historical artifacts not represented in the canonical repo.
- [ ] Reconcile `STATE.md`, `docs/HISTORY.md`, registry and checklist into one chronology.
- [ ] Map existing work to T1–T9 without inventing statuses or duplicating tasks.

### B5 invoice service
- [x] Confirm PR #2 merged into security branch, not `main`.
- [x] Record scope and open acceptance gates from PR description.
- [ ] Compare every B5 file with `main` and intervening security fixes.
- [ ] Review paid dispatch, document storage, Model A provenance, NINA execution boundary, IGOR, report digest, reviewer flow and Human Gate.
- [ ] Run required tests on the exact proposed integration SHA.
- [ ] Verify real local Model A extraction quality on the user's Windows/Ollama machine.
- [ ] Verify complete Stripe test-mode path through existing Human Gate, IGOR, independent report review and customer delivery.
- [ ] Resolve reviewer preview before approval.
- [ ] Track a synthetic customer example artifact.
- [ ] Ensure PostgreSQL contract tests execute against a configured test database; skipped tests are not PASS.

### Existing registered work — authoritative states remain in registry

- [ ] OLA-CONT-001 — durable task ledger, duplicate prevention, project instructions.
- [ ] OLA-CONT-002 — full task/artifact/history/runtime reconciliation.
- [ ] OLA-RELEASE-001 — supply-chain, independent IGOR, source binding and approval gates.
- [ ] OLA-GOV-001 — protected `main`, signed commits, required checks and independent review.
- [ ] OLA-EVIDENCE-002 — hash-chain v2 identity/type binding and independent migration verification.
- [ ] OLA-IGOR-002 — mixed source/provider/model provenance rejection.
- [ ] OLA-RUNTIME-002 — six-agent runtime and persistent evidence checkpoint inventory.
- [ ] OLA-AURORA-002 — existing AURORA ZBook API/Ollama live proof.
- [ ] OLA-REVENUE-002 — real Stripe payment-to-evidence transaction.
- [ ] OLA-RELEASE-002 — reconcile staged release candidates #102/#103/#105/#106/#107.

## Gate for application integration into main

Do not integrate application code until:
1. Exact source branch/SHA is fixed.
2. Every changed/deleted path has a reviewed disposition.
3. No unexplained regression or duplicate implementation remains.
4. Human Gate/security invariants are preserved and tested.
5. Required checks run on the exact candidate SHA; pending, skipped, cancelled and missing checks are not PASS.
6. Required security/contract tests cannot be silently omitted by path filters.
7. Registry, state, history and checklist agree on branch, PR, SHA and status.
8. The PR separates proven behavior, mocks, local-only evidence and open gates.

## Current decision

**Inventory remains INCOMPLETE. Application integration into `main` is NOT yet supported by evidence.** The next engineering task is branch/PR/file-level reconciliation beginning with the security branch and B5 ancestry. This branch is continuity-documentation-only; it changes no application code, schema, Human Gate, signing, nonce, report release, Stripe behavior or deployment.
