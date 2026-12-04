# TODO — Plan realizacji projektu LLM Peer Review (4 tygodnie / 3 osoby)

## Stan wyjściowy (Checkpoint 0 — ZROBIONE)

- [x] Oczyszczone repozytorium (`backend/peer_review/`, `frontend/src/pages/PeerReview.jsx`), usunięty legacy symulator społeczności.
- [x] Zaimplementowane modele domenowe (`models.py`), klient Groq z pomiarem tokenów i retry (`llm_client.py`), zapis wyników (`storage.py`).
- [x] Zaimplementowane strategie redakcyjne E2 (`R1–R4`), agenci `ReviewerAgent` i `EditorAgent`, API (`/api/peer-review/*`) oraz widok porównawczy w React.
- [x] Dostępny 1 przypadek testowy (`case_001.json` — `reject`).

---

## Podział ról w zespole (3 osoby)

- **Osoba A (Backend & Silnik Symulacji):** `models.py`, `engine`/`pipeline`, strategie `R1–R4` i `A1–A4`, optymalizacja wielorundowa (E3), API.
- **Osoba B (Agenci LLM, Dane & Ewaluacja):** prompty agentów (`AuthorAgent`, `ReviewerAgent`, `EditorAgent`), zbiór przypadków (`cases/*.json`), metryki trafności/kosztów, walidacja i testy.
- **Osoba C (Frontend, Wizualizacje & Raportowanie):** UI dla E1/E2/E3 w React, porównywarki strategii, wykresy wyników i kosztów, eksport raportów, demo.

---

## Tydzień 1 — Checkpoint 1: Domknięcie E2, zbiór danych testowych i pierwsze twarde wyniki

**Cel:** Przetestować E2 (`R1–R4`) na zróżnicowanym zbiorze artykułów (nie tylko na 1 przypadku `reject`), dopisać brakujące testy i zebrać pierwsze realne dane porównawcze.

### Osoba A (Backend & API)
- [ ] Dodać endpoint batchowego uruchamiania eksperymentu E2 na wszystkich przypadkach naraz (`POST /api/peer-review/runs/batch`) z wyborem `review_source` (`fixture` / `llm`), powtórzeniami (`n_runs`) oraz kontrolą budżetu wywołań/tokenów Groq.
- [ ] Upewnić się, że w trybie `llm` wygenerowane recenzje są zapisywane i mogą być ponownie użyte jako `fixture` (zero marnowania tokenów przy powtarzaniu porównań `R1–R4`).
- [ ] Ujednolicić obsługę błędów API (czytelne kody `400`/`404`/`502` przy błędzie Groq lub walidacji schematu).

### Osoba B (Dane, Prompty & Testy)
- [x] Utworzyć minimum 6–8 nowych przypadków testowych w `backend/data/cases/` (`case_002.json` – `case_008.json`) o zróżnicowanym `expected_decision`:
  - 3 przypadki `accept` (dobra metodologia, drobne uwagi lub brak błędów),
  - 3 przypadki `reject` (poważne wady metodologiczne, brak grupy kontrolnej, zła statystyka),
  - 2 przypadki sporne / graniczne (gdzie R1, R2, R3 i R4 mają szansę dać różne decyzje).
- [ ] Rozbudować treści artykułów (obecnie krótkie, syntetyczne), niezależnie zweryfikować etykiety `expected_decision` i zarzuty `known_issues` oraz przeprowadzić porównania metod doboru recenzentów (`random`/`expertise`/`complementary`), scenariuszy R3 (`neutral_minority`/`dominant_minority`/`moderation`) i ścieżki `AE → EiC` na żywym LLM przy rozbieżnych opiniach.
- [x] Zweryfikować izolację danych: upewnić się, że żaden prompt (`ReviewerAgent`, `EditorAgent`) nie dostaje pola `expected_decision` ani `known_issues`.
- [x] Dopisać pełne testy jednostkowe w `backend/tests/`: testy dla `llm_client.py` (parsowanie błędnego JSON-a, retry), `EditorAgent` (R4 przy sporze), `ReviewerAgent.revise_review` (R3) oraz endpointów API.

