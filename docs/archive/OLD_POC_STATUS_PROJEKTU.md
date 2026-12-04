> **UWAGA: ARCHIWUM / NIEAKTUALNE** — dokument dotyczy starej wersji projektu i służy wyłącznie jako historia prac.

# LLM Peer Review POC – status prac

## Cel projektu

Rozwijam prototyp wieloagentowego systemu symulującego recenzowanie artykułów naukowych. Docelowo projekt obejmuje optymalizację strategii autora (E1), redakcji (E2) oraz ich współdziałania (E3). Obecne prace koncentrują się na podstawach eksperymentu E2.

## Co przejąłem z poprzedniego projektu

Punktem wyjścia był **LLM Society Simulator** – symulator społeczności agentów. Zachowałem istniejące repozytorium jako bazę technologiczną, w szczególności:

- backend w **Pythonie i FastAPI** oraz strukturę API;
- integrację z **Groq** i konfigurację modelu LLM;
- frontend w **React/Vite** i istniejącą nawigację;
- mechanizmy uruchamiania aplikacji i organizację projektu.

Stary system obsługiwał posty, komentarze i interakcje społeczne. Proces recenzowania artykułów wymaga odrębnych modeli danych, ról i zasad decyzyjnych, dlatego nową logikę implementuję w osobnym module `backend/peer_review/`, bez przepisywania całego starego symulatora.

## Co zrealizowałem

1. **Przygotowałem środowisko i repozytorium** – osobny projekt Git, gałąź `feature/peer-review-poc`, działające środowiska backendu i frontendu.
2. **Zaimplementowałem modele danych** (`backend/peer_review/models.py`) dla artykułu, recenzenta, problemów w recenzji, recenzji, decyzji redakcyjnej i przypadku testowego, wraz z walidacją.
3. **Dodałem strategie E2:** R1 (*Majority-Based*) i R2 (*Expertise-Weighted*) w `backend/peer_review/strategies/editorial.py`.
4. **Przygotowałem pierwszy przypadek kontrolowany** (`backend/data/cases/case_001.json`) oraz silnik porównujący strategie (`backend/peer_review/engine.py`).
5. **Dodałem testy automatyczne** – 6 testów modeli i strategii zakończonych wynikiem `OK`.
6. **Udostępniłem eksperyment przez FastAPI** oraz dodałem ekran **Peer Review POC** w React, umożliwiający uruchomienie porównania R1/R2 i eksport wyniku JSON. Nowe API działało w środowisku lokalnym na porcie `8001`.
7. **Zaimplementowałem trzech recenzentów LLM** (`backend/peer_review/agents/reviewer.py`, `backend/peer_review/llm_experiment.py`). Każdy otrzymuje ten sam artykuł i własny profil, generuje recenzję przez Groq, a odpowiedź jest walidowana przed przekazaniem do R1/R2.

**Wynik testu integracji LLM:** model `openai/gpt-oss-20b` wygenerował trzy recenzje dla `case_001`; wszyscy recenzenci wskazali `reject`, a obie strategie wydały decyzję `reject`, zgodną z założonym wzorcem tego przypadku. Potwierdziłem działanie tego przepływu z terminala. Nie stanowi to jeszcze oceny skuteczności strategii na większym zbiorze.

## Aktualizacja – fundament techniczny (etap 1)

- Obecny POC obsługuje 8 syntetycznych przypadków, R1/R2 oraz podstawowe R3/R4, tryby fixture/LLM w API i React, historię przebiegów, metryki i eksport CSV.
- Usunięto sztywne ograniczenie trzech recenzentów. Model wymaga co najmniej jednego recenzenta, unikalnych identyfikatorów i dokładnie jednej recenzji od każdego uczestnika. Dotychczasowe przypadki nadal mają po 3 recenzentów.
- Poprawiono mianowniki metryk false accept / false reject, a brak odpowiedniej klasy zwraca `null`.
- Dodano migawkę artykułu, konfigurację przebiegu (strategie, model, parametry, skróty SHA-256 źródeł) i osobny zapis kosztu wspólnych recenzji.
- W eksporcie CSV rozdzielono koszt strategii od kosztów wspólnych.
- Błąd jednej strategii nie zatrzymuje pozostałych. Przebiegi częściowe mają status `partial`, błędy w `strategy_errors`, a frontend pokazuje ostrzeżenie.
- Dodano `requirements-dev.txt` i testy regresji. Testy fixture i testy z symulowanym klientem nie wymagają zainstalowanego SDK Groq ani klucza API.

Zmiany nie implementują jeszcze wyboru panelu recenzentów, dodatkowych recenzji na żądanie, Shapleya ani nowych ról redakcyjnych. Rejestracja kosztów przerwanych wywołań LLM pozostaje niepełna. Nie potwierdzono ponownie komunikacji z prawdziwym Groq ani pełnego przepływu w przeglądarce.

## Aktualizacja – panel analizy eksperymentu (etap 1.5)

- Dodano podgląd artykułu i profili recenzentów oraz gotowych recenzji Fixture przed uruchomieniem.
- Panel wyników pokazuje zapisane uzasadnienia, wszystkie zarzuty i ich wagi, porównanie recenzji R3 przed/po oraz tryb i uzasadnienie R4.
- Obliczenia głosów R1/R2/R3 są odtwarzane z zapisanych danych przebiegu. Wzorzec jest oddzielony od opinii agentów.
- Historia pozwala wybrać zapisany przebieg bez ręcznego przepisywania identyfikatora. Starsze przebiegi bez migawki artykułu pokazują brak danych zamiast bieżącej wersji przypadku.
- Nowy endpoint GET /api/peer-review/cases/{case_id} udostępnia dane operatorowi. Nie zmieniono promptów ani procedur R1–R4.
- Testy: `python -m pytest -q` w backendzie, `node --test tests/reviewInspector.test.js` we frontendzie.

