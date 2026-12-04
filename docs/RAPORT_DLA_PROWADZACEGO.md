# Raport statusowy projektu – LLM Peer Review

System **LLM Peer Review** symuluje wieloagentowy proces recenzowania artykułów naukowych z wykorzystaniem modeli LLM (Groq API) oraz porównuje wpływ strategii redakcyjnych na trafność decyzji, stabilność ocen i koszt obliczeniowy. Obecny etap prac domyka pełną infrastrukturę eksperymentalną **E2** (8 przypadków testowych, dwustopniową strukturę redakcji AE/EiC, dobór recenzentów z puli, wielorundową dyskusję R3, ewaluację i eksport CSV oraz panel inspekcji w React). Kolejnym krokiem po walidacji E2 będą etapy **E1** (agent autora i rewizje artykułu) oraz **E3** (macierz kombinacji strategii autora i redakcji).

---

## 1. Architektura, modele i izolacja danych

- **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2 (`pydantic-settings`), klient Groq SDK (`backend/peer_review/llm_client.py`) z walidacją JSON, retry (`max_retries=2`), pomiarem `duration_ms` oraz zliczaniem tokenów (`prompt_tokens`, `completion_tokens`, `total_tokens`).
- **Modele danych (`backend/peer_review/models.py`):** rozszerzone o typy `ReviewerSelection` (`fixed`, `random`, `expertise`, `complementary`), wielotematyczne profile `ReviewerProfile` (`topic_expertise` w `[0, 1]`, `responsiveness`, `dominance`, `agreeableness`, `criticality`, `expertise`), `Paper` z listą `topics` i `version`, statusy `RunStatus` (w tym `PARTIAL` przy częściowych błędach strategii), `StrategyEvaluation`, `StrategyResult` oraz `ExperimentRun` przechowujący `configuration` (m.in. `source_sha256`, parametry LLM, ślad doboru recenzentów), `paper_snapshot`, `review_usage` i `strategy_errors`.
- **Pełna izolacja etykiet referencyjnych (`expected_decision`, `known_issues`):**
  - `ReviewCase.public_paper()` zwraca głęboką kopię obiektu `Paper` pozbawioną pól ewaluacyjnych.
  - `ReviewCase.public_review_input()` udostępnia wyłącznie `paper` i `reviewers` — bez `expected_decision`, `known_issues` i `reviews`.
  - Agenci (`ReviewerAgent`, `EditorAgent`, `AssociateEditorAgent`, `EditorInChiefAgent`) oraz polityki doboru recenzentów (`reviewer_selection.py`) nigdy nie otrzymują etykiety `expected_decision` ani `known_issues` w promptach czy argumentach — jest to dodatkowo weryfikowane asercjami w testach automatycznych.

---

## 2. Rozdzielenie ról redakcyjnych oraz nowe moduły (`backend/peer_review/`)

- **`AssociateEditorAgent` (`agents/associate_editor.py`):**
  - `assign(...)` — deterministyczny dobór recenzentów z puli kandydatów (`select_reviewers`).
  - `moderate(...)` — deterministyczna (bez wywołania LLM) interwencja moderacyjna w rundzie R3 w przypadku rozbieżności głosów (`disagreement`) lub wysokiego sygnału dominacji (`high_dominance_cue`, gdy `dominance >= 0.8` i aktywne `expose_dominance`).
  - `recommend(...)` — synteza artykułu, profili i recenzji przez LLM prowadząca do rekomendacji (`accept`, `reject` lub `needs_additional_review`), bez prawa do decyzji końcowej.
- **`EditorInChiefAgent` (`agents/editor_in_chief.py`):**
  - `decide(...)` — niezależny decydent końcowy otrzymujący artykuł, profile, recenzje oraz rekomendację AE; wydaje ostateczny werdykt (`EditorOutput`) i może nadpisać rekomendację `AssociateEditorAgent` (z uzasadnieniem rozbieżności).
