# STATE.md

## Aktualny stan
Ten plik jest bieżącą pamięcią projektu; przy każdym starcie należy przeczytać go w całości. Fakty są oznaczane jako **DOWÓD**, **KOD** (wniosek z inspekcji, bez wykonania) lub **NIESPRAWDZONE**.
- Gałąź: `feature/b5-paid-invoice-e2e-20261207`; stan kodu bezpośrednio przed commitem tego pliku: `05bc3481a5a424817a73c325f769347490a5e4ec`.
- Ostatni w pełni zielony SHA: `b04cb6d28e66cca637e2102c5c61d3014a3c545a` — 15/15 workflowów PR i push Python Package CI, wszystkie success (runs 47774388253–47774388734 oraz 47774378176).
- Na HEAD `05bc348...`: Python Package CI PR i push są success (47782327267, 47782317872), w tym `pytest -q tests` i `pytest -q contract_tests`; pozostałe workflowy: 7/15 PR success, 8/15 in progress w chwili kontroli.
- Data aktualizacji: 2026-12-07. Otwarty Draft PR: [#2](https://github.com/ola-di-os/OLA/pull/2), baza `security/human-gate-postmerge-recovery-20261204`; PR nie jest scalony.
- **Niespójność dokumentacji do zgłoszenia:** defect-register nadal opisuje test selektora pojedynczej faktury jako oczekujący na CI, ale run 47782327267 wykonał cały `tests` na HEAD 05bc i zakończył się success. Nie poprawiono rejestru, ponieważ etap ograniczono do dodania STATE.md.

## Cel i kryterium odbioru
B5 ma wykazać, że faktura przechodzi płatną ścieżkę OLA i kończy się raportem klienta zawierającym jawny wynik biznesowy zweryfikowany przez IGOR. Odbiór następuje dopiero po dowodzie realnego Model A, płatnego przepływu testowego, istniejących bramek człowieka i niezależnej akceptacji raportu — nie po samym mocku.

## Rejestr braków
| Identyfikator | Priorytet | Status | Dowód | Uwagi |
|---|---:|---|---|---|
| B5-P0-01 paid service dispatch | P0 | zamknięty | CI 47782327267, pełny `tests` na 05bc | Kontrakt `invoice.verify@1.0.0` i dispatch testowane. |
| B5-P0-02 oryginalny PDF i integralność | P0 | zamknięty | mock 24 PDF + CI 47782327267 | Upload auth, szyfrowanie, SHA-256, owner/tenant i wersja magazynu; tylko syntetyczne wejście. |
| B5-P0-03 kontrakt real Model A | P0 | częściowy | `app/business_runtime.py`, `app/agent_runtime.py`; testy CI 47782327267 | Fail-closed i adapter OpenAI/Ollama istnieją; realna faktura nieuruchomiona. |
| B5-P0-04 niezależna weryfikacja IGOR | P0 | częściowy | mock 24/24, IGOR 24/24; testy CI 47782327267 | Dowód dotyczy fixture/mock; jakość realnej ekstrakcji nieudowodniona. |
| B5-P0-05 wynik w raporcie klienta | P0 | zamknięty | `test_igor_invoice_verify`; CI 47782327267 | Ten sam obiekt wyniku i SHA-256 w raporcie; zmienia się `report_sha256`, algorytm podpisanej akceptacji pozostaje bez zmian. |
| B5-P0-06 jakość realnej ekstrakcji | P0 | otwarty | brak realnego wywołania | Wymaga 24 PDF-ów na zatwierdzonym realnym providerze i oceny metryk. |
| B5-P1-01 kontrakt wyniku biznesowego | P1 | zamknięty | `ola.invoice-business-result.v1`; CI 47782327267 | Wersjonowanie i skrót objęte testami. |
| B5-P1-02 przypadki negatywne i źródła | P1 | zamknięty | testy aplikacji w CI 47782327267 | Format liczb, daty, waluty, duplikaty, brakujące pola i ograniczenia wielu stawek. |
| B5-P1-03 pełna płatna ścieżka | P1 | otwarty | brak testu Stripe → klient | Kontrakt PostgreSQL CI nie dowodzi pełnej płatnej dostawy faktury; Stripe test access niepotwierdzony. |
| B5-P1-04 brak waluty | P1 | zamknięty | `test_igor_classifies_missing_currency_as_unresolved_not_discrepancy`; CI 47782327267 | Brak waluty = UNRESOLVED; niepoprawny kod niepusty = DISCREPANCY. |
| B5-P1-05 podgląd raportu przed review | P1 | odłożony | inspekcja `app/report_review.py` i `app/main.py` | Brak endpointu preview; pozostaje kontrolowana inspekcja poza systemem. Nie zmieniano review/release. |
| B5-P1-06 limit wydatków providera | P1 | otwarty | brak dostępu do billing/provider console | Adapter nie ma własnego twardego limitu; przed real run potwierdzić cap po stronie providera. |
| B5-P2-01 `decision.candidate` w evidence_ids | P2 | zamknięty | `test_igor_invoice_verify`, `test_evidence_writer_v4`; CI 47782327267 | Preallocated UUID; brak cyklu digestów. |
| B5-P2-02 wersjonowany przykład klienta | P2 | otwarty | generator i test generowania; brak artefaktu w Git/CI | Brief klienta istnieje, lecz przykładowy JSON raportu nie jest commitowany ani zachowany jako artefakt CI. |

## Co działa i ma dowód
- **DOWÓD:** mock spike przetworzył 24/24 syntetycznych PDF-ów przez uwierzytelniony `POST /documents`, zaszyfrowany magazyn, runtime, IGOR i budowę raportu; 13/13 anomalii wykryto, 0 fałszywych alarmów i 0 rozbieżności pól (historyczny dowód CI na SHA `382fbb6d42746b9d8d8f8e4695bc59292ebb5437`).
- **DOWÓD:** Python Package CI na 05bc (47782327267 PR, 47782317872 push) zaliczył lint krytyczny, `pytest -q tests` i `pytest -q contract_tests`.
- **DOWÓD:** selektor `--case-id invoice-003` i jego test są na 05bc; pełny pakiet testów na tym SHA przeszedł.
- **DOWÓD:** raport zawiera ten sam `business_result`, który weryfikował IGOR, jego SHA-256 i identyfikator kandydata w `evidence_ids`.
- **KOD:** adapter Model A obsługuje OpenAI i Ollama; w real invoice path wymaga rzeczywistej odpowiedzi z provenance, bez fallbacku do fixture.

## Co nie działa lub niesprawdzone
- **NIESPRAWDZONE:** 24 realne ekstrakcje Model A — dowód: raport `invoice-spike-real.json` z wywołaniami providera i wynikami IGOR.
- **NIESPRAWDZONE:** pełny płatny E2E — dowód: Stripe test checkout/webhook, paid worker, istniejący Human Gate, IGOR, osobny reviewer, wydanie i pobranie raportu klienta; bez realnej płatności.
- **NIESPRAWDZONE:** zmienne i sekrety w Replit/staging — Replit Agent nie odpowiedział na dwie inspekcje READ-ONLY; trzeba sprawdzić właściwe środowisko i commit.
- **NIESPRAWDZONE:** preview raportu przed review oraz pełne testy PostgreSQL z `OLA_TEST_POSTGRES_URL`.
- **NIESPRAWDZONE:** wygenerowany syntetyczny raport klienta jako wersjonowany plik/artefakt CI.
- **KOD:** real prompt przekazuje tekst stron PDF do skonfigurowanego providera; warunki retencji, region i zgoda na przetwarzanie muszą być sprawdzone przed danymi klienta.

## Decyzje podjęte, których nie otwieramy ponownie
- B5 pozostaje wąskim pilotem `invoice.verify@1.0.0`; mock służy wyłącznie do testu ścieżki, nigdy do udowodnienia jakości modelu.
- Zachowujemy istniejące NINA, IGOR i Evidence Ledger; bez nowych agentów, wymiany orkiestracji ani zmiany formatu ledgera.
- B5-P0-05 obejmuje tylko dołączenie zweryfikowanego wyniku i SHA-256; zmienia się digest raportu, ale nie algorytm podpisanej akceptacji.
- Istniejący szyfrowany upload PDF jest wejściem spike'a; nie przebudowujemy ani nie provisionujemy nowego magazynu/kluczy w tym etapie.
- Zatwierdzanie człowieka, podpisy, nonce i uwalnianie raportu pozostają nietknięte; rozszerzenia tych mechanizmów odkładamy do osobnego etapu po spike'u.

## Twarde punkty stopu
Merge; deploy; migracje; provisioning lub rotacja kluczy; zmiana ustawień repozytorium lub GitHub Actions; modyfikacje Human Gate i podpisanej akceptacji; nonce; review/release/uwalnianie raportu poza zatwierdzonym zakresem; realne płatności; Stripe wyłącznie w trybie testowym; nowe agenty, wymiana NINA/IGOR lub zmiana formatu ledgera; zmiany poza zakresem. Kluczy nigdy nie umieszczamy w czacie, repozytorium, logach ani ledgerze.

## Kluczowe pliki dla bieżącego etapu
- `app/agent_runtime.py` — adapter OpenAI/Ollama i wymóg trybu required.
- `app/business_runtime.py` — ekstrakcja z oryginalnego PDF, obliczenia i wynik biznesowy.
- `app/document_store.py` — szyfrowany magazyn, właściciel, tenant i SHA-256 źródła.
- `app/invoice_contract.py` — wersjonowany kontrakt usługi i profilu Model A.
- `app/igor.py`, `app/igor_evidence_verifier.py` — niezależna kontrola wyniku i łańcucha dowodów.
- `app/nina_execution.py`, `app/decision_report.py` — raport, digest i powiązanie dowodu kandydata.
- `app/paid_order_execution.py`, `app/stripe_webhook.py`, `app/revenue.py`, `app/report_review.py` — płatna ścieżka i review, jeszcze bez dowodu pełnego E2E.
- `scripts/invoice_spike.py`, `scripts/invoice_spike_fixtures.py`, `tests/test_invoice_spike.py` — generator, mock/real runner, selektor przypadku i testy spike'a.
- `docs/invoice-pilot/runbook.md`, `scope.md`, `limitations.md`, `defect-register.md`, `customer-brief-pl.md` — zakres, instrukcja, braki i opis dla klienta.

## Zależności zewnętrzne
- Real OpenAI: operator musi zapewnić `OLA_LLM_MODE=required`, `OLA_LLM_PROVIDER=openai`, `OLA_LLM_MODEL`, `OPENAI_API_KEY`; potwierdzić limit wydatków w panelu providera.
- Real Ollama: `OLA_LLM_MODE=required`, `OLA_LLM_PROVIDER=ollama`, `OLA_LLM_MODEL` lub `OLLAMA_MODEL`, dozwolony `OLLAMA_BASE_URL` oraz działający host/model.
- Szyfrowanie PDF: `OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON`, `OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID`.
- Stripe sandbox: testowy `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `OLA_STRIPE_PRICE_ID`; tryb trzeba potwierdzić bez ujawniania wartości.
- PostgreSQL integration: `OLA_TEST_POSTGRES_URL`; bez niego część testów specyficznych dla PostgreSQL może być pominięta.
- Środowisko Replit/staging i jego zgodność z bieżącym SHA wymagają oddzielnej inspekcji; obecnie niesprawdzone.

## Następny jeden krok
Po zakończeniu bieżących workflowów sprawdzić ich wynik na HEAD 05bc i zaktualizować rejestr braków zgodnie z rzeczywistym CI.

## Znane pułapki
- Nie utożsamiaj mocka ani ogólnego Ollama Runtime Gate z jakością Model A na fakturach.
- CI `queued`, `pending`, `in_progress` i `cancelled` nie oznacza PASS; porównuj dokładny HEAD i wynik każdego workflowu.
- Zielony kontrakt PostgreSQL nie jest pełnym płatnym E2E; sprawdzaj, czy `OLA_TEST_POSTGRES_URL` nie spowodował pominięcia testów.
- Nie mieszaj wyników z różnych SHA; wcześniejsze 24/24 mock dotyczy SHA `382fbb6...`, a pełne workflowy dotyczyły `b04cb6d...`.
- Nie zakładaj, że Replit jest zsynchronizowany z GitHub; potwierdzaj branch i SHA.
- Nie commituj surowych PDF-ów, danych faktur, sekretów ani wygenerowanych wyników bez ich rzeczywistego uruchomienia i weryfikacji.
- Jeśli STATE.md, kod lub rejestr braków sobie przeczą, zgłoś to na początku; nie naprawiaj po cichu.
