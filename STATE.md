# STATE.md

## Aktualny stan
Etykiety: **DOWÓD** = uruchomione i potwierdzone; **KOD** = zaimplementowane/testy CI; **NIESPRAWDZONE** = brak wyniku na środowisku docelowym.
- Repo: `ola-di-os/OLA`; branch `feature/b5-paid-invoice-e2e-20261207`; PR #2 jest **open Draft**, nie scalony.
- Kod/test SHA: `a54f02140911f6081637cbf0ff75808a292b0150`. Po nim były wyłącznie dokumentacyjne aktualizacje defect register, runbook i tego pliku STATE; kod aplikacji/testów nie zmienił się.
- **DOWÓD:** 16/16 workflowów PR PASS i 2/2 workflowów push PASS dla SHA `a54f021`; 19/19 individual check runs PASS (Evidence Graph ma dwa joby). 0 FAIL, 0 pending.
- PR run IDs: `47832319051`, `47832318442`, `47832318932`, `47832318801`, `47832318499`, `47832318637`, `47832318772`, `47832318470`, `47832318335`, `47832318392`, `47832318485`, `47832318495`, `47832318553`, `47832318419`, `47832318563`, `47832318506`. Push: `47832300495` (Windows), `47832300412` (Python).
- **DOWÓD:** Windows Validation — push i PR: instalacja, critical lint, pełne `pytest -q tests`, `pytest -q contract_tests` i test parsowania PowerShell wrapper PASS.
- **DOWÓD:** Ollama Runtime Gate — ogólny sześci-agentowy runtime z realną Ollamą w GitHub Actions i niezależny verifier PASS. Nie jest to ekstrakcja faktury `invoice.verify` na fizycznym laptopie.
- Bramka Product Gate PASS, ale kroki `Verify real six-agent runtime` i `Verify NINA to IGOR to Human Gate` były **skipped**. E2E Gate: controlled invoice business E2E i niezależny verifier PASS; osobne real OpenAI i real-task six-agent E2E były **skipped**.
- **DOWÓD:** Local Staging Rehearsal — Docker Compose audit/tamper/restart PASS; staging rehearsal był lokalnym, izolowanym środowiskiem CI, nie deploymentem.

## Cel i kryterium odbioru
Pierwszy płatny przepływ: oryginalny PDF → `invoice.verify@1.0.0` → realny Model A → kontrole źródłowe i arytmetyczne → IGOR → raport → niezależny reviewer → dostarczenie klientowi. Zielone CI i mock nie zastępują dowodu jakości realnego Model A ani pełnego Stripe test E2E.

## Rejestr braków
| ID | Priorytet | Status | Warunek zamknięcia |
|---|---:|---|---|
| B5-P0-01 dispatch | P0 | zamknięty kod/test | Ekskluzywny paid dispatch `invoice.verify@1.0.0`; regresja CI `a54f021`. |
| B5-P0-02 oryginalny PDF | P0 | zamknięty w mock | Auth upload, AES-GCM, PDF SHA, owner/tenant/version i tamper tests; mock 24-case SHA `382fbb6`. |
| B5-P0-03 Model A contract | P0 | częściowy | Structured JSON, provider/model/prompt digest i response ID; Ollama ma jawny derived fingerprint, nie provider ID. Brak lokalnej faktury real-model. |
| B5-P0-04 IGOR | P0 | częściowy | Mock IGOR 24/24; weryfikacja jakości odpowiedzi realnego modelu nadal otwarta. |
| B5-P0-05 wynik raportu | P0 | zamknięty kod/test | Ten sam business result na granicy IGOR i w raporcie, digest i regresje CI `a54f021`. |
| B5-P0-06 real quality | P0 | **OTWARTY** | Użytkownik uruchamia lokalny smoke `invoice-003`, ocenia cytaty/pola/IGOR, a dopiero potem 24 przypadki. |
| B5-P1-03 paid E2E | P1 | **OTWARTY** | Pełny Stripe test checkout → worker → Human Gate → invoice.verify → IGOR → reviewer → customer delivery. |
| B5-P1-05 report preview | P1 | **OTWARTY / poza spike** | Brak osobnego podglądu raportu przed akceptacją reviewera. |
| B5-P1-06 spend cap | P1 | częściowy | Twardy limit wywołań działa; zdalny provider wymaga osobnego billing cap. |
| B5-P1-07 retry/metryki | P1 | częściowy | Max 2 retry tylko dla invalid JSON/schema; limity i metryki CI-green; lokalna jakość nieznana. |
| B5-P2-01 candidate evidence ID | P2 | zamknięty | Preallocated UUID, testy NINA/IGOR/V4; ledger envelope bez zmian. |
| B5-P2-02 sample report | P2 | **OTWARTY** | Wersjonowany syntetyczny przykład raportu nie jest tracked artefaktem. |
| B5-P2-03 key helper/wrapper | P2 | częściowy | In-memory test key, wrapper PowerShell i test parsera CI; fizyczny host nieprzetestowany. |