- **Dobór recenzentów (`strategies/reviewer_selection.py`):**
  - Wspólna pula 8 profili (`reviewer_pool()`) o zróżnicowanych specjalizacjach (`methodologist`, `statistician`, `education`, `ml`, `clinical`, `hci`, `health`, `generalist`).
  - Trzy deterministyczne polityki wyboru z puli w trybie `llm`: `random` (losowanie z ziarnem `selection_seed`), `expertise` (najwyższe średnie dopasowanie tematyczne `topic_score`, następnie `expertise`) oraz `complementary` (maksymalizacja krańcowego pokrycia tematów `topics` artykułu), zwracające ślad decyzji `selection_trace`.
- **Analiza dynamiki dyskusji (`discussion.py`):**
  - `round_metrics(before, after, profiles)` — oblicza liczbę zmian głosów (`changed_count`), wskaźnik stabilności (`stability`), liczbę zarzutów przed/po oraz opisowe miary zbieżności z większością (`majority_alignment_rate`) i z recenzentami dominującymi (`dominant_alignment`).
  - `scenario_profiles(case, scenario)` — generuje dopasowane profile dla R3 (`natural`, `neutral_minority`, `dominant_minority`), zmieniając wyłącznie parametr `dominance` wybranego recenzenta mniejszości (`0.95` vs `0.5`) bez naruszania zamrożonych recenzji początkowych i `expected_decision`.
- **Ewaluacja i eksport (`evaluation.py`):**
  - `evaluate_decision` / `evaluate_decisions` — wylicza `correct`, `false_accept`, `false_reject`, `unresolved`.
  - `summarize_runs` — agreguje wyniki po strategiach (dokładność `accuracy`, `false_accept_rate`, `false_reject_rate`, `unresolved_rate`), oddziela przebiegi `FINISHED`, `PARTIAL` i `FAILED`, zlicza `strategy_errors` oraz zużycie tokenów i średni czas.
  - `export_summary_csv` — eksportuje tabelę wyników i kosztów (z rozbiciem na koszt wspólnych recenzji `shared_review_*` oraz koszt danej strategii) do pliku CSV.
- **Ładowanie przypadków (`fixtures.py`), orkiestrator (`service.py`) i API (`api/peer_review.py`):**
  - `fixtures.py` udostępnia `list_cases()`, `load_case()` i `load_all_cases()` z walidacją identyfikatorów przeciwko path traversal.
  - `service.py` realizuje pełny przepływ E2 na zamrożonym zestawie recenzji (`frozen_case`), izoluje błędy pojedynczych strategii (status `PARTIAL`), zapisuje migawkę konfiguracji i `source_sha256` oraz rozdziela `review_usage` od kosztów strategii.
  - `api/peer_review.py` wystawia m.in. `GET /api/peer-review/cases`, `GET /api/peer-review/cases/{case_id}`, `POST /api/peer-review/runs` (rozszerzony o parametry doboru recenzentów, wielorundowej dyskusji R3 i trybu `dual_editor` w R4), `GET /api/peer-review/runs`, `GET /api/peer-review/runs/{run_id}` oraz `GET /api/peer-review/summary`.

---

## 3. Mechanizmy strategii redakcyjnych E2 (`R1–R4`)

Wszystkie strategie przyjmują ten sam zamrożony obiekt `ReviewCase` i zwracają ujednolicony model `EditorialDecision`:

| Kod | ID strategii | Mechanizm działania | Koszt wywołań LLM |
| --- | --- | --- | --- |
| **R1** | `majority` | Zwykła większość głosów (`accept` vs `reject`). Przy remisie zwraca `needs_additional_review` (`score = 0.5`). | 0 |
| **R2** | `expertise_weighted` | Głosowanie ważone parametrem `expertise` recenzentów. Przy remisie (różnica wag poniżej 1e-9) zwraca `needs_additional_review`. | 0 |
| **R3** | `reviewer_discussion` | Od 1 do 5 synchronicznych rund (`discussion_rounds`): recenzenci dostają własną recenzję oraz zanonimizowane opinie innych (`Peer Reviewer 1`, `Peer Reviewer 2`, ...) z opcjonalną moderacją AE (`moderation`), sygnałem dominacji (`expose_dominance`) i wcześniejszym zatrzymaniem przy stabilnych głosach (`stop_on_stable`); końcowa agregacja przez `expertise_weighted`. | `N × liczba_rund` (domyślnie 3 przy 1 rundzie) |
| **R4** | `adaptive_editorial` | Szybka ścieżka (`fast_path`) przy pełnej jednomyślności recenzentów (`0` wywołań). Przy sporze: tryb klasyczny (`EditorAgent`) albo tryb dwustopniowy (`dual_editor=True`): rekomendacja `AssociateEditorAgent`, opcjonalny dobór dodatkowych recenzentów z puli (do `max_extra_reviews`, zakres `0..2`), następnie decyzja końcowa `EditorInChiefAgent`. | 0 przy zgodzie; 1 (`EditorAgent`) lub 2+ (`AE` + ew. `extra_reviews` + `EiC`) |

