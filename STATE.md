# STATE.md

## Aktualny stan
Etykiety: **DOWÓD** = uruchomione i potwierdzone; **KOD** = implementacja/inspekcja bez realnego uruchomienia; **NIESPRAWDZONE** = brak wyniku.
- Repo: `ola-di-os/OLA`; gałąź `feature/b5-paid-invoice-e2e-20261207`; PR #2: [B5 invoice verification](https://github.com/ola-di-os/OLA/pull/2), **open Draft**, nie scalony.
- Ostatni PR HEAD z kompletnym wynikiem 16/16: `e13abdedf35f2c3c89afb770791a3717cd6243c8`. Kod/test SHA: `1bc1c37347652f97346f185ecdecf45fa01c0749`. Późniejsze commity są wyłącznie dokumentacyjne (`STATE.md` i defect register); kod nie zmienił się od `1bc1c37`. Dla najnowszego checkpointu `STATE.md` nie ma jeszcze osobnego zestawu workflow runów.
- **DOWÓD:** bieżący PR HEAD `e13abde`: **16/16 workflowów PR PASS, 0 FAIL**. Run IDs: `47804267818`, `47804267787`, `47804267745`, `47804267880`, `47804267722`, `47804267720`, `47804267915`, `47804267881`, `47804267728`, `47804267932`, `47804267766`, `47804267737`, `47804267703`, `47804267733`, `47804268004`, `47804267802`.
- **DOWÓD:** push dla bieżącego HEAD: Python Package CI PASS (`47804256852`). Dla dokładnego kod/test SHA `1bc1c37` dodatkowo oba push workflowy PASS: Python Package CI (`47802938128`) i Windows Validation (`47802937600`). Dla `1bc1c37` było 16/16 PR + 2/2 push.
- **DOWÓD:** Windows Validation PR dla bieżącego HEAD (`47804267728`) — instalacja, lint, `pytest -q tests` i `pytest -q contract_tests` PASS. 13 testów PostgreSQL pominięto z powodu braku `OLA_TEST_POSTGRES_URL`. To GitHub-hosted `windows-latest`, nie fizyczny laptop.
- Ograniczenie Product Gate: run `47804267880` zakończony PASS; kroki weryfikujące realny sześci-agentowy runtime i NINA→IGOR→Human Gate zostały **skipped**. PASS workflowu nie dowodzi wykonania tych dwóch kroków.

## Cel i kryterium odbioru
Pierwszy płatny przepływ: oryginalny PDF → `invoice.verify@1.0.0` → realny Model A → kontrole źródłowe i arytmetyczne → IGOR → raport → niezależny reviewer → dostarczenie klientowi. Odbiór wymaga dowodu realnego modelu oraz pełnego Stripe test E2E; zielone CI i mock nie wystarczą.

## Rejestr braków
| ID | Priorytet | Status | Dowód / warunek zamknięcia |
|---|---:|---|---|
| B5-P0-01 dispatch | P0 | zamknięty | `invoice.verify@1.0.0`, exclusive paid dispatch; CI `1bc1c37`. |
| B5-P0-02 oryginalny PDF | P0 | zamknięty w mock | 24-case SHA `382fbb6`: auth upload, AES-GCM, PDF SHA, owner/tenant/version i tamper tests. |
| B5-P0-03 Model A | P0 | częściowy | Structured Ollama JSON, pochodny fingerprint i retry; CI `1bc1c37`. Brak realnego invoice run. |
| B5-P0-04 IGOR | P0 | częściowy | Mock 24/24 niezależnie zweryfikowany; brak jakości realnego modelu. |
| B5-P0-05 wynik w raporcie | P0 | zamknięty kod/test | Ten sam business result na granicy IGOR i w raporcie, digest i testy; CI `1bc1c37`. |
| B5-P0-06 real quality | P0 | OTWARTY | Wymaga smoke 1 PDF i następnie 24 lokalnych faktur na Ollamie. |
| B5-P1-03 paid E2E | P1 | OTWARTY | Brak pełnego Stripe test checkout → paid worker → Human Gate → reviewer → customer delivery. |
| B5-P1-05 report preview | P1 | OTWARTY / poza spike | Brak podglądu raportu przed akceptacją reviewera. |
| B5-P1-06 spend cap | P1 | częściowy | Twardy limit liczby inferencji; brak limitu billingowego u zewnętrznego providera. |
| B5-P1-07 retries/metrics | P1 | częściowy | Max 2 retry wyłącznie dla invalid JSON/schema; testy CI PASS, lokalny model nieuruchomiony. |
| B5-P2-01 candidate evidence ID | P2 | zamknięty | Preallocated UUID, testy NINA/IGOR i V4; bez zmiany envelope. |
| B5-P2-02 sample report | P2 | OTWARTY | Wygenerowany raport syntetyczny nie jest śledzonym artefaktem repo. |
| B5-P2-03 key helper/metadata | P2 | częściowy | Helper bez pliku i testy CI; lokalny host/model nieodczytany. |

