# STATE.md

## Aktualny stan
Etykiety: **DOWÓD** = uruchomione i potwierdzone; **KOD** = inspekcja/implementacja bez realnego uruchomienia; **NIESPRAWDZONE** = brak dostępu lub wyniku.
- Gałąź: `feature/b5-paid-invoice-e2e-20261207`; aktualny kod/test SHA: `1bc1c37347652f97346f185ecdecf45fa01c0749`.
- **DOWÓD: 16/16 workflowów PR PASS** i **2/2 workflowów push PASS** dla dokładnego SHA `1bc1c37` (18/18 razem). 16 PR obejmuje Windows Validation; Python Package CI i Windows Validation przeszły zarówno na push, jak i PR.
- CI: Python 3.12; Windows runner `windows-latest` — pełne `pytest -q tests`, `pytest -q contract_tests` i lint PASS. Linux Python CI także PASS.
- PR #2: [B5 invoice verification](https://github.com/ola-di-os/OLA/pull/2), open Draft, nie scalony; baza `security/human-gate-postmerge-recovery-20261204`.
- Windows CI używa GitHub-hosted runnera, nie lokalnego laptopa. Lokalny Windows/Ollama/Quadro nie są dostępne temu executorowi.

## Cel i kryterium odbioru
Faktura przechodzi płatną ścieżkę OLA i kończy się raportem klienta z jawnym wynikiem zweryfikowanym przez IGOR. Odbiór wymaga realnego Model A, Stripe test E2E, istniejącego Human Gate, niezależnej akceptacji i dostarczenia raportu.

## Rejestr braków
| Identyfikator | Priorytet | Status | Dowód | Uwagi |
|---|---:|---|---|---|
| B5-P0-01 dispatch | P0 | zamknięty | full CI `1bc1c37`, 16/16 PR | `invoice.verify@1.0.0`, exclusive paid dispatch. |
| B5-P0-02 oryginalny PDF | P0 | zamknięty | 24-case mock SHA `382fbb6` | Auth upload, AES-GCM, PDF SHA, owner/tenant/version, tamper tests. |
| B5-P0-03 Model A contract | P0 | częściowy | CI `1bc1c37`, 18/18 runs | Structured Ollama JSON, derived response fingerprint; OpenAI nadal wymaga provider ID. Brak realnego invoice run. |
| B5-P0-04 IGOR | P0 | częściowy | mock 24/24, IGOR 24/24 SHA `382fbb6` | Nie dowodzi jakości realnego modelu. |
| B5-P0-05 wynik w raporcie | P0 | zamknięty | `test_nina_execution_passes_final_business_result_and_context_to_igor`; CI `1bc1c37` | Ten sam obiekt IGOR/report + SHA-256; signing algorithm bez zmian. |
| B5-P0-06 real quality | P0 | otwarty | brak realnego przebiegu | User: smoke 1 PDF, potem 24 na lokalnej Ollamie. |
| B5-P1-01 result v1 | P1 | zamknięty | `test_invoice_verify_returns_sealed_business_result_from_original_pdf`; CI `1bc1c37` | Versioned contract i digest. |
| B5-P1-02 negative/source | P1 | zamknięty | full CI `1bc1c37` | Daty, formaty liczb, waluty, duplikaty, braki, VAT multi-rate. |
| B5-P1-03 paid E2E | P1 | otwarty | brak Stripe-test invoice flow | E2E Gate kontroluje runtime/invoice, ale pełna ścieżka Stripe checkout → Human Gate → reviewer → customer delivery nadal nieudowodniona. |
| B5-P1-04 missing currency | P1 | zamknięty | `test_igor_classifies_missing_currency_as_unresolved_not_discrepancy`; CI `1bc1c37` | Pusta waluta = UNRESOLVED. |
| B5-P1-05 report preview | P1 | odłożony | inspekcja `app/main.py`, `app/report_review.py` | Brak preview endpointu; wymaga osobnego zakresu. |
| B5-P1-06 spend cap | P1 | częściowy | `--max-model-calls`; CI `1bc1c37` | Cap wywołań działa; billing cap remote providera musi zatwierdzić operator. |
| B5-P1-07 retries/metrics | P1 | częściowy | retry/exhaustion/cap tests PASS w CI `1bc1c37` | Max 2 retry tylko dla invalid JSON/schema; lokalna jakość Model A nadal otwarta. |
| B5-P2-01 candidate evidence ID | P2 | zamknięty | NINA/IGOR + V4 tests; CI `1bc1c37` | Preallocated UUID, bez cyklu hashów/zmiany envelope. |
| B5-P2-02 sample report | P2 | otwarty | generator/test; brak tracked JSON | Nie commitować dopóki nie wygenerowany z czystego checkoutu. |
| B5-P2-03 key helper/metadata | P2 | częściowy | helper + metadata tests PASS w CI `1bc1c37` | AES-256 helper bez pliku; rozmiar/quantization/locality z Ollama API, jeśli dostępne. |