---

## 4. Zbiór 8 przypadków testowych (`backend/data/cases/case_001.json` – `case_008.json`)

Zbiór danych testowych został rozszerzony z 1 do **8 zbalansowanych przypadków** (4 `reject` i 4 `accept`), z których każdy zawiera zdefiniowane `topics`, profile 3 recenzentów, deterministyczne recenzje `fixture` oraz (dla przypadków wadliwych) listę `known_issues`:

| ID | Tytuł artykułu | `expected_decision` | Wstrzyknięte błędy metodologiczne lub dobre praktyki |
| --- | --- | --- | --- |
| `case_001` | *Wpływ technologii AI na edukację* | `reject` | Zbyt mała próba (15 studentów), brak reprezentatywności i nieuprawnione uogólnienie wniosków na wszystkie uczelnie. Ekspert (`0.9`) odrzuca, dwaj słabsi recenzenci (`0.5`, `0.3`) akceptują. |
| `case_002` | *Skuteczność aktywnego uczenia w nauczaniu algorytmiki: badanie randomizowane* | `accept` | Poprawna randomizacja (N=240, 120 vs 120), ślepo oceniany egzamin, raportowanie wielkości efektu (p < 0.001, d Cohena = 0.58, 95% CI) i jawne omówienie ograniczeń; jednomyślne `accept` (3/3). |
| `case_003` | *Wykrywanie chorób serca z dokładnością 99.4% przy użyciu lasów losowych* | `reject` | Krytyczny wyciek danych (`data leakage`: SMOTE, standaryzacja i selekcja cech przed podziałem 80/20), brak walidacji krzyżowej i baseline'ów oraz nieuprawniony wniosek kliniczny; ekspert (`0.95`) odrzuca, juniorzy (`0.4`, `0.25`) akceptują. |
| `case_004` | *Porównanie kwantyzacji 4-bitowej i 8-bitowej dla modeli językowych na sprzęcie konsumenckim* | `accept` | Rzetelna ewaluacja 7B/13B (FP16, INT8, NF4, GPTQ-4bit) na 4 benchmarkach, 5 powtórzeń z różnymi ziarnami, raportowanie odchylenia standardowego, VRAM i tok/s oraz otwarte repozytorium; słaby junior (`0.3`) odrzuca z powodu braku nowej metody. |
| `case_005` | *Aplikacja wellness jako główna przyczyna spadku absencji chorobowej w przedsiębiorstwie* | `reject` | Mylenie korelacji z przyczynowością (projekt pre/post bez grupy kontrolnej), silne zmienne zakłócające (zima vs wiosna, wdrożenie pracy hybrydowej) i niska adopcja (34/120 osób); ekspert i ogólny odrzucają, junior akceptuje. |
| `case_006` | *Certyfikowana odporność grafowych sieci neuronowych na perturbacje krawędzi* | `accept` | Formalny dowód twierdzenia, porównanie z 4 baseline'ami na 3 zbiorach w 10 podziałach oraz studium ablacyjne; ekspert (`0.9`) akceptuje, dwaj mniej kompetentni recenzenci (`0.45`, `0.35`) odrzucają z powodu trudnej notacji. |
| `case_007` | *Istotny wpływ koloru tła interfejsu na czas rozwiązywania zadań logicznych* | `reject` | Klasyczny p-hacking (20 testów t-Studenta na 40 osobach bez korekty wielokrotnych porównań) i selektywne raportowanie jednego wyniku p = 0.048 z pominięciem 19 nieistotnych analiz; jednomyślne `reject` (3/3). |
| `case_008` | *Przegląd systematyczny metod wykrywania halucynacji w dużych modelach językowych (2022–2025)* | `accept` | Przegląd zgodny z wytycznymi PRISMA (4 bazy, 412 prac ocenionych przez 2 anotatorów, kappa Cohena = 0.84, 84 włączone prace), taksonomia metod i ocena ryzyka stronniczości; junior (`0.3`) odrzuca za brak nowej architektury. |