## Co działa i ma dowód
- **DOWÓD:** mock 24/24: PDF upload → runtime → IGOR → report; 13/13 anomalii, 0 false alarms, 0 missed, 0 field mismatches, IGOR 24/24 (SHA `382fbb6`). Mock nie dowodzi jakości LLM.
- **DOWÓD:** 16/16 PR checks dla bieżącego HEAD `e13abde`; 1/1 push CI dla tego HEAD. Windows PR run `47804267728` PASS.
- **DOWÓD:** kod/test SHA `1bc1c37`: 16/16 PR + 2/2 push PASS; Windows push i PR przeszły. Test Windows wymusił UTF-8 w `tests/test_team_dashboard.py`, usuwając błąd CP1252 dla polskiego znaku `ź`.
- **KOD:** adapter Ollama ze structured JSON, pochodnym fingerprintem odpowiedzi, maks. 2 retry JSON, limitem żądań, metrykami i etykietą lokalności.
- **KOD:** `scripts/invoice_spike_key.py` generuje klucz AES-256 w pamięci i wypisuje dwa tymczasowe assignments PowerShell; nie zapisuje klucza do pliku.

## Co nie działa lub niesprawdzone
- **NIESPRAWDZONE:** realny `qwen3.5:4b` na fizycznym Windows/Quadro; brak smoke 1 faktury i przebiegu 24 faktur, cytatów, jakości pól, metryk oraz wyniku IGOR.
- **NIESPRAWDZONE:** faktyczna lokalność danych i metadane modelu z laptopa.
- **NIESPRAWDZONE:** pełny Stripe test paid E2E, testy PostgreSQL z `OLA_TEST_POSTGRES_URL`, pre-review report preview i versioned customer sample.
- Product Gate PASS nie oznacza, że kroki realnego sześciu-agentowego runtime i NINA→IGOR→Human Gate zostały wykonane — były skipped w runie `47804267880`.

## Decyzje podjęte, których nie otwieramy ponownie
- Usługa B5: `invoice.verify@1.0.0`; mock nigdy nie stanowi dowodu jakości modelu.
- Bez nowych agentów, wymiany NINA/IGOR, przebudowy dashboardu ani zmiany formatu ledgera.
- Retry wyłącznie dla invalid JSON/schema, maksymalnie dwa; kontrole źródeł, arytmetyka i IGOR pozostają obowiązkowe.
- Limit inferencji: domyślnie jedna na dokument; 3 dla smoke jednego PDF, 72 dla 24 PDF przy dwóch retry.
- Pierwszy model: `qwen3.5:4b`; `gemma4:12b` w oddzielnym katalogu; `gemma4:cloud` tylko dla syntetycznych dokumentów.

## Twarde punkty stopu
Bez merge, deploy, migracji, provisioning/rotacji kluczy, zmian repo/Actions settings, zmian Human Gate/podpisów/nonce/report release i realnych płatności. Stripe wyłącznie test mode. Klucze nigdy w czacie, repo, logach ani ledgerze.

## Kluczowe pliki dla bieżącego etapu
- `app/agent_runtime.py`, `app/business_runtime.py` — Model A, JSON contract, retry i kontrole biznesowe.
- `app/igor.py`, `app/igor_evidence_verifier.py` — niezależna weryfikacja.
- `app/document_store.py`, `app/invoice_contract.py` — PDF integrity i kontrakt usługi.
- `scripts/invoice_spike.py`, `scripts/invoice_spike_key.py` — runner, limity, metryki i klucz tymczasowy.
- `tests/test_invoice_runtime.py`, `test_ollama_generation_budget.py`, `test_invoice_spike.py`, `test_invoice_spike_key.py`, `test_igor_invoice_verify.py`, `test_team_dashboard.py`.
- `docs/invoice-pilot/runbook.md`, `customer-brief-pl.md`, `limitations.md`, `defect-register.md`.

## Zależności zewnętrzne
- Windows 11, zgłoszony Quadro RTX 3000 6 GB / 32 GB RAM; lokalna Ollama i `qwen3.5:4b` wymagają testu na fizycznym urządzeniu.
- PowerShell: `OLA_LLM_MODE=required`, `OLA_LLM_PROVIDER=ollama`, `OLA_LLM_MODEL=qwen3.5:4b`, `OLA_LLM_TIMEOUT=180`, `OLA_OLLAMA_NUM_CTX=4096`, `OLA_OLLAMA_NUM_PREDICT=1024`; domyślnie endpoint loopback.
- Helper ustawia `OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON` i `OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID`. Nie udostępniać wartości.
- Stripe test: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `OLA_STRIPE_PRICE_ID`; PostgreSQL: `OLA_TEST_POSTGRES_URL`. Nie wpisywać wartości do STATE.

## Następny jeden krok
Na fizycznym laptopie uruchom syntetyczny `invoice-003` na lokalnej `qwen3.5:4b` z limitem 3 wywołań. Przekaż wyłącznie podsumowanie liczbowe, statusy pól/cytatów/IGOR i metryki — bez PDF-ów i kluczy.

## Znane pułapki
- Pending/in_progress/cancelled ≠ PASS; każdorazowo sprawdzać dokładny SHA.
- GitHub-hosted Windows ≠ fizyczny laptop/GPU/Ollama.
- 13 testów PostgreSQL było pominiętych bez `OLA_TEST_POSTGRES_URL`.
- Limit żądań nie ogranicza billing spend providera.
- Timing nie obejmuje PDF upload ani metadata lookup.
- Nie zakładać synchronizacji Replit/GitHub; potwierdzić branch i SHA.
- Endpoint remote/cloud wyprowadza tekst PDF poza laptop; sprawdzać `source_text_leaves_machine`.
