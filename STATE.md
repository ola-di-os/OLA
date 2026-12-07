# STATE.md

## Aktualny stan
Etykiety: **DOWÓD** = uruchomione i potwierdzone; **KOD** = inspekcja/implementacja bez realnego uruchomienia; **NIESPRAWDZONE** = brak dostępu lub wyniku.
- Gałąź: `feature/b5-paid-invoice-e2e-20261207`; kod/test SHA: `cd2d49d4d7ffb9ff07cfb465c31c8db26b87dbee`; po nim wyłącznie checkpoint dokumentacyjny `STATE.md`.
- Dla exact SHA `cd2d49d`: 10/16 workflowów PASS, 6/16 nadal w toku, 0 FAIL; Python CI push/PR i wszystkie testowe suite wymienione poniżej są PASS.
- PR #2: [B5 invoice verification](https://github.com/ola-di-os/OLA/pull/2), open Draft, nie scalony; baza `security/human-gate-postmerge-recovery-20261204`.
- Laptop/Ollama nie są dostępne temu executorowi. Replit Agent dwukrotnie nie odpowiedział; staging revision i env pozostają niesprawdzone.

## Cel i kryterium odbioru
Faktura przechodzi płatną ścieżkę OLA i kończy się raportem klienta z jawnym wynikiem zweryfikowanym przez IGOR. Odbiór wymaga realnego Model A, Stripe test E2E, istniejącego Human Gate, niezależnej akceptacji i dostarczenia raportu.

## Rejestr braków
| Identyfikator | Priorytet | Status | Dowód | Uwagi |
|---|---:|---|---|---|
| B5-P0-01 dispatch | P0 | zamknięty | full tests CI `4314be5` | `invoice.verify@1.0.0`, exclusive paid dispatch. |
| B5-P0-02 oryginalny PDF | P0 | zamknięty | 24-case mock SHA `382fbb6` | Auth upload, AES-GCM, PDF SHA, owner/tenant/version, tamper tests. |
| B5-P0-03 Model A contract | P0 | częściowy | adapter; Python CI PASS `cd2d49d` | Ollama JSON schema/derived ID; OpenAI nadal wymaga provider ID. Test fixtures dla timestampu naprawione; bez realnej faktury. |
| B5-P0-04 IGOR | P0 | częściowy | mock 24/24, IGOR 24/24 SHA `382fbb6` | Nie dowodzi jakości realnego modelu. |
| B5-P0-05 wynik w raporcie | P0 | zamknięty | `test_nina_execution_passes_final_business_result_and_context_to_igor`; CI `4314be5` | Ten sam obiekt IGOR/report + SHA-256; signing algorithm bez zmian. |
| B5-P0-06 real quality | P0 | otwarty | brak realnego przebiegu | User: smoke 1 PDF, potem 24 na lokalnej Ollamie. |
| B5-P1-01 result v1 | P1 | zamknięty | `test_invoice_verify_returns_sealed_business_result_from_original_pdf`; CI `4314be5` | Versioned contract i digest. |
| B5-P1-02 negative/source | P1 | zamknięty | full tests CI `4314be5` | Daty, formaty liczb, waluty, duplikaty, braki, VAT multi-rate. |
| B5-P1-03 paid E2E | P1 | otwarty | brak Stripe-test invoice flow | Checkout → webhook → worker → Human Gate → IGOR → reviewer → customer report; Stripe access niepotwierdzony. |
| B5-P1-04 missing currency | P1 | zamknięty | `test_igor_classifies_missing_currency_as_unresolved_not_discrepancy`; CI `4314be5` | Pusta waluta = UNRESOLVED. |
| B5-P1-05 report preview | P1 | odłożony | inspekcja `app/main.py`, `app/report_review.py` | Brak preview endpointu; wymaga osobnego zakresu. |
| B5-P1-06 spend cap | P1 | częściowy | `--max-model-calls`; Python CI PASS `cd2d49d` | Cap wywołań jest w runnerze; billing cap remote providera musi zatwierdzić operator. |
| B5-P1-07 retries/metrics | P1 | częściowy | retry tests PASS w Python CI `cd2d49d` | Helper używa `extraction` jako argumentu wejściowego, a `output` jako jawnego override; max 2 retry dla invalid JSON/schema. |
| B5-P2-01 candidate evidence ID | P2 | zamknięty | NINA/IGOR + V4 tests; CI `4314be5` | Preallocated UUID, bez cyklu hashów/zmiany envelope. |
| B5-P2-02 sample report | P2 | otwarty | generator/test; brak tracked JSON | Nie commitować dopóki nie wygenerowany z czystego checkoutu. |
| B5-P2-03 key helper/metadata | P2 | częściowy | unit tests PASS w Python CI `cd2d49d` | AES-256 helper bez pliku; rozmiar/quantization/locality z Ollama API, jeśli dostępne. |