---

## 5. Komponent frontendowy `ReviewInspector.jsx`

Nowy moduł `frontend/src/pages/ReviewInspector.jsx` (wspierany przez `reviewInspectorUtils.js` i osadzony w `PeerReview.jsx`) dostarcza dwa widoki inspekcyjne:
- **`CasePreview`:** podgląd wybranego przypadku przed uruchomieniem eksperymentu — wyświetla treść artykułu (`Paper`), profile recenzentów (`Profiles`), gotowe recenzje `fixture` (gdy aktywny tryb `fixture`) oraz zwijaną sekcję referencyjną `expected_decision` / `known_issues` z czytelnym oznaczeniem, że nie trafia ona do promptów agentów.
- **`ReviewInspector`:** szczegółowy inspektor zapisanego przebiegu (`ExperimentRun`) podzielony na 5 zakładek:
  1. *Recenzje i zarzuty* — początkowe recenzje wraz z opisem i wagą (`severity`) każdego zarzutu.
  2. *Artykuł* — zapisana migawka `paper_snapshot` z danego przebiegu.
  3. *Agenci* — profile recenzentów, użyta polityka doboru (`reviewer_selection`), ziarno, ślad wyboru `selection_trace` oraz lista kandydatów z puli.
  4. *Dyskusja R3* — historia wszystkich rund (`round_history`), stabilność głosów, wskaźniki przejścia do większości / recenzenta dominującego, interwencje moderacyjne AE oraz porównanie recenzji *Przed* i *Po*.
  5. *Decyzje R1–R4* i *Walidacja* — rekonstrukcja arytmetyki głosów (`voteBreakdown`), ścieżka R4 (`fast_path`, `editor_escalation`, `dual_editor` z historią rekomendacji AE, dodatkowymi recenzjami i decyzją EiC), błędy strategii (`strategy_errors`) oraz porównanie ze wzorcem.

---

## 6. Wyniki testów i stan katalogu przebiegów (`backend/data/runs/`)

- **Weryfikacja składni i frontendu wykonana bezpośrednio na obecnym kodzie:**
  - `python -m compileall -q backend` zakończone kodem `0` (brak błędów składniowych w całym backendzie).
  - Testy jednostkowe frontendu (`node --test tests/reviewInspector.test.js`) przeszły w komplecie (**3/3 testy zaliczone**): weryfikacja zliczania głosów i wag `case_001`, obsługa brakujących danych historycznych oraz przeliczanie głosów po rewizji.