## Co działa i ma dowód
- **DOWÓD:** mock 24/24 PDF upload→runtime→IGOR→report; 13/13 anomalii, 0 false alarms/missed/field mismatches, IGOR 24/24 (SHA `382fbb6`).
- **DOWÓD:** exact SHA `1bc1c37`: 16/16 PR workflowów PASS i 2/2 push workflowów PASS. Run IDs PR: `47802949080`, `47802949120`, `47802948818`, `47802949036`, `47802948720`, `47802948744`, `47802948801`, `47802948691`, `47802948800`, `47802948847`, `47802949101`, `47802949886`, `47802949043`, `47802948783`, `47802948729`, `47802948869`. Push: `47802938128`, `47802937600`.
- **DOWÓD:** Windows Validation (run `47802948869` PR, `47802937600` push): install, critical lint, pełne `tests` i `contract_tests` PASS. W `tests` 13 testów PostgreSQL pominiętych, bo `OLA_TEST_POSTGRES_URL` nie było skonfigurowane.
- **DOWÓD:** Windows portability fix: `tests/test_team_dashboard.py` przekazuje skrypt do Node z `encoding="utf-8"`; usunięto `UnicodeEncodeError` na polskim znaku `ź` wynikający z domyślnego cp1252. Nie zmieniano dashboardu ani logiki produkcyjnej.
- **KOD:** adapter Ollama structured JSON, derived response fingerprint, max 2 JSON retries, call cap, metadata/locality/timing.
- **KOD:** `scripts/invoice_spike_key.py` generuje klucz AES-256 w pamięci i wypisuje tylko dwa assignments PowerShell; nie zapisuje pliku.
- **KOD:** Windows runbook, polski brief klienta i defect register oddzielają local vs remote/cloud.

## Co nie działa lub niesprawdzone
- **NIESPRAWDZONE:** qwen3.5:4b na fizycznym laptopie — brak realnego spike dla 1 i 24 faktur, cytatów źródłowych, pól, IGOR i metryk.
- **NIESPRAWDZONE:** rzeczywista lokalność danych i rozmiar modelu z laptopa — raport `endpoint_scope`, `source_text_leaves_machine`, model metadata.
- **NIESPRAWDZONE:** pełny Stripe test paid E2E, PostgreSQL-specific tests bez `OLA_TEST_POSTGRES_URL`, pre-review report preview i versioned customer sample.
- **DOWÓD:** na poprzednim Windows runie `47802506441` znaleziono cp1252/UTF‑8 w teście Node; poprawiono w `1bc1c37`, a ponowny Windows push/PR przeszedł.
- **KOD:** local non-cloud Ollama na loopback trzyma tekst PDF na laptopie; OpenAI/remote/cloud wysyła go poza maszynę.

