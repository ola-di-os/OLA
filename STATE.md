# STATE.md

## Aktualny stan
Etykiety: **DOWÓD** = uruchomione; **KOD** = implementacja/testy CI; **NIESPRAWDZONE** = brak wyniku na środowisku docelowym.
- Repo: `ola-di-os/OLA`; branch `feature/b5-paid-invoice-e2e-20261207`; PR #2 **open Draft**, nie scalony.
- Kod/test SHA: `a54f02140911f6081637cbf0ff75808a292b0150`. Późniejsze commity zmieniają wyłącznie dokumentację.
- **DOWÓD:** 16/16 workflowów PR + 2/2 push PASS; 19/19 individual check runs PASS, 0 FAIL/pending. PR IDs: `47832319051`, `47832318442`, `47832318932`, `47832318801`, `47832318499`, `47832318637`, `47832318772`, `47832318470`, `47832318335`, `47832318392`, `47832318485`, `47832318495`, `47832318553`, `47832318419`, `47832318563`, `47832318506`; push: `47832300495`, `47832300412`.
- **DOWÓD:** Windows/Linux Python CI, Windows PowerShell parser, E2E, provenance, staging rehearsal, stress i general Ollama Runtime Gate PASS.
- Ograniczenia: Product Gate pominął real six-agent runtime i NINA→IGOR→Human Gate; E2E pominął real OpenAI i osobny real-task six-agent. Controlled invoice business E2E PASS ≠ local Model A quality proof. GitHub Windows ≠ laptop.

## Cel i kryterium odbioru
Oryginalny PDF → `invoice.verify@1.0.0` → realny Model A → source/math checks → IGOR → raport → reviewer → klient. CI/mock nie wystarczą; wymagane są lokalny real-model proof i pełny Stripe test E2E.

## Rejestr braków
| ID | Priorytet | Status | Dowód / warunek |
|---|---:|---|---|
| B5-P0-01 dispatch | P0 | zamknięty | Exclusive paid dispatch; CI `a54f021`. |
| B5-P0-02 PDF integrity | P0 | zamknięty w mock | Auth upload, AES-GCM, PDF SHA, owner/tenant/version, tamper; mock `382fbb6`. |
| B5-P0-03 Model A | P0 | częściowy | Structured JSON, prompt digest, provider/model, response ID; Ollama derived fingerprint. Lokalny invoice run otwarty. |
| B5-P0-04 IGOR | P0 | częściowy | Mock 24/24; real-model output quality otwarta. |
| B5-P0-05 wynik raportu | P0 | zamknięty kod/test | Ten sam result na granicy IGOR i w raporcie, digest; CI `a54f021`. |
| B5-P0-06 real quality | P0 | **OTWARTY** | Użytkownik: smoke `invoice-003`, potem 24 przypadki. |
| B5-P1-03 paid E2E | P1 | **OTWARTY** | Stripe test → worker → Human Gate → IGOR → reviewer → delivery. |
| B5-P1-05 report preview | P1 | **OTWARTY** | Brak preview przed review. |
| B5-P1-06 spend cap | P1 | częściowy | Request cap działa; remote billing cap zewnętrzny. |
| B5-P1-07 retries/metrics | P1 | częściowy | Max 2 JSON/schema retry; lokalna jakość nieznana. |
| B5-P2-01 candidate ID | P2 | zamknięty | UUID/V4/NINA/IGOR tests; ledger envelope bez zmian. |
| B5-P2-02 sample report | P2 | **OTWARTY** | Syntetyczny sample nie jest tracked artefaktem. |
| B5-P2-03 key/wrapper | P2 | częściowy | In-memory test key, PS wrapper i parser CI; laptop nieprzetestowany. |

## Co działa i ma dowód
- **DOWÓD:** mock 24/24 PDF upload→encrypted store→runtime→IGOR→report; 13/13 anomalii, 0 false alarms/missed/field mismatches, IGOR 24/24 (`382fbb6`). Mock ≠ LLM quality.
- **DOWÓD:** `a54f021`: 16/16 PR + 2/2 push; Windows suites, PowerShell parser, Linux tests, E2E/provenance/staging/stress i Ollama general runtime gates PASS.
- **KOD + CI:** Ollama strict extraction schema. Brak/pusta `message.content` lub brak `created_at` blokuje; ID `ollama:derived:` jest fingerprintem z provider/model/timestamp/output, nie provider-issued ID. OpenAI nadal wymaga własnego `provider_response_id`.
- **KOD + CI:** invoice defaults timeout 180, context 4096, predict 1024; max 2 retry tylko invalid JSON/schema; source/math/IGOR nadal blokują.
- **KOD + CI:** hard model-call cap; report mode/provider/model/locality, calls/retries, timing per invoice + average/max; case report cytowania: status/count/errors.
- **KOD + CI:** helper generuje testowy 256-bit key w pamięci, bez pliku. `run_invoice_spike.ps1` sprawdza lokalny model/daemon, odrzuca cloud, uruchamia smoke i drukuje redacted summary; przy wyjściu odtwarza env.

## Co nie działa lub niesprawdzone
- **NIESPRAWDZONE:** `qwen3.5:4b` na fizycznym Windows 11 / Quadro RTX 3000 6 GB / 32 GB RAM; brak lokalnego smoke i 24-case run.
- **NIESPRAWDZONE:** lokalność i metadata na fizycznym laptopie; oczekuj `endpoint_scope=local_endpoint` i `source_text_leaves_machine=false`.
- **NIESPRAWDZONE:** pełny Stripe paid E2E, reviewer preview, customer sample; PostgreSQL integration wymaga `OLA_TEST_POSTGRES_URL`.
- General Ollama Runtime Gate i controlled E2E nie dowodzą jakości invoice Model A na laptopie.