## Co działa i ma dowód
- **DOWÓD:** mock 24/24 PDF upload→runtime→IGOR→report; 13/13 anomalii, 0 false alarms/missed/field mismatches, IGOR 24/24 (SHA `382fbb6`).
- **DOWÓD:** SHA `4314be5`: 16/16 workflows green; pełne `tests` i `contract_tests`.
- **KOD:** adapter Ollama structured JSON, derived response fingerprint, max 2 JSON retries, call cap, metadata/locality/timing.
- **KOD:** `scripts/invoice_spike_key.py` generuje klucz AES-256 w pamięci i wypisuje tylko dwa assignments PowerShell; test potwierdza brak pliku.
- **KOD:** Windows runbook, polski brief klienta i defect register oddzielają local vs remote/cloud.

## Co nie działa lub niesprawdzone
- **NIESPRAWDZONE:** qwen3.5:4b na laptopie — dowód: real spike JSON dla jednej i 24 faktur, cytaty źródłowe, pola, IGOR i metryki.
- **NIESPRAWDZONE:** real data locality/model size — dowód: report `endpoint_scope`, `source_text_leaves_machine`, model metadata.
- **NIESPRAWDZONE:** Stripe test paid E2E, PostgreSQL z `OLA_TEST_POSTGRES_URL`, pre-review report preview i versioned customer sample.
- **DOWÓD:** Naprawa czterech wcześniejszych błędów w `cd2d49d`: dwa stuby Ollama zawierają deterministyczne `created_at`; `_fake_model(extraction, **overrides)` pozwala przekazać surowe `output` bez konfliktu parametrów.
- **DOWÓD:** PASS dla exact SHA `cd2d49d`: `Python package CI push` `47800793439`, `Python package CI PR` `47800807529`, `Evidence Graph v0.1` `47800807485`, `OLA Real Runtime Stress Gate` `47800807749`, `OLA State Continuity and Stability` `47800807506`, `OLA paid-order PostgreSQL contract` `47800807514`, `Nina TDD` `47800807659`, `Nina Igor Gate` `47800807502`, `OLA Decision Evidence Gate` `47800807522`, `OLA Project Continuity Guard` `47800807682`.
- **NIESPRAWDZONE:** 6 workflowów nadal w toku dla `cd2d49d`: `OLA E2E Gate` `47800807631` (in_progress), `OLA DI-OS Product Gate` `47800807614` (in_progress), `Provenance Gate Final` `47800807504` (in_progress), `Real LLM Ollama Runtime Gate` `47800807487` (in_progress), `Provenance Mutation Gate` `47800807618` (in_progress), `OLA Local Staging Rehearsal` `47800807488` (in_progress). Obecnie 0 zakończonych FAIL. Testy integracyjne PostgreSQL mogą być pomijane, gdy `OLA_TEST_POSTGRES_URL` nie jest skonfigurowany.
- **KOD:** real prompt przekazuje tekst PDF do skonfigurowanego endpointu; loopback Ollama + lokalny non-cloud model pozostawia tekst na laptopie, OpenAI/remote/cloud wysyła go poza maszynę.

