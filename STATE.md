# STATE.md

## Aktualny stan
Etykiety: **DOWÓD** = uruchomione i potwierdzone; **KOD** = inspekcja/implementacja bez realnego uruchomienia; **NIESPRAWDZONE** = brak dostępu lub wyniku.
- Gałąź: `feature/b5-paid-invoice-e2e-20261207`; HEAD oceniony przez CI: `39c8843863f8aeca9af8cb45f0dc7fdf585c29ca` (checkpoint STATE-only).
- Ostatni pełny PASS: `4314be5ea2e87123bb25d8c59a6744e5a78cbece`, 16/16 workflowów (15 PR + push Python CI); `pytest -q tests` i `pytest -q contract_tests` PASS.
- Kod/test candidate: `15b9f5bc0221049d77558a8cd3af12fa98fb84a9`; workflowy uruchomione dla HEAD `39c884`: PR 11/15 PASS, 4/15 FAIL; push `Python package CI` FAIL. Pięć nieudanych runów powtarza ten sam zestaw 4 błędów testowych; szczegóły w sekcji „Co nie działa lub niesprawdzone”.
- PR #2: [B5 invoice verification](https://github.com/ola-di-os/OLA/pull/2), open Draft, nie scalony; baza `security/human-gate-postmerge-recovery-20261204`.
- Laptop/Ollama nie są dostępne temu executorowi. Replit Agent dwukrotnie nie odpowiedział; staging revision i env pozostają niesprawdzone.

## Cel i kryterium odbioru
Faktura przechodzi płatną ścieżkę OLA i kończy się raportem klienta z jawnym wynikiem zweryfikowanym przez IGOR. Odbiór wymaga realnego Model A, Stripe test E2E, istniejącego Human Gate, niezależnej akceptacji i dostarczenia raportu.

## Rejestr braków
| Identyfikator | Priorytet | Status | Dowód | Uwagi |
|---|---:|---|---|---|
| B5-P0-01 dispatch | P0 | zamknięty | full tests CI `4314be5` | `invoice.verify@1.0.0`, exclusive paid dispatch. |
| B5-P0-02 oryginalny PDF | P0 | zamknięty | 24-case mock SHA `382fbb6` | Auth upload, AES-GCM, PDF SHA, owner/tenant/version, tamper tests. |
| B5-P0-03 Model A contract | P0 | częściowy | adapter; CI FAIL dla HEAD `39c884` | Ollama JSON schema/derived ID; OpenAI nadal wymaga provider ID. Test doubles bez `created_at`; bez realnej faktury. |
| B5-P0-04 IGOR | P0 | częściowy | mock 24/24, IGOR 24/24 SHA `382fbb6` | Nie dowodzi jakości realnego modelu. |
| B5-P0-05 wynik w raporcie | P0 | zamknięty | `test_nina_execution_passes_final_business_result_and_context_to_igor`; CI `4314be5` | Ten sam obiekt IGOR/report + SHA-256; signing algorithm bez zmian. |
| B5-P0-06 real quality | P0 | otwarty | brak realnego przebiegu | User: smoke 1 PDF, potem 24 na lokalnej Ollamie. |
| B5-P1-01 result v1 | P1 | zamknięty | `test_invoice_verify_returns_sealed_business_result_from_original_pdf`; CI `4314be5` | Versioned contract i digest. |
| B5-P1-02 negative/source | P1 | zamknięty | full tests CI `4314be5` | Daty, formaty liczb, waluty, duplikaty, braki, VAT multi-rate. |
| B5-P1-03 paid E2E | P1 | otwarty | brak Stripe-test invoice flow | Checkout → webhook → worker → Human Gate → IGOR → reviewer → customer report; Stripe access niepotwierdzony. |
| B5-P1-04 missing currency | P1 | zamknięty | `test_igor_classifies_missing_currency_as_unresolved_not_discrepancy`; CI `4314be5` | Pusta waluta = UNRESOLVED. |
| B5-P1-05 report preview | P1 | odłożony | inspekcja `app/main.py`, `app/report_review.py` | Brak preview endpointu; wymaga osobnego zakresu. |
| B5-P1-06 spend cap | P1 | częściowy | `--max-model-calls`; suite CI FAIL `39c884` | Cap wywołań jest w runnerze; billing cap remote providera musi zatwierdzić operator. |
| B5-P1-07 retries/metrics | P1 | częściowy | retry tests dodane, ale CI FAIL `39c884` | Dwa testy retry wywołują `_fake_model` z `output` dwukrotnie; max 2 retry tylko dla invalid JSON/schema. |
| B5-P2-01 candidate evidence ID | P2 | zamknięty | NINA/IGOR + V4 tests; CI `4314be5` | Preallocated UUID, bez cyklu hashów/zmiany envelope. |
| B5-P2-02 sample report | P2 | otwarty | generator/test; brak tracked JSON | Nie commitować dopóki nie wygenerowany z czystego checkoutu. |
| B5-P2-03 key helper/metadata | P2 | częściowy | key-helper i metadata tests dodane; pełna suite CI FAIL `39c884` | AES-256 helper bez pliku; rozmiar/quantization/locality z Ollama API, jeśli dostępne. |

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
- **DOWÓD:** CI dla HEAD `39c8843863f8`: PR 11/15 PASS, 4/15 FAIL; push `Python package CI` FAIL. Runy: Product Gate `47789206049`, E2E `47789206207`, PR Python CI `47789206230`, Evidence Graph `47789206139`, push Python CI `47789191874`.
- **DOWÓD:** 4 powtarzające się błędy testowe: `test_ollama_remote_https_uses_explicitly_allowlisted_host` i `test_live_ollama_planner_uses_json_format_and_sufficient_token_budget` — testowe odpowiedzi Ollama nie mają `created_at`; dwa testy retry w `test_invoice_runtime.py` — `_fake_model()` dostaje `output` więcej niż raz. Instalacja zależności i lint przechodzą; testy blokują dalsze kroki. PostgreSQL integration tests są pomijane bez `OLA_TEST_POSTGRES_URL`.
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
Najpierw popraw wyłącznie test doubles: dodaj `created_at` do dwóch odpowiedzi Ollama i usuń podwójny argument `output` w dwóch testach retry; uruchom pełne testy i CI. Dopiero po zielonym CI uruchom na laptopie syntetyczny `invoice-003` na `qwen3.5:4b` z limitem 3 wywołań.

## Znane pułapki
- Mock i ogólny Ollama runtime gate nie są dowodem jakości faktur.
- queued/pending/in_progress/cancelled ≠ PASS; sprawdzaj exact SHA.
- Call cap ogranicza requests, nie billing cap remote providera.
- Timing nie obejmuje PDF upload ani metadata lookup.
- Nie zakładaj synchronizacji Replit/GitHub; potwierdzaj branch/SHA.
- Nie zmieniaj fixtures/expected pod modelowy wynik.
- Cloud model lub remote endpoint wyprowadza tekst PDF poza laptop; sprawdzaj `source_text_leaves_machine`.