## Co działa i ma dowód
- **DOWÓD:** mock 24/24 syntetycznych PDF: upload → encrypted store → business runtime → IGOR → report; 13/13 anomalii, 0 false alarms, 0 missed, 0 field mismatches, IGOR 24/24 (SHA `382fbb6`). Mock nie dowodzi jakości LLM.
- **DOWÓD:** SHA `a54f021`: 16/16 PR + 2/2 push PASS; Windows/Linux Python suites, PowerShell parser, E2E, provenance, staging rehearsal, stress, Ollama general runtime.
- **KOD + CI:** Ollama strict extraction JSON schema; odpowiedź bez niepustego `message.content` lub bez `created_at` blokuje wykonanie. Fingerprint `ollama:derived:` oparty na provider/model/created_at/output ma jawny typ `derived_response_fingerprint`; to nie ID nadane przez Ollamę. OpenAI nadal wymaga własnego `provider_response_id`.
- **KOD + CI:** prompt digest, model/provider/response ID są wymagane. Invoice defaults: `OLA_LLM_TIMEOUT=180`, `OLA_OLLAMA_NUM_CTX=4096`, `OLA_OLLAMA_NUM_PREDICT=1024`. Max 2 retry tylko dla niepoprawnego JSON/schema; source checks, arytmetyka i IGOR nadal blokują sprzeczne wyniki.
- **KOD + CI:** `--max-model-calls` jest hard capem; report ma provider/mode/model metadata/locality, retry/request counts, timing per invoice i average/max. Case result ma status/count/error count zweryfikowanych cytowań.
- **KOD + CI:** `scripts/invoice_spike_key.py` drukuje dwa assignments PowerShell dla 256-bitowego testowego klucza in-memory i nie zapisuje pliku. `scripts/run_invoice_spike.ps1` wykonuje lokalny preflight, odmawia modeli cloud, uruchamia jeden synthetic case i wypisuje redacted summary; przy wyjściu odtwarza poprzednie zmienne process env.
- Customer brief odróżnia local loopback Ollama od OpenAI/remote/cloud. Model cloud lub zdalny endpoint wysyła tekst PDF poza laptop.

## Co nie działa lub niesprawdzone
- **NIESPRAWDZONE:** `qwen3.5:4b` na fizycznym Windows 11 / Quadro RTX 3000 6 GB / 32 GB RAM; brak local invoice-003 smoke i 24-case run.
- **NIESPRAWDZONE:** faktyczna lokalność danych i metadane modelu na fizycznej maszynie; wymagane wartości w raporcie: `endpoint_scope=local_endpoint`, `source_text_leaves_machine=false`.
- **NIESPRAWDZONE:** pełny płatny Stripe test E2E, preview raportu przed review i tracked customer sample. PostgreSQL-specific tests wymagają `OLA_TEST_POSTGRES_URL`; dedykowana bramka kontraktowa PASS nie zastępuje pełnego paid flow.
- GitHub-hosted Windows runner ≠ fizyczny laptop/GPU/Ollama. Ollama Runtime Gate ≠ invoice Model A quality run.