## Decyzje podjęte, których nie otwieramy ponownie
- B5 = `invoice.verify@1.0.0`; mock nigdy nie dowodzi model quality.
- Bez nowych agentów, wymiany NINA/IGOR, dashboard rebuild ani ledger format changes.
- Max 2 retry wyłącznie invalid JSON/schema; nie zmieniać fixtures/expected pod output modelu.
- Pierwszy model `qwen3.5:4b`; `gemma4:12b` osobny output dir; `gemma4:cloud` tylko syntetyczne PDF-y i jest odrzucany przez wrapper.
- Dobry 4B wynik na syntetykach nie dowodzi jakości realnych faktur/docelowego modelu; zły może oznaczać ograniczenie modelu/promptu, nie wadę koncepcji.

## Twarde punkty stopu
Bez merge, deploy, migracji, provisioning/rotacji kluczy, zmian repo/Actions, Human Gate/podpisów/nonce/report release i real payments. Stripe wyłącznie test mode. Bez nowych agentów, NINA/IGOR replacement i ledger changes. Klucze nigdy w czacie/repo/logach/ledgerze. Helper key jest test-only, nie produkcyjny.

## Kluczowe pliki dla bieżącego etapu
- `app/agent_runtime.py`, `app/business_runtime.py` — adapter, proweniencja, schema, retry, source/math checks.
- `app/igor.py`, `app/igor_evidence_verifier.py` — IGOR.
- `scripts/invoice_spike.py`, `scripts/invoice_spike_key.py`, `scripts/run_invoice_spike.ps1` — runner, cap, metryki, test key, smoke.
- `tests/test_ollama_generation_budget.py`, `test_invoice_runtime.py`, `test_invoice_spike.py`, `test_invoice_spike_powershell.py`, `test_invoice_spike_key.py`.
- `docs/invoice-pilot/runbook.md`, `customer-brief-pl.md`, `defect-register.md`.

## Zależności zewnętrzne
- Windows 11 + lokalna Ollama; pierwszy tag `qwen3.5:4b`; alternatywy lokalne: `phi3:mini`, `gemma4:12b`. Wrapper akceptuje jawne lokalne tagi.
- Default loopback `127.0.0.1:11434`; timeout 180, context 4096, predict 1024. Wrapper nie pobiera modeli.
- Stripe test: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `OLA_STRIPE_PRICE_ID`; PostgreSQL: `OLA_TEST_POSTGRES_URL`. Wartości poza STATE.

## Następny jeden krok
Na fizycznym laptopie uruchom synthetic `invoice-003`:
`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\run_invoice_spike.ps1`.
Prześlij wyłącznie redacted summary: provider/model, endpoint/locality, calls/retries, mismatch, citation status/count/errors, IGOR, fully_correct i czas. Bez PDF, cytatów, klucza ani surowego raportu.

## Znane pułapki
- Pending/in_progress/cancelled ≠ PASS; licz wyłącznie exact-SHA completed success.
- GitHub Windows ≠ fizyczny laptop/GPU/Ollama.
- General Ollama gate i controlled business E2E ≠ invoice Model A quality.
- Request cap ≠ provider billing cap.
- Timing obejmuje runtime+IGOR+report; wyklucza PDF upload i metadata lookup.
- Nie zakładać synchronizacji Replit/GitHub; potwierdzić branch/SHA.
- Remote/cloud wyprowadza tekst PDF poza laptop; potwierdzać endpoint/locality w raporcie.


## Reconciliation update — 2026-12-20 (supersedes stale PR-state statements above)

- Canonical repository is `ola-di-os/OLA`; `main` was observed at `f0a568b61b26836e66b138fb5b8ee61f5dd112b0`.
- B5 PR #2 is **closed and merged**, not an open Draft. GitHub reports its base branch as `security/human-gate-postmerge-recovery-20261204`, head branch `feature/b5-paid-invoice-e2e-20261207`, head SHA `eb54c7c027b7507a655e90962ec773996aa6c96c`, and merge commit `f67dc014d0c2ab3ff5d82bf9181ece69bd73e226`.
- The security branch was observed at that merge commit. Therefore B5 is not thereby integrated into `main`.
- GitHub Actions queried for merge commit `f67dc014...` returned two completed successful workflows: OLA Windows Validation and Python package CI. This result is limited to those workflows and that exact merge SHA; it does not retroactively validate every workflow listed in the PR body or prove runtime/customer acceptance.
- The PR description explicitly leaves open: real Model A invoice extraction quality, complete Stripe test-mode paid flow through existing Human Gate and independent report review, reviewer preview, tracked synthetic customer example, and physical Windows/Ollama validation.
- The registry's `bootstrap_inventory_incomplete` remains `true`. Historical links to `krzysztofcieciwa07-ship-it/OLA` are retained as provenance/recovery references; canonical repository metadata has been corrected on the recovery branch.
- This update records repository evidence only. No application code, database schema, Human Gate, signing, nonce, report release, Stripe behavior, migration, production payment, or deployment was changed.
- Current recovery branch: `recovery/continuity-reconcile-20261220`. Its initial changes are continuity documentation only. Integration into `main` remains gated on complete branch/file reconciliation and exact-SHA validation.