## Decyzje podjęte, których nie otwieramy ponownie
- B5 to `invoice.verify@1.0.0`; mock nigdy nie dowodzi modelowej jakości.
- Bez nowych agentów, wymiany NINA/IGOR i bez zmiany formatu ledgera.
- Retry wyłącznie dla invalid JSON/schema, maksymalnie dwa; source checks, arytmetyka i IGOR nadal blokują sprzeczne wyniki.
- Call cap domyślnie = liczba faktur; jawnie 3 dla smoke i 72 dla 24 dokumentów przy dwóch retry.
- Pierwszy model: `qwen3.5:4b`; `gemma4:12b` osobny output dir; `gemma4:cloud` tylko syntetyczne PDF-y.
- Rozbudowę magazynu, Human Gate, podpisy, nonce i report release odkładamy poza spike.

## Twarde punkty stopu
Merge, deploy, migracje, provisioning/rotacja kluczy, repo/Actions settings, Human Gate/signature/nonce/report release, real payments. Stripe wyłącznie test mode. Bez nowych agentów, wymiany NINA/IGOR, zmian ledger formatu lub zakresu. Klucze nigdy w czacie, repo, logach lub ledgerze.

## Kluczowe pliki dla bieżącego etapu
- `app/agent_runtime.py` — adapter OpenAI/Ollama, schema i response provenance.
- `app/business_runtime.py` — JSON retry, source checks, arithmetic i business result.
- `app/igor.py`, `app/igor_evidence_verifier.py` — independent verification.
- `app/document_store.py`, `app/invoice_contract.py` — PDF storage/integrity i service contract.
- `scripts/invoice_spike.py`, `scripts/invoice_spike_key.py`, `scripts/invoice_spike_fixtures.py` — runner, limits, metrics, temporary key, fixtures.
- `tests/test_invoice_runtime.py`, `test_ollama_generation_budget.py`, `test_invoice_spike.py`, `test_invoice_spike_key.py`, `test_igor_invoice_verify.py` — retry, provenance, cap, metadata, helper, IGOR.
- `docs/invoice-pilot/runbook.md`, `customer-brief-pl.md`, `limitations.md`, `defect-register.md` — runbook, client, scope and defects.

## Zależności zewnętrzne
- User Windows 11 / zgłoszony Quadro RTX 3000 6 GB / 32 GB RAM; lokalna Ollama, `ollama list`.
- `OLA_LLM_MODE=required`, `OLA_LLM_PROVIDER=ollama`, `OLA_LLM_MODEL=qwen3.5:4b`, `OLA_LLM_TIMEOUT=180`, `OLA_OLLAMA_NUM_CTX=4096`, `OLA_OLLAMA_NUM_PREDICT=1024`; optional `OLLAMA_BASE_URL` (default loopback).
- Local key helper sets `OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON`, `OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID`.
- Compare with `--model gemma4:12b` and separate output dir. Cloud mode only synthetic PDFs.
- OpenAI alternative: `OPENAI_API_KEY`, `OLA_LLM_PROVIDER=openai`, `OLA_LLM_MODEL`, provider-approved budget.
- Stripe test: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `OLA_STRIPE_PRICE_ID`; PostgreSQL: `OLA_TEST_POSTGRES_URL`. Values are never stored here.

## Następny jeden krok
Po zakończeniu ośmiu bramek CI dla SHA `cd2d49d` potwierdź wynik pełny. Jeżeli wszystkie zakończą się PASS, następnym krokiem jest lokalny smoke syntetycznego `invoice-003` na `qwen3.5:4b` z limitem 3 wywołań.

## Znane pułapki
- Mock i ogólny Ollama runtime gate nie są dowodem jakości faktur.
- queued/pending/in_progress/cancelled ≠ PASS; sprawdzaj exact SHA.
- Call cap ogranicza requests, nie billing cap remote providera.
- Timing nie obejmuje PDF upload ani metadata lookup.
- Nie zakładaj synchronizacji Replit/GitHub; potwierdzaj branch/SHA.
- Nie zmieniaj fixtures/expected pod modelowy wynik.
- Cloud model lub remote endpoint wyprowadza tekst PDF poza laptop; sprawdzaj `source_text_leaves_machine`.