## Decyzje podjęte, których nie otwieramy ponownie
- B5 pozostaje `invoice.verify@1.0.0`; fixture/mock i general runtime gate nie są dowodem jakości faktur.
- Bez nowych agentów, wymiany NINA/IGOR, przebudowy dashboardu ani zmiany formatu ledgera.
- Retry maksymalnie dwa i wyłącznie dla invalid JSON/schema. Nie retuszować fixtures/expected pod wynik modelu.
- Pierwszy model lokalny `qwen3.5:4b`; porównanie `gemma4:12b` w oddzielnym katalogu. `gemma4:cloud` tylko syntetyczne PDF-y; wrapper celowo go odrzuca.
- Dobry 4B wynik na 24 syntetycznych fakturach nie dowodzi jakości na realnych dokumentach ani modelu docelowego. Zły wynik może oznaczać za słaby model/prompt, a nie wadę koncepcji OLA.

## Twarde punkty stopu
Bez merge, deploy, migracji, provisioning/rotacji kluczy, zmian repo/Actions settings, zmian Human Gate/podpisów/nonce/report release i realnych płatności. Stripe wyłącznie test mode. Bez nowych agentów, wymiany NINA/IGOR lub zmiany ledger envelope. Klucze nigdy w czacie, repo, logach ani ledgerze. Klucz helpera jest wyłącznie tymczasowym kluczem testowym dla syntetycznego spike'a — nie jest kluczem produkcyjnym.

## Kluczowe pliki dla bieżącego etapu
- `app/agent_runtime.py`, `app/business_runtime.py` — adapter, proweniencja, schema, retry i source/math checks.
- `app/igor.py`, `app/igor_evidence_verifier.py` — niezależna weryfikacja.
- `scripts/invoice_spike.py`, `scripts/invoice_spike_key.py`, `scripts/run_invoice_spike.ps1` — runner, hard cap, metryki, tymczasowy klucz i one-command smoke.
- `tests/test_ollama_generation_budget.py`, `test_invoice_runtime.py`, `test_invoice_spike.py`, `test_invoice_spike_powershell.py`, `test_invoice_spike_key.py`.
- `docs/invoice-pilot/runbook.md`, `customer-brief-pl.md`, `defect-register.md`.

## Zależności zewnętrzne
- Windows 11 + lokalna Ollama; pierwszy tag `qwen3.5:4b`, alternatywy lokalne: `phi3:mini`, `gemma4:12b`. Wrapper akceptuje tylko jawne lokalne tagi.
- Wrapper domyślnie używa `http://127.0.0.1:11434`, timeout 180, context 4096, predict 1024. Nie wykonuje pull/update modelu.
- Stripe test: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `OLA_STRIPE_PRICE_ID`; PostgreSQL: `OLA_TEST_POSTGRES_URL`. Wartości pozostają poza STATE.

## Następny jeden krok
Na fizycznym laptopie uruchom `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\run_invoice_spike.ps1` dla syntetycznego `invoice-003` i prześlij wyłącznie redacted summary (status, model/provider, endpoint/locality, requests/retries, fields mismatch, source citation status/count/errors, IGOR, fully_correct, time). Nie wysyłaj PDF, cytatów, klucza ani surowego raportu.

## Znane pułapki
- Pending/in_progress/cancelled ≠ PASS; licz wyłącznie zakończone `success` na dokładnym SHA.
- Windows GitHub runner ≠ fizyczny laptop/GPU/Ollama.
- General Ollama runtime gate i controlled business E2E ≠ real local invoice extraction quality.
- Hard cap ogranicza liczbę requestów, nie billing cap zewnętrznego providera.
- Timing raportowany per faktura obejmuje business_runtime + IGOR + report construction; nie obejmuje PDF upload ani metadata lookup.
- Nie zakładaj synchronizacji Replit/GitHub; potwierdzaj branch i SHA.
- Endpoint remote/cloud wyprowadza tekst PDF poza laptop; potwierdzaj `endpoint_scope` i `source_text_leaves_machine`.