## Decyzje podjęte, których nie otwieramy ponownie
- B5 to `invoice.verify@1.0.0`; mock nigdy nie dowodzi modelowej jakości.
- Bez nowych agentów, wymiany NINA/IGOR i bez zmiany formatu ledgera.
- Retry wyłącznie dla invalid JSON/schema, maksymalnie dwa; source checks, arytmetyka i IGOR nadal blokują sprzeczne wyniki.
- Call cap domyślnie = liczba faktur; jawnie 3 dla smoke i 72 dla 24 dokumentów przy dwóch retry.
- Pierwszy model: `qwen3.5:4b`; `gemma4:12b` osobny output dir; `gemma4:cloud` tylko syntetyczne PDF-y.
- Rozbudowę magazynu, Human Gate, podpisy, nonce i report release odkładamy poza spike.

## Twarde punkty stopu
Merge, deploy, migracje, provisioning/rotacja kluczy, zmiany repo/Actions settings, Human Gate/signature/nonce/report release i real payments. Stripe wyłącznie test mode. Bez nowych agentów, wymiany NINA/IGOR, zmian ledger formatu lub zakresu. Klucze nigdy w czacie, repo, logach lub ledgerze.

## Kluczowe pliki dla bieżącego etapu
- `app/agent_runtime.py` — adapter OpenAI/Ollama, schema i response provenance.
- `app/business_runtime.py` — JSON retry, source checks, arithmetic i business result.
- `app/igor.py`, `app/igor_evidence_verifier.py` — independent verification.
- `app/document_store.py`, `app/invoice_contract.py` — PDF storage/integrity i service contract.
- `scripts/invoice_spike.py`, `scripts/invoice_spike_key.py`, `scripts/invoice_spike_fixtures.py` — runner, limits, metrics, temporary key, fixtures.
- `tests/test_invoice_runtime.py`, `test_ollama_generation_budget.py`, `test_invoice_spike.py`, `test_invoice_spike_key.py`, `test_igor_invoice_verify.py`, `test_team_dashboard.py` — invoice, provenance, retries, cap, metadata, Windows UTF‑8.
- `docs/invoice-pilot/runbook.md`, `customer-brief-pl.md`, `limitations.md`, `defect-register.md` — runbook, client, scope and defects.

## Zależności zewnętrzne
- Windows 11 / zgłoszony Quadro RTX 3000 6 GB / 32 GB RAM; lokalna Ollama i model `qwen3.5:4b` wymagają testu na fizycznym urządzeniu.
- `OLA_LLM_MODE=required`, `OLA_LLM_PROVIDER=ollama`, `OLA_LLM_MODEL=qwen3.5:4b`, `OLA_LLM_TIMEOUT=180`, `OLA_OLLAMA_NUM_CTX=4096`, `OLA_OLLAMA_NUM_PREDICT=1024`; optional `OLLAMA_BASE_URL` (default loopback).
- Local key helper sets `OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON`, `OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID`.
- Compare with `--model gemma4:12b` and separate output dir. Cloud mode only synthetic PDFs.
- Stripe test: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `OLA_STRIPE_PRICE_ID`; PostgreSQL: `OLA_TEST_POSTGRES_URL`. Values are never stored here.

## Następny jeden krok
Na fizycznym laptopie uruchom syntetyczny `invoice-003` na lokalnej `qwen3.5:4b` z limitem 3 wywołań, a następnie prześlij wyłącznie podsumowanie liczbowe bez PDF-ów i kluczy.

## Znane pułapki
- Mock i ogólny Ollama runtime gate nie są dowodem jakości faktur.
- Runy pending/in_progress/cancelled ≠ PASS; sprawdzaj exact SHA.
- Windows GitHub-hosted runner ≠ fizyczny laptop/GPU.
- Call cap ogranicza requests, nie billing cap remote providera.
- Timing nie obejmuje PDF upload ani metadata lookup.
- Nie zakładaj synchronizacji Replit/GitHub; potwierdzaj branch/SHA.
- Nie zmieniaj fixtures/expected pod modelowy wynik.
- Cloud model lub remote endpoint wyprowadza tekst PDF poza laptop; sprawdzaj `source_text_leaves_machine`.
