# OLA — kontrola spójności faktur
## Brief pilotażowy dla klienta

**Wersja:** 0.1  
**Data:** 7 grudnia 2026 r.  
**Status:** kontrolowany pilot techniczny — nie jest to potwierdzenie gotowości produkcyjnej ani certyfikat zgodności podatkowej.

### Cel usługi

OLA sprawdza, czy wybrane dane z faktury są zgodne z treścią oryginalnego dokumentu oraz czy podstawowe wartości matematyczne faktury są spójne. Wynik ma ułatwiać pracownikowi wykrywanie brakujących danych i rozbieżności przed dalszym przetwarzaniem dokumentu.

Usługa nie wydaje opinii księgowej ani podatkowej i nie zatwierdza płatności.

### Przebieg kontroli

1. **Przekazanie dokumentu.** Klient przesyła oryginalny PDF posiadający czytelną warstwę tekstową. System wiąże dokument z właścicielem i tenantem, wylicza SHA-256 oryginalnych bajtów i zapisuje dokument w szyfrowanym magazynie.
2. **Ekstrakcja Model A.** Model odczytuje numer faktury, dostawcę, datę, walutę, wartości netto/VAT/brutto i pozycje, a dla wymaganych pól wskazuje stronę i dosłowny cytat źródłowy.
3. **Kontrola obliczeń.** OLA niezależnie przelicza VAT i brutto, porównuje sumy pozycji z sumami dokumentu oraz sprawdza obsługiwane warunki spójności.
4. **Niezależna weryfikacja IGOR.** IGOR ponownie otwiera oryginalny, zaszyfrowany PDF, sprawdza cytaty, obliczenia, skrót wyniku i powiązanie z kontekstem zlecenia.
5. **Raport i decyzja człowieka.** Wynik trafia do raportu. Każdy przypadek wymagający rozstrzygnięcia pozostaje do oceny uprawnionego pracownika. Model nie zatwierdza faktury ani płatności.

### Wynik dla użytkownika

Raport może zawierać:
- status kontroli: `CONSISTENT`, `DISCREPANCY` lub `UNRESOLVED`;
- wyodrębnione pola i pozycje faktury;
- cytaty źródłowe z numerami stron;
- obliczenia kontrolne i wykryte niespójności;
- elementy nierozstrzygnięte oraz rekomendację dalszej weryfikacji;
- identyfikator dokumentu, skrót oryginalnego PDF, skrót wyniku biznesowego i skrót raportu.

`CONSISTENT` oznacza wyłącznie, że przeprowadzone kontrole źródłowe i arytmetyczne nie wykazały niespójności. Nie oznacza legalności faktury ani zgodności z przepisami.

### Bezpieczeństwo i przetwarzanie danych

- Oryginalny PDF jest przechowywany z użyciem AES-256-GCM i powiązany z tenantem, właścicielem, identyfikatorem dokumentu, skrótem SHA-256 i wersją magazynu.
- Evidence Ledger przechowuje identyfikatory, kontekst zlecenia i skróty kryptograficzne wyniku; nie zapisuje surowych stron PDF ani pełnego outputu modelu.
- **Lokalna Ollama:** tekst PDF pozostaje na laptopie tylko wtedy, gdy `OLLAMA_BASE_URL` wskazuje lokalny endpoint (domyślnie `http://127.0.0.1:11434`) i wybrany tag jest zwykłym modelem lokalnym, a nie modelem cloud. Raport spike musi potwierdzić `endpoint_scope=local_endpoint` oraz `source_text_leaves_machine=false`; sam wybór providera `ollama` nie wystarcza.
- **OpenAI, zdalny endpoint Ollama lub model cloud:** tekst stron PDF jest wysyłany poza laptop do skonfigurowanego providera. W trybie OpenAI tekst faktury trafia poza maszynę do endpointu OpenAI; w zdalnej Ollamie trafia do wskazanego hosta. `gemma4:cloud` nie jest modelem lokalnym i może być używany wyłącznie na syntetycznych dokumentach w ramach tego spike'a.
- Przed użyciem dokumentów klienta należy zatwierdzić wybranego providera, warunki przetwarzania i retencji danych, lokalizację przetwarzania oraz sposób zarządzania kluczami. Te warunki nie zostały jeszcze zweryfikowane dla środowiska klienta.
- Wstępny test na lokalnym `qwen3.5:4b` (4B, test na laptopie z 6 GB VRAM) mierzy jedynie jakość tego konkretnego modelu na syntetycznym zbiorze. Dobry wynik nie dowodzi poprawności na prawdziwych dokumentach ani jakości większego/docelowego modelu; zły wynik wskazuje na ograniczenie badanego modelu lub promptu, a nie sam w sobie na błędność koncepcji OLA.
- Klucze są dostarczane przez zatwierdzony secret manager lub bezpieczne zmienne środowiskowe; nie powinny trafiać do repozytorium, logów ani Evidence Ledger.

