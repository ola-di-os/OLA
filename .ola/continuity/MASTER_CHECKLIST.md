# OLA DI-OS — MASTER CHECKLIST

Last reconciled: 2026-12-20  
Canonical repository: https://github.com/ola-di-os/OLA  
Working branch: `recovery/continuity-reconcile-20261220`

## Operating rules

- This checklist is an execution view; `.ola/continuity/registry.json` remains the task registry.
- Historical references to `krzysztofcieciwa07-ship-it/OLA` are retained as provenance/recovery sources, not as a second canonical repository.
- Never infer completion from a PR being closed/merged or from CI on a different SHA.
- Every completion requires exact commit SHA, exact test/workflow run, result, and scope.
- Do not replace NINA, IGOR, Human Gate, ledger, or evidence architecture without a separately verified need.
- No production payment, deployment, migration, key provisioning, or weakening of security gates during reconciliation.
- Any Stripe exercise must remain in test mode. Physical Windows/Ollama actions require evidence from the user's machine and cannot be claimed from GitHub CI.

## Verified repository baseline (2026-12-20)

| Item | Observed value | Meaning |
|---|---|---|
| Repository | `ola-di-os/OLA` | Canonical |
| Default branch | `main` | Release/integration target |
| `main` HEAD | `f0a568b61b26836e66b138fb5b8ee61f5dd112b0` | Observed baseline |
| Security branch HEAD | `f67dc014d0c2ab3ff5d82bf9181ece69bd73e226` | Contains merge commit for B5 PR #2 |
| B5 PR | [#2](https://github.com/ola-di-os/OLA/pull/2) | Closed, merged |
| B5 PR base | `security/human-gate-postmerge-recovery-20261204` | Not `main` |
| B5 merge commit | `f67dc014d0c2ab3ff5d82bf9181ece69bd73e226` | Exact merge SHA |
| `STATE.md` | Present on security branch; absent on `main` | Continuity divergence |
| `registry.json` | Present on `main`; old source URL corrected on this recovery branch | Keep historical links |
| `MASTER_CHECKLIST.md` | Not found on inspected security branch | Created on this recovery branch |

Comparison previously returned 182 commits ahead for B5 feature branch against `main`; do not treat that count as a merge plan. The exact branch ancestry and file-level overlap must be reconciled before integration.

## CI evidence boundary

For merge commit `f67dc014...`, GitHub Actions reported two completed successful workflows: **OLA Windows Validation** and **Python package CI**. This does not establish that every workflow listed in the PR body passed on the merge SHA, nor that the latest B5 code candidate passed all gates.

The PR description records earlier green evidence for exact SHA `382fbb6...`, and later candidates `a6d87ec...`, `037ca668...`, `b04cb6d...`, `15b9f5b...`, and `604ba49...` with pending/queued evidence at the time of those notes. Re-query exact-SHA workflow runs before using any of those results as acceptance evidence.

## Reconciliation work

### Repository and continuity
- [x] Confirm organization/repository identity and default branch.
- [x] Record exact `main` and security-branch heads.
- [x] Confirm B5 PR #2 merge target and merge SHA.
- [x] Preserve legacy repository references as historical provenance.
- [x] Update registry canonical source URL on this recovery branch without changing historical task links.
- [x] Create this checklist on the recovery branch.
- [ ] Reconcile the complete branch graph and all relevant PRs/issues from canonical and historical repositories.
- [ ] Recover and hash-check any historical artifacts/archives not represented in the canonical repository.
- [ ] Reconcile `STATE.md`, `docs/HISTORY.md`, registry, checklist and PR metadata into one consistent chronology.
- [ ] Map existing task IDs to the project's T1–T9 control scheme without inventing statuses or duplicating tasks.

### B5 invoice verification
- [x] Confirm B5 PR #2 is merged to the security branch, not `main`.
- [x] Record declared implementation scope and explicit open acceptance gates from PR description.
- [ ] Compare every B5 changed file against `main` and all intervening security fixes.
- [ ] Review exact source for paid dispatch, document storage, Model A provenance, NINA execution boundary, IGOR verification, report digest, reviewer flow and Human Gate.
- [ ] Re-run CI for the exact proposed integration SHA.
- [ ] Verify real local Model A extraction quality on the user's Windows/Ollama machine; synthetic fixtures are not a substitute.
- [ ] Verify complete Stripe test-mode paid flow through existing Human Gate, IGOR, independent report review and customer delivery.
- [ ] Resolve reviewer preview before approval.
- [ ] Produce and track a clearly synthetic customer example artifact.
- [ ] Confirm PostgreSQL contract tests actually execute with the required test database; skipped tests are not PASS.

### Existing registered work — status preserved, not re-audited here

The authoritative states and scope notes remain in `.ola/continuity/registry.json`. These entries are not marked complete by this checklist:

- [ ] OLA-CONT-001 — durable task ledger, duplicate prevention, project instructions.
- [ ] OLA-CONT-002 — full task/artifact/history/runtime reconciliation.
- [ ] OLA-RELEASE-001 — supply-chain, independent IGOR, source binding and approval gates.
- [ ] OLA-GOV-001 — enforced protected `main`, signed commits, required checks and independent review.
- [ ] OLA-EVIDENCE-002 — hash-chain v2 identity/type binding and independent migration verification.
- [ ] OLA-IGOR-002 — mixed source/provider/model provenance rejection.
- [ ] OLA-RUNTIME-002 — six-agent runtime and persistent evidence checkpoint inventory.
- [ ] OLA-AURORA-002 — existing AURORA ZBook API/Ollama live proof.
- [ ] OLA-REVENUE-002 — real Stripe payment-to-evidence transaction.
- [ ] OLA-RELEASE-002 — reconcile staged release candidates #102/#103/#105/#106/#107.

## Integration gates

No integration PR to `main` until all are true:

1. Exact source branch and SHA are fixed and recorded.
2. File-level diff is reviewed; every changed/deleted path has an explained disposition.
3. No unexplained regression or duplicate implementation remains.
4. Security invariants and Human Gate behavior are unchanged or separately approved and proven.
5. Tests run on the exact candidate SHA; skipped, pending, cancelled and missing checks are not PASS.
6. CI path filters cannot silently omit required contract/security tests for relevant changes.
7. Registry, `STATE.md`, history and checklist agree on branch, PR, SHA and status.
8. The PR describes what is proven, what is mocked, what is local-only, and what remains open.

## Current decision

**Inventory is NOT complete. Integration into `main` is NOT yet authorized by evidence.** The next work item is branch/PR/file-level reconciliation, starting with the security branch and B5 ancestry. This recovery branch is documentation-only at this point; no application code, database schema, Human Gate, signing, nonce, report release, Stripe behavior, or deployment was changed.