Następny etap: rozdzielenie AE/EiC i dobór recenzentów (E2.1). Panel nie implementuje nowych agentów ani niezależnej walidacji naukowej.

## Co pozostało do wykonania

### Najbliższe zadania

- [ ] Potwierdzić pełny przepływ LLM z widoku React i uruchomić testy z przypiętymi zależnościami projektu.
- [x] Rozdzielić Associate Editor i Editor-in-Chief. (implementacja podstawowa; walidacja badawcza pozostaje).
- [x] Dodać pulę recenzentów, kompetencje tematyczne i trzy metody doboru (losowa, kompetencyjna, komplementarna). (implementacja podstawowa; walidacja badawcza pozostaje).
- [x] Dodać możliwość zlecenia dodatkowej recenzji przez AE. (implementacja podstawowa; walidacja badawcza pozostaje).
- [x] Rozbudować R3: rundy dyskusji, historię argumentów, dominację i konformizm. (implementacja podstawowa; walidacja badawcza pozostaje).
- [ ] Rozszerzyć zbiór artykułów i niezależnie zwalidować oceny referencyjne.
- [ ] Zautomatyzować powtarzane eksperymenty E2.1 i E2.2.

### Dalszy rozwój

- [ ] Zrealizować E1: odpowiedzi autora, rewizje, strategie A1–A3 i niezależną ocenę jakości.
- [ ] Zrealizować E2.3: Shapley i porównanie z prostymi miarami wpływu.
- [ ] Zrealizować E1.4 i E2.4: adaptacyjne A4 i R4.
- [ ] Zrealizować E3: kombinacje strategii, współadaptację i analizę stabilności.
- [ ] Przeprowadzić walidację naukową, analizę statystyczną i opisać wyniki.

## Aktualny zakres POC

**Zaimplementowane:** podstawowe strategie R1–R4, dane fixture, integracja LLM, API/React, zapis wyników i metryki. Etap 1 rozbudowuje fundament techniczny dla kolejnych funkcji. To nie jest jeszcze pełna realizacja eksperymentu E2 ani dowód skuteczności którejkolwiek strategii.


## Etap 2 – dobór recenzentów i rozdzielenie redakcji

- W trybie LLM można wybrać stałe profile przypadku lub wspólną pulę 8 syntetycznych ekspertów; metody: losowa (seed), kompetencyjna i komplementarna.
- Tematy artykułów oznaczono ręcznie. Kompetencje tematyczne i podatność na argumenty nie są jeszcze zwalidowane eksperymentalnie. R2 nadal używa ogólnego expertise.
- R4 ma opcjonalną ścieżkę AE → EiC przy rozbieżności; zachowano poprzednią ścieżkę jako baseline i fast path przy jednomyślności.
- AE może zlecić do 2 dodatkowych recenzji LLM, wyłącznie w ramach R4. EiC może zmienić rekomendację AE. Nierozstrzygnięta decyzja jest dozwolona.
- Konfiguracja, kandydaci, powody doboru, rekomendacje AE, dodatkowe recenzje oraz decyzja EiC są zapisywane.
- Fixture nie pozwala na zmianę pierwotnego składu recenzentów; dodatkowe recenzje R4 wymagają LLM.
- E2.1 wymaga jeszcze porównań na większej liczbie przypadków i walidacji zachowań. E2.2–E2.4 oraz E1/E3 nie są zakończone.

## Etap 3 – wielorundowa dyskusja (E2.2)

- R3 obsługuje 1–5 rund synchronicznych: każdy recenzent widzi anonimowe raporty z poprzedniej rundy, nie bieżące odpowiedzi innych. Domyślnie jedna runda, bez moderacji i wskazówek dominacji.
- Opcjonalne zakończenie po rundzie bez zmian głosów (nie oznacza stabilności argumentów).
- Moderacja AE jest regułowa: przy rozbieżności lub widocznej wysokiej dominacji dodaje wskazówkę niezależnej oceny dowodów. Nie wymaga osobnego wywołania LLM.
- Scenariusze `neutral_minority` i `dominant_minority` zmieniają wyłącznie profile w R3, zachowując początkowe recenzje. W obu wariantach ustawiamy dominację na 0.5, w drugim wybrany recenzent mniejszościowy dostaje 0.95. Wymagana ścisła mniejszość. Do porównań z widoczną dominacją włącz wskazówki w obu wariantach.
- Zapis historii rund, profili R3, interwencji, zmian głosów, liczby zarzutów, tokenów i decyzji ważonej po każdej rundzie. Wzorzec służy wyłącznie do ewaluacji.
- Stabilność głosów i przejścia do wcześniejszej większości lub głosu dominującego recenzenta to miary opisowe, nie dowód przyczynowego wpływu ani konformizmu. Brak uprawnionych obserwacji oznacza `null` dla współczynnika.
- Test kontrolowany: Fixture case_001 albo case_006, tylko R3, 2 rundy, wyłącz wcześniejsze zatrzymanie; porównaj neutralną i dominującą mniejszość przy identycznych ustawieniach, potem powtórz z moderacją. Każda runda korzysta z LLM także w Fixture.
- R1, R2 i R4 zachowują początkowe recenzje. R3 nie zmienia ich danych wejściowych.
- Pozostaje walidacja zachowań i powtarzane eksperymenty na większej próbie (etap 4), Shapley (etap 8), pełna adaptacja (etap 9), E1 i E3.
