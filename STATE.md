# STATE.md

## Aktualny stan
Wpisy mają jeden z trzech poziomów: **DOWÓD** (wykonane i potwierdzone), **KOD** (potwierdzone inspekcją, nieuruchomione) lub **NIESPRAWDZONE**.
- Gałąź: `feature/b5-paid-invoice-e2e-20261207`; aktualny HEAD przed tym commitem: `604ba498a08d2f5b5d9127d698ebe803bf2ca5e5`.
- Ostatni w pełni zielony SHA: `4314be5ea2e87123bb25d8c59a6744e5a78cbece` — 16/16 workflowów (15 PR + push Python Package CI); Python CI wykonał `pytest -q tests` i `PYTHONPATH=. pytest -q contract_tests).
- Najnowszy kod/test candidate: `15b9f5bc0221049d77558a8cd3af12fa98fb84a9`; późniejsze commity `71e6b6c` i `604ba49` są dokumentacyjne. Na HEAD `604ba49` 15 workflowów PR było queued; Python Package CI push również queued — brak nowego PASS.
- Draft PR #2: [B5 invoice verification](https://github.com/ola-di-os/OLA/pull/2), baza `security/human-gate-postmerge-recovery-20261204`; open, nie scalony.
- Nie sprawdzono lokalnego laptopa/ollama. Replit Agent nie odpowiedział na dwie inspekcje READ-ONLY; Replit/staging revision i zmienne pozostają niesprawdzone.

## Cel i kryterium odbioru
B5 ma wykazać, że faktura przechodzi płatną ścieżkę OLA i kończy się raportem klienta z jawnym wynikiem biznesowym, który zweryfikował IGOR. Odbiór wymaga dowodu realnego Model A, płatnej ścieżki Stripe test mode, istniejącego Human Gate, niezależnej akceptacji raportu i dostarczenia go klientowi.

## Rejestr braków
| Identyfikator | Priorytet | Status | Dowód | Uwagi |
|---|---:|---|---|---|
| B5-P0-01 paid service dispatch | P0 | zamknięty | `pytest -q tests`, CI `47788871208` pending on 604; previously green 4314 | Kontrakt `invoice.verify@1.0.0` i exclusive dispatch. |
| B5-P0-02 oryginalny PDF | P0 | zamknięty | 24-case mock, SHA `382fbb6d42746b9d8d8f8e4695bc59292ebb5437` | Auth upload, szyfrowanie, SHA-256, tenant/owner/storage-version i test tamper. |
| B5-P0-03 real Model A contract | P0 | częściowy | `app/agent_runtime.py`, `app/business_runtime.py`; testy w candidate `15b9f5b`, CI oczekuje | Ollama JSON schema, derived response fingerprint i fail-closed provenance; OpenAI nadal wymaga provider ID. Żadna realna faktura nieuruchomiona. |
| B5-P0-04 IGOR source verification | P0 | częściowy | 24/24 fixture mock, IGOR 24/24 na SHA `382fbb6` | Nie dowodzi jakości realnej ekstrakcji. |
| B5-P0-05 wynik w raporcie | P0 | zamknięty | `test_nina_execution_passes_final_business_result_and_context_to_igor`; CI full tests na SHA `4314be5` | Ten sam obiekt IGOR i raportu + SHA-256; algorytm podpisanej akceptacji bez zmian. |
| B5-P0-06 real extraction quality | P0 | otwarty | brak realnego przebiegu | Wymaga jednego lokalnego smoke, potem 24 PDF-ów na Ollama i inspekcji pól/cytatów/IGOR. |
| B5-P1-01 wynik biznesowy v1 | P1 | zamknięty | `test_invoice_verify_returns_sealed_business_result_from_original_pdf`; CI `4314be5` | Kontrakt wersjonowany i digest. |
| B5-P1-02 negatywne/source cases | P1 | zamknięty | full application suite CI `4314be5` | Liczby, daty, waluty, duplikaty, braki i VAT multi-rate. |
| B5-P1-03 pełna płatna ścieżka | P1 | otwarty | brak Stripe-test E2E | Checkout → webhook → worker → Human Gate → IGOR → reviewer → raport klienta; brak potwierdzonego dostępu Stripe. |
| B5-P1-04 brak waluty | P1 | zamknięty | `test_igor_classifies_missing_currency_as_unresolved_not_discrepancy`; CI `4314be5` | Pusta waluta = UNRESOLVED. |
| B5-P1-05 podgląd raportu przed review | P1 | odłożony | inspekcja `app/main.py`, `app/report_review.py` | Brak preview endpointu; wymaga osobnego zakresu. |
| B5-P1-06 limit wydatków | P1 | częściowy | `--max-model-calls` w runnerze; CI candidate oczekuje | Twardy cap liczby wywołań; limit rachunku OpenAI/remote nadal zatwierdza operator. |
| B5-P1-07 retry i pomiar spike | P1 | częściowy | `test_invoice_verify_retries_invalid_json_once_and_records_attempt_digests`, exhaustion test, call-cap test; CI candidate oczekuje | Max 2 retries tylko dla niepoprawnego JSON/schema; raport czasu, prób, modeli i statusu locality. |
| B5-P2-01 decision.candidate | P2 | zamknięty | `test_nina_execution_passes_final_business_result_and_context_to_igor`, `test_evidence_writer_v4`; CI `4314be5` | Preallocated UUID, bez cyklu digestów i bez zmiany formatu ledgera. |
| B5-P2-02 przykład raportu klienta | P2 | otwarty | generator/test; brak tracked JSON i CI artifact | Nie commitować raportu, dopóki nie zostanie wygenerowany z czystego checkoutu. |
| B5-P2-03 helper i metadata | P2 | częściowy | `test_invoice_spike_key`, metadata tests; CI candidate oczekuje | Helper generuje tymczasowy klucz i nie zapisuje pliku; rozmiar/quantization/model locality pochodzą z Ollama API, jeśli dostępne. |

## Co działa i ma dowód
- **DOWÓD:** mock: 24/24 syntetycznych PDF-ów przez auth `POST /documents`, szyfrowanie, runtime, IGOR i report; 13/13 anomalii, 0 false alarms, 0 missed, 0 field mismatches, IGOR 24/24 (SHA `382fbb6`).
- **DOWÓD:** na SHA `4314be5` 16/16 workflowów green; pełne testy `tests` i `contract_tests`.
- **KOD:** Ollama invoice schema/structured output, wyprowadzony response fingerprint z `created_at`, ograniczony JSON retry, model override i hard cap, timing/metadata/locality report.
- **KOD:** `scripts/invoice_spike_key.py` wypisuje tylko dwa assignmenty PowerShell dla losowego 256-bitowego klucza; test sprawdza poprawny format i brak zapisu pliku.
- **KOD:** runbook Windows PowerShell, polski brief klienta i defect register aktualizują lokalny/remote data path oraz sposób oceny modelu.

## Co nie działa lub niesprawdzone
- **NIESPRAWDZONE:** realny lokalny przebieg qwen3.5:4b — dowód: `invoice-spike-real.json` z jednym PDF-em i potem zestawem 24, z kontrolą oryginalnych cytatów, pól i IGOR.
- **NIESPRAWDZONE:** lokalne metadane modelu i rzeczywista separacja danych na laptopie — dowód: raport spike z `endpoint_scope` i `source_text_leaves_machine`.
- **NIESPRAWDZONE:** pełny płatny Stripe test mode E2E i PostgreSQL z `OLA_TEST_POSTGRES_URL`.
- **NIESPRAWDZONE:** preview raportu przed review i wersjonowany sample JSON.
- **NIESPRAWDZONE:** aktualny CI candidate `15b9f5b` i doc HEAD `604ba49`; workflowy były queued.
- **KOD:** real prompt przekazuje tekst PDF do skonfigurowanego endpointu. Tekst pozostaje na laptopie tylko dla loopback Ollama + lokalnego non-cloud modelu; OpenAI, remote Ollama i cloud model opuszczają maszynę.

## Decyzje podjęte, których nie otwieramy ponownie
- B5 pozostaje wąskim pilotem `invoice.verify@1.0.0`; mock nigdy nie dowodzi jakości modelu.
- Zachowujemy istniejące NINA, IGOR i Evidence Ledger; nie dodajemy agentów ani nie zmieniamy formatu ledgera.
- Retry tylko dla niepoprawnego JSON lub schematu, maksymalnie dwa; źródłowe cytaty, obliczenia i IGOR nadal blokują sprzeczne wyniki.
- `--max-model-calls` domyślnie równa się liczbie wybranych faktur; jawnie 3 dla smoke i 72 dla 24 faktur z dwoma retry każda.
- Lokalny pierwszy model to `qwen3.5:4b`; porównanie `gemma4:12b` ma osobny katalog wyników; `gemma4:cloud` tylko syntetyczne PDF-y.
- Odkładamy rozbudowę magazynu, Human Gate, podpisanego zatwierdzania, nonce i uwalniania raportów na osobny etap po spike.

## Twarde punkty stopu
Merge; deploy; migracje; provisioning/rotacja kluczy; ustawienia repozytorium lub Actions; zmiany Human Gate, podpisanej akceptacji, nonce, report review/release; realne płatności; Stripe tylko test mode. Bez nowych agentów, wymiany NINA/IGOR, zmiany formatu ledgera ani zmian poza B5. Klucze nigdy w czacie, repo, logach lub ledgerze.

## Kluczowe pliki dla bieżącego etapu
- `app/agent_runtime.py` — adapter OpenAI/Ollama, structured JSON, provenance i limity.
- `app/business_runtime.py` — retry JSON, source checks, obliczenia i business result.
- `app/igor.py`, `app/igor_evidence_verifier.py` — niezależna weryfikacja dokumentu, wyniku i evidence.
- `app/document_store.py`, `app/invoice_contract.py` — PDF encryption/integrity i kontrakt usługi.
- `scripts/invoice_spike.py`, `scripts/invoice_spike_key.py`, `scripts/invoice_spike_fixtures.py` — runner, budżet wywołań, metryki, tymczasowy klucz i syntetyczne PDF-y.
- `tests/test_invoice_runtime.py`, `tests/test_ollama_generation_budget.py`, `tests/test_invoice_spike.py`, `tests/test_invoice_spike_key.py`, `tests/test_igor_invoice_verify.py` — regresje Model A, retry, budget, metadata, helper i IGOR.
- `docs/invoice-pilot/runbook.md`, `customer-brief-pl.md`, `limitations.md`, `defect-register.md` — procedura, klient, ograniczenia i rejestr.

## Zależności zewnętrzne
- Laptop Windows 11 użytkownika (zgłoszona konfiguracja: Quadro RTX 3000 6 GB VRAM, 32 GB RAM) i lokalna Ollama; sprawdź `ollama list`.
- Ollama: `OLA_LLM_MODE=required`, `OLA_LLM_PROVIDER=ollama`, `OLA_LLM_MODEL=qwen3.5:4b`, `OLA_LLM_TIMEOUT=180`, `OLA_OLLAMA_NUM_CTX=4096`, `OLA_OLLAMA_NUM_PREDICT=1024`; opcjonalne `OLLAMA_BASE_URL` (domyślnie loopback).
- Klucz dokumentów tworzony lokalnie helperem: `OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON`, `OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID`.
- Porównanie: `OLA_LLM_MODEL=gemma4:12b` / `--model gemma4:12b`, osobny output dir. Cloud mode tylko syntetyczne PDF-y.
- OpenAI alternatywnie wymaga `OPENAI_API_KEY`, `OLA_LLM_PROVIDER=openai`, `OLA_LLM_MODEL` i operator-approved budget.
- Stripe test: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `OLA_STRIPE_PRICE_ID`; PostgreSQL test: `OLA_TEST_POSTGRES_URL`. Żaden sekret nie jest podany ani zweryfikowany.

## Następny jeden krok
Po zielonym CI dla bieżącego candidate uruchom na laptopie jeden syntetyczny `invoice-003` na `qwen3.5:4b` z limitem trzech wywołań i prześlij do oceny wyłącznie podsumowanie liczbowe bez PDF-ów ani kluczy.

## Znane pułapki
- Mock i ogólny Ollama runtime gate nie są dowodem jakości faktur.
- Nie uznawaj queued/pending/in_progress/cancelled za PASS; porównuj dokładny SHA.
- Call cap to limit requestów, nie limit rachunku remote providera.
- Per-invoice timing nie obejmuje PDF upload ani Ollama metadata lookup.
- Nie zakładaj, że Replit jest zsynchronizowany z GitHub; potwierdzaj branch i SHA.
- Nie zmieniaj fixtures ani expected values, aby poprawić modelowy wynik.
- Cloud model lub remote endpoint wyprowadza tekst PDF poza laptop; potwierdzaj `source_text_leaves_machine`.