### Osoba C (Frontend E2)
- [ ] Uruchomić pełny przepływ E2 z poziomu Reacta (`fixture` oraz `llm` z kluczem Groq) i naprawić ewentualne rozjazdy między JSON-em z API a widokiem `PeerReview.jsx`.
- [x] Dodać w UI widok historii zapisanych uruchomień (`GET /api/peer-review/runs` — lista ostatnich runów z `backend/data/runs/`), żeby nie trzeba było ręcznie wklejać `run_id`.
- [ ] Dodać zbiorczą tabelę wyników dla uruchomienia batchowego (trafność R1 vs R2 vs R3 vs R4, liczba wywołań LLM, łączny czas i zużyte tokeny).

> **Kryterium zaliczenia Checkpointu 1:** Jednym kliknięciem w UI (lub jednym requestem API) odpalamy E2 na >= 7 przypadkach, wszystkie testy przechodzą (`OK`), a wyniki zapisują się w `data/runs/`.

---

## Tydzień 2 — Checkpoint 2: Eksperyment E1 (Agent Autora, Rewizje Artykułu i Strategie A1–A4)

**Cel:** Zaimplementować pętlę wielorundową: recenzja → odpowiedź autora i poprawa artykułu (`v1 → v2`) → ponowna ocena recenzentów (`re-review`).

### Osoba A (Backend — Modele i Silnik Rewizji)
- [ ] Rozszerzyć `backend/peer_review/models.py` o:
  - wersjonowanie artykułu (`version: int`, `revision_notes`, `author_response`),
  - enum `AuthorStrategy`: `A1_COMPLIANCE` (pełne podporządkowanie uwagom), `A2_SELECTIVE_REVISION` (poprawa tylko krytycznych błędów `severity >= 4`), `A3_EVIDENCE_REBUTTAL` (merytoryczna polemika i obrona tekstu bez zbędnych zmian), `A4_ADAPTIVE` (dobór strategii w zależności od profilu/krytyczności recenzentów).
- [ ] Zaimplementować wieloetapowy przepływ E1 (`run_e1_experiment` w `service.py` lub `pipelines/e1.py`): `Paper v1 → Reviews R_v1 → AuthorAgent (A1–A4) → Paper v2 + Rebuttal → Re-review R_v2 → Decyzja końcowa`.
- [ ] Dodać endpointy `POST /api/peer-review/e1/runs` oraz `GET /api/peer-review/e1/runs/{run_id}`.

### Osoba B (Agenci LLM — `AuthorAgent` i Re-review)
- [ ] Utworzyć `backend/peer_review/agents/author.py` z klasą `AuthorAgent` i dedykowanymi promptami dla strategii A1, A2, A3, A4 (z zachowaniem twardej zasady: autor nie zna `expected_decision` i nie może zmyślać nieistniejących danych badawczych).
- [ ] Rozszerzyć `ReviewerAgent` (`agents/reviewer.py`) o metodę `re_review(paper_v1, paper_v2, previous_review, author_response)` — recenzent ocenia, czy autor realnie naprawił wskazane błędy, czy tylko złożył puste deklaracje.
- [ ] Napisać testy jednostkowe sprawdzające zachowanie A1–A4 (na stubach LLM) oraz poprawność zapisu historii wersji `v1 → v2`.

### Osoba C (Frontend — Widok E1 i Diff Wersji)
- [ ] Dodać nawigację / zakładki w UI rozdzielające **E2 (Strategie Redakcji)**, **E1 (Strategie Autora)** oraz **E3 (Optymalizacja Łączna)**.
- [ ] Zbudować widok E1: wybór artykułu i strategii autora (`A1–A4`), podgląd porównawczy `Artykuł v1` vs `Artykuł v2` (wraz z odpowiedzią autora/rebuttalem) oraz zmiana ocen recenzentów przed i po rewizji (`R_v1 → R_v2`).

> **Kryterium zaliczenia Checkpointu 2:** Działa pełny cykl E1 dla wszystkich 4 strategii autora (`A1–A4`): system generuje poprawioną wersję artykułu `v2`, przeprowadza `re-review` i pokazuje w UI zmianę decyzji oraz koszt tokenów.

---

## Tydzień 3 — Checkpoint 3: Eksperyment E3 (Optymalizacja Łączna A1–A4 × R1–R4 i Metryki Badawcze)

**Cel:** Połączyć strategie autora i redakcji w macierz 4×4 (16 kombinacji) i wdrożyć niezależną ewaluację jakości decyzji oraz kosztów.