- **Zestaw testów backendu (`backend/tests/` — łącznie 53 funkcje testowe w 9 plikach):**
  - `test_editorial.py` (9 testów `unittest`): strategie R1–R4, remisy, walidatory modeli, R3 ze stubem LLM, szybka ścieżka R4, zapis i orkiestracja.
  - `test_fixtures.py` (5 testów): lista i załadunek wszystkich 8 przypadków (4 `accept`, 4 `reject`), obecność `known_issues`, izolacja `public_review_input()` / `public_paper()`, ochrona przed path traversal.
  - `test_storage.py` (3 testy): zapis/odczyt/listowanie przebiegów, walidacja `run_id`, obsługa braku pliku.
  - `test_evaluation.py` (2 testy): ewaluacja wszystkich typów wyników (`correct`, `false_accept`, `false_reject`, `unresolved`), wykluczenie `FAILED` ze średnich w `summarize_runs`, eksport CSV.
  - `test_integration.py` (6 testów): pełne uruchomienie E2 dla R1–R4 z `FakeLLMClient`, weryfikacja braku wycieku `expected_decision`/`known_issues` do promptów, szybka ścieżka R4 w trybie `llm`, zapis przebiegu ze statusem `FAILED`, testy endpointów API.
  - `test_foundation.py` (10 testów): zmienna liczba recenzentów (`1, 2, 4, 5`), walidacja błędnych paneli, remis przy parzystej liczbie recenzentów, częściowa awaria strategii (`PARTIAL`), brak klucza Groq nieblokujący baz `fixture`, migawka konfiguracji i `source_sha256`, mianowniki wskaźników błędów i wsteczna kompatybilność starszych plików przebiegów.
  - `test_editorial_stage2.py` (7 testów): reprodukowalność i unikalność doboru z puli (`random`, `expertise`, `complementary`), uruchomienie z pulą w trybie `llm`, odrzucenie doboru z puli w trybie `fixture`, przepływ `dual_editor` (AE -> dodatkowa recenzja -> EiC nadpisujący AE), budżet `max_extra_reviews=0`, szybka ścieżka przy jednomyślności.
  - `test_discussion_stage3.py` (8 testów): wielorundowa dyskusja R3 (2 rundy, zamrożona migawka, zapis w `storage`), wczesne zatrzymanie `stop_on_stable`, moderacja AE i sygnały `dominance`, dopasowane scenariusze (`neutral_minority` vs `dominant_minority`), metryki zbieżności, walidacja zakresu `discussion_rounds` (`1..5`) w API, izolacja błędnego scenariusza do statusu `PARTIAL`.
  - `test_case_preview.py` (3 testy): podgląd przypadku `GET /api/peer-review/cases/{case_id}` oraz obsługa kodów `404` i `400`.
  - *Uwaga środowiskowa:* w bieżącym systemowym interpreterze Python nie są zainstalowane pakiety z `backend/requirements.txt` i `backend/requirements-dev.txt` (`pytest`, `fastapi`, `pydantic`, `groq`), dlatego pełne wykonanie `pytest` wymaga uruchomienia w dedykowanym środowisku projektu z zainstalowanymi zależnościami.
- **Stan `backend/data/runs/`:** katalog zawiera obecnie wyłącznie plik `.gitkeep` (brak zapisanych plików JSON z uruchomień w repozytorium).

---

## 7. Zaktualizowana tabela statusu projektu

| Element projektu | Status | Zakres i dalsze działania |
| --- | --- | --- |
| Szkielet FastAPI, Pydantic v2, klient Groq (`llm_client.py`), zapis (`storage.py`) | **Zrobione** | Retry JSON, pomiar czasu i tokenów, obsługa statusów `FINISHED` / `PARTIAL` / `FAILED`, `source_sha256`. |
| Agenci redakcyjni i recenzenci (`ReviewerAgent`, `EditorAgent`, `AssociateEditorAgent`, `EditorInChiefAgent`) | **Zrobione** | Pełne rozdzielenie rekomendacji AE i decyzji końcowej EiC oraz pełna izolacja `expected_decision`. |
| Strategie E2 (`R1–R4`), dobór recenzentów (`reviewer_selection.py`) i dynamika R3 (`discussion.py`) | **Zrobione** | R1–R4, dobór z puli 8 profili, 1–5 rund R3 z moderacją i scenariuszami dominacji, tryb `dual_editor`. |
| Zbiór przypadków testowych (`backend/data/cases/case_001.json` – `case_008.json`) | **Zrobione** | 8 zbalansowanych przypadków (4 `accept`, 4 `reject`) z `topics` i `known_issues`. |
| Moduł ewaluacji (`evaluation.py`), API (`api/peer_review.py`) i UI (`PeerReview.jsx`, `ReviewInspector.jsx`) | **Zrobione** | Agregacja metryk, eksport CSV, podgląd przypadku i 5-zakładkowy inspektor przebiegów. |
| Testy automatyczne (`backend/tests/` i `frontend/tests/`) | **Zrobione** | 53 funkcje testowe backendu (składnia OK; `pytest` do odpalenia w env z `requirements-dev.txt`) + 3/3 testy frontendu zaliczone. |
| Eksperyment **E1** (`AuthorAgent`, rewizje `v1 → v2`, strategie `A1–A4`) | **Do zrobienia** | Dodanie `AuthorAgent`, metody `re_review`, wersjonowania artykułu i widoku porównania wersji w UI. |
| Eksperyment **E3** (macierz `A1–A4 × R1–R4`, stabilność, koszty) | **Do zrobienia** | Orkiestrator macierzy 4×4, powtórzenia eksperymentów i zbiorcza wizualizacja kosztów/trafności. |