### Zakres i ograniczenia

- Obsługiwane są PDF-y z użyteczną warstwą tekstową. OCR i skany obrazu nie są obsługiwane.
- Profil `PL-Test` jest profilem testowym, a nie implementacją polskich przepisów VAT.
- Wielostawkowe faktury VAT są oznaczane jako `UNRESOLVED` w wersji kontraktu 1.0.0.
- Kontrole duplikatów są ograniczone do dokumentów tego samego właściciela i tenanta, z limitem przeszukiwania.
- System nie weryfikuje autentyczności wystawcy, rejestracji VAT, podpisu, rachunku bankowego, zamówienia ani faktycznego wykonania transakcji.
- System nie udziela porady podatkowej lub księgowej, nie autoryzuje przelewu i nie wykonuje płatności.
- Przed zatwierdzeniem wyniku wymagany jest człowiek. Aktualny pilot nie ma osobnego endpointu podglądu raportu przed zatwierdzeniem; przewidziana procedura pilota wymaga kontrolowanej inspekcji poza systemem i sprawdzenia skrótu raportu.

### Stan dowodów technicznych

**Mock — dowód ścieżki technicznej, nie jakości modelu.** Test integracyjny wykonał 24 syntetyczne PDF-y przez uwierzytelniony upload, zaszyfrowany magazyn, runtime, IGOR i budowę raportu. Testy asercyjne potwierdziły 24/24 poprawne przypadki względem kontrolowanych fixture'ów, wykrycie wszystkich celowo zaszytych anomalii, brak fałszywych alarmów i brak rozbieżności pól. Output modelu był dostarczony przez fixture/mock; nie jest to dowód dokładności rzeczywistego modelu.

**Real Model A — niezweryfikowany.** Do tej pory nie wykonano ekstrakcji faktur przez rzeczywisty provider. Kolejny test ma użyć najpierw lokalnej Ollamy `qwen3.5:4b`, następnie 24 syntetycznych faktur i osobno ewentualnego modelu porównawczego. Wynik lokalnego modelu nie jest dowodem jakości modelu docelowego. Jakość odczytu tabel i semantycznego przypisania kwot wymaga osobnego testu.

**Płatny przepływ — niezweryfikowany end-to-end.** Nie wykazano jeszcze kompletnej ścieżki Stripe test mode → worker → istniejący Human Gate → invoice.verify → IGOR → niezależny review raportu → dostarczenie klientowi.

### Warunki przejścia do pilota z danymi klienta

1. Zatwierdzić providera, model, warunki przetwarzania danych i limit wydatków.
2. Uruchomić najpierw jedną syntetyczną fakturę na realnym Model A, a po ocenie wyniku cały zestaw 24 faktur.
3. Zamknąć test jakości ekstrakcji i niezależnej weryfikacji IGOR.
4. Przeprowadzić pełny przepływ płatny wyłącznie w Stripe test mode, bez płatności produkcyjnych.
5. Zapewnić kontrolowany podgląd wyniku dla uprawnionego recenzenta oraz zachować wersjonowany, syntetyczny przykład raportu.
6. Zatwierdzić obsługę danych i kluczy w konkretnym środowisku pilotażowym.

**Wniosek:** OLA ma zweryfikowaną ścieżkę mock dla syntetycznych dokumentów, ale jakość realnej ekstrakcji, pełny przepływ płatny oraz gotowość operacyjna dla danych klienta pozostają otwarte. Ten brief opisuje zakres kontrolowanego pilota, a nie ofertę produkcyjną.