### Osoba A (Backend — Macierz E3 i Ewaluacja)
- [x] Wydzielić `backend/peer_review/evaluation.py` z metrykami dla E1, E2 i E3:
  - trafność decyzji (`accuracy`), `false_accept_rate`, `false_reject_rate`, odsetek `needs_additional_review`,
  - jakość merytoryczna po rewizji (czy w `Paper v2` usunięto `known_issues` z pliku przypadku),
  - koszt procesu (liczba wywołań LLM, zużyte tokeny `prompt`/`completion`, czas `duration_ms`).
- [ ] Zaimplementować orkiestrator E3 (`run_e3_experiment`): dla wybranego zestawu przypadków uruchamia kombinacje `A1–A4 × R1–R4` (z reużyciem wygenerowanych wersji `Paper v2` i recenzji `R_v2` dla wszystkich 4 strategii redakcji `R1–R4`, aby ograniczyć koszt API 4-krotnie).
- [ ] Dodać endpoint `POST /api/peer-review/e3/runs` i `GET /api/peer-review/e3/runs/{run_id}`.

### Osoba B (Analiza Stabilności i Wkładu Strategii)
- [ ] Zaimplementować analizę stabilności decyzji przy powtórzeniach (np. 3 przebiegi na tym samym przypadku w trybie `llm` — odchylenie wyników i zgodność decyzji).
- [ ] Dodać analizę wpływu / atrybucji strategii (porównanie marginalnego zysku każdej strategii A i R względem baseline'u `A1 + R1`).
- [ ] Przeprowadzić pełną serię eksperymentów E1, E2 i E3 na całym zbiorze przypadków testowych i zapisać najlepsze przebiegi referencyjne w `backend/data/benchmarks/` (do bezpiecznego odtworzenia offline podczas prezentacji).

### Osoba C (Frontend — Macierz 4×4 i Wykresy Porównawcze)
- [ ] Zbudować widok E3: interaktywna macierz 4×4 (`A1–A4 × R1–R4`) — heatmapa pokazująca trafność decyzji, wskaźnik akceptacji oraz koszt tokenów dla każdej pary strategii.
- [ ] Dodać lekkie wykresy porównawcze (np. w czystym SVG/CSS lub lekkiej bibliotece): kompromis **Trafność vs Koszt** (tokeny/czas) dla strategii E1, E2 i E3.

> **Kryterium zaliczenia Checkpointu 3:** Działa eksperyment E3 generujący pełną macierz 16 kombinacji `A×R`, a w repozytorium są zapisane zweryfikowane wyniki badawcze na pełnym zbiorze przypadków.

---

## Tydzień 4 — Checkpoint 4: Analiza Wyników, Dokumentacja Końcowa i Przygotowanie Demo

**Cel:** Zamknąć kod, spisać wnioski z eksperymentów do raportu końcowego i przygotować niezawodną prezentację na żywo.

### Osoba A (Stabilizacja i Code Freeze)
- [ ] Zamrozić zmiany w logice biznesowej 3 dni przed oddaniem (code freeze); naprawiać wyłącznie błędy krytyczne.
- [ ] Zweryfikować uruchamianie „na czysto” z `start.bat` / `start.sh` na świeżym środowisku (w tym działanie trybu offline / benchmarkowego na wypadek limitów rate-limit Groq API podczas prezentacji).
- [ ] Zmergować wszystkie gałęzie robocze do `main` po code review.

### Osoba B (Raport Badawczy i Wnioski)
- [ ] Przeanalizować zapisane runy z E1, E2 i E3 i odpowiedzieć na pytania badawcze:
  - Kiedy R2 (ważenie ekspertyzą) i R4 (adaptacyjny redaktor) przewyższają zwykłe głosowanie R1?
  - Czy dyskusja recenzentów (R3) poprawia trafność, czy powoduje konformizm wobec dominującego recenzenta?
  - Która strategia autora (`A1–A4`) najlepiej poprawia jakość artykułu bez nadmiernego kosztu tokenów, i która para `(A_i, R_j)` w E3 jest optymalna?
- [ ] Uzupełnić `docs/DOCUMENTATION.md` oraz wygenerować finalny raport wynikowy (`docs/RAPORT_WYNIKOW.md` / PDF) z tabelami i wykresami.

### Osoba C (Prezentacja i Scenariusz Demo)
- [ ] Przygotować w UI przycisk szybkiego ładowania zapisanych wyników referencyjnych („Załaduj wyniki benchmarku”), aby prezentacja nie zależała w 100% od czasu odpowiedzi zewnętrznego API.
- [ ] Przygotować 10-minutowy scenariusz prezentacji na żywo (architektura → live run E2 → pokaz rewizji E1 → macierz 4×4 E3 → wnioski badawcze) i przetestować go wspólnie z zespołem.

> **Kryterium zaliczenia Checkpointu 4 (Koniec projektu):** Czysty branch `main`, przechodzące wszystkie testy, kompletny raport z wynikami eksperymentów E1–E3 oraz przetestowane demo (live + fallback offline).

---

## Dodatkowe elementy uzupełniające (pełne pokrycie wymagań metodologicznych i architektonicznych)

### 1. Pełna atrybucja wartości Shapleya (`backend/peer_review/shapley_analysis.py`) — Osoba A / Osoba B (Tydzień 3–4)
- [ ] Zdefiniować funkcję wartości koalicji $v(S)$ (np. trafność decyzji lub łączny zysk trafności minus znormalizowany koszt tokenów) dla podzbiorów ról/strategii w procesie recenzowania (recenzenci R1–R3 o różnej ekspertyzie, mechanizm dyskusji, agent redaktora, strategia autora).
- [ ] Zaimplementować dokładne obliczanie wartości Shapleya (dla małej liczby graczy $N \le 5$, czyli do $2^5 = 32$ koalicji — wykonalne bezpośrednio na zapisanych wynikach bez dodatkowych wywołań LLM) oraz aproksymację Monte Carlo dla większych konfiguracji.
- [ ] Porównać atrybucję Shapleya z prostymi miarami marginalnego zysku oraz dodać tabelę/wykres wkładu poszczególnych ról i strategii do raportu końcowego i widoku E3.

### 2. Rozdzielenie ról Associate Editor (AE) i Editor-in-Chief (EiC) — Osoba A / Osoba B (Tydzień 2–3)
- [ ] Rozbudować `backend/peer_review/agents/editor.py` o rozróżnienie dwóch poziomów decyzyjnych w procesie redakcyjnym (szczególnie w R4 i E3):
  - **Associate Editor (AE):** analizuje spory między recenzentami, weryfikuje jakość argumentacji autora w rewizji i wydaje rekomendację redakcyjną (`ae_recommendation` + uzasadnienie),
  - **Editor-in-Chief (EiC):** podejmuje ostateczną decyzję (`final_decision`), biorąc pod uwagę rekomendację AE, kryteria czasopisma oraz próg akceptacji (modelując realną sytuację, w której rekomendacja AE $\neq$ ostateczna decyzja EiC).

### 3. Metryki konformizmu, dominacji i kalibracji profili recenzentów — Osoba B (Tydzień 1–3)
- [ ] Monitoring R3 (dyskusja recenzentów): mierzyć wskaźnik zmiany zdania (`flip rate`) oraz kierunek zmiany (czy recenzent o niskiej ekspertyzie `0.3` słusznie ulega ekspertowi `0.9`, czy dochodzi do negatywnego konformizmu pod wpływem parametru `dominance` nawet przy błędnej opinii).
- [ ] Walidacja wpływu profili (`expertise`, `criticality`, `agreeableness`, `dominance`): przeprowadzić test kontrolny na tym samym artykule sprawdzający, czy zmiana parametrów profilu w prompcie faktycznie przekłada się na mierzalną różnicę w liczbie wykrytych `issues`, ich `severity` oraz surowości końcowej rekomendacji.

### 4. Eksport danych badawczych i pełna reprodukowalność — Osoba A / Osoba C (Tydzień 3–4)
- [ ] Dodać eksport zbiorczych wyników eksperymentów E1, E2, E3 (w tym macierzy 4×4 oraz wartości Shapleya) nie tylko do JSON, ale również do formatu **CSV**, gotowego do bezpośredniego wklejenia do analizy statystycznej i raportu.
- [ ] Zapisać w każdym pliku wynikowym pełne metadane eksperymentu: dokładną nazwę i wersję modelu Groq, temperaturę, wersję promptów/schematu oraz znacznik czasu, gwarantując pełną odtwarzalność wyników badawczych.
