# Dokumentacja techniczna – LLM Peer Review

Szczegółowa dokumentacja architektury, modeli danych, agentów LLM, strategii redakcyjnych E2, doboru recenzentów, wielorundowej dyskusji, ewaluacji, API oraz interfejsu użytkownika systemu **LLM Peer Review**.

---

## 1. Architektura systemu

System składa się z frontendu w Reactcie (`PeerReview.jsx`, `ReviewInspector.jsx`) komunikującego się po HTTP/JSON z backendem FastAPI. Cała logika domenowa procesu recenzowania jest odizolowana w pakiecie `backend/peer_review/`.

```text
+----------------------------------------+
|  Frontend (React + Vite :5173)         |
|  PeerReview.jsx + ReviewInspector.jsx  |
+-------------------+--------------------+
                    | HTTP / JSON (fetch)
                    | GET  /api/peer-review/cases
                    | GET  /api/peer-review/cases/{case_id}
                    | POST /api/peer-review/runs
                    | GET  /api/peer-review/runs
                    | GET  /api/peer-review/runs/{run_id}
                    | GET  /api/peer-review/summary
                    v
+----------------------------------------+
|  FastAPI (:8000)                       |
|  backend/api/main.py                   |
|  backend/api/peer_review.py            |
+-------------------+--------------------+
                    |
                    v
+----------------------------------------+     +------------------------------------+
|  Orkiestracja                          | --> |  Dane, zapis i ewaluacja           |
|  peer_review/service.py                |     |  fixtures.py (data/cases/*.json)   |
|  (run_e2_experiment)                   |     |  storage.py  (data/runs/*.json)    |
+----------+-------------------+---------+     |  evaluation.py (metryki + CSV)     |
           |                   |               +------------------------------------+
           |                   v
           |       +----------------------------------------+
           |       |  Strategie E2 i dynamika dyskusji      |
           |       |  strategies/editorial.py (R1–R4)       |
           |       |  strategies/reviewer_selection.py      |
           |       |  discussion.py (metryki i scenariusze) |
           |       +-------------------+--------------------+
           |                           |
           v                           v
+----------------------------------------+
|  Agenci LLM (peer_review/agents/)      |
|  reviewer.py, editor.py,               |
|  associate_editor.py, editor_in_chief.py|
+-------------------+--------------------+
                    |
                    v
+----------------------------------------+     +------------------------------------+
|  Klient Groq (Structured JSON)         | --> |  Groq API                          |
|  peer_review/llm_client.py             |     |  (model z backend/.env)            |
+----------------------------------------+     +------------------------------------+
```

---

## 2. Model danych (`backend/peer_review/models.py`)

Wszystkie struktury danych i reguły walidacji oparte są na **Pydantic v2**:

### Enumy
- **`Recommendation`**: `"accept"`, `"reject"` (ocena recenzenta lub etykieta referencyjna).
- **`EditorialOutcome`**: `"accept"`, `"reject"`, `"needs_additional_review"` (zwracane przy remisie w R1/R2 lub przez redaktora w R4).
- **`DecisionStrategy`**: `"majority"` (R1), `"expertise_weighted"` (R2), `"reviewer_discussion"` (R3), `"adaptive_editorial"` (R4).
- **`RunStatus`**: `"created"`, `"reviews_ready"`, `"editorial_decision"`, `"evaluated"`, `"finished"`, `"partial"` (gdy część strategii się powiodła, a część zgłosiła błąd), `"failed"`.
- **`ReviewSource`**: `"fixture"`, `"llm"`.
- **`ReviewerSelection`**: `"fixed"`, `"random"`, `"expertise"`, `"complementary"`.

### Modele domenowe
- **`Paper`**: `id`, `title`, `abstract`, `content`, `version` (`ge=1`), `topics: list[str]`.
- **`ReviewerProfile`**: `id`, `name`, `expertise` (`0..1`), `criticality` (`0..1`), `agreeableness` (`0..1`), `dominance` (`0..1`), `responsiveness` (`0..1`), `topic_expertise: dict[str, float]` (każda wartość w `[0, 1]`), `goal: str`.
- **`ReviewIssue`**: `description`, `severity` (`1..5`), `justification`.
- **`Review`**: `paper_id`, `reviewer_id`, `recommendation`, `issues: list[ReviewIssue]`, `justification`.
- **`ReviewCase`**: `paper`, `reviewers`, `reviews`, `expected_decision`, `known_issues: list[str]`, `source: str = "synthetic"`.
  - **Walidacja zmiennej liczby recenzentów (`validate_case`):** wymaga co najmniej 1 recenzenta, unikalnych `reviewer.id`, dokładnie jednej recenzji na recenzenta oraz zgodności `paper_id`.
  - **Izolacja etykiet referencyjnych:** `public_paper()` zwraca głęboką kopię `Paper` bez etykiet, a `public_review_input()` wyłącznie `paper` i `reviewers` (bez `expected_decision`, `known_issues` i `reviews`).

### Modele metryk i przebiegu eksperymentu
- **`LLMUsage`**: `model`, `calls`, `prompt_tokens`, `completion_tokens`, `total_tokens` (automatycznie synchronizowane z sumy `prompt_tokens + completion_tokens`), `duration_ms`.
- **`EditorialDecision`**: `paper_id`, `strategy`, `recommendation: EditorialOutcome`, `justification`, `score` (`0..1`), `duration_ms`, `usage`, `metadata`.
- **`StrategyEvaluation`**: `strategy`, `decision`, `expected_decision`, `correct`, `false_accept`, `false_reject`, `unresolved`.
- **`StrategyResult`**: łączy wynik decyzji, metryki ewaluacji (`correct`, `false_accept`, `false_reject`, `unresolved`), `score`, `justification`, `duration_ms`, `usage`, `metadata`.
- **`ExperimentRun`**: pełny zapis uruchomienia (`run_id`, `case_id`, `paper_id`, `review_source`, `status`, `model`, `created_at`, `expected_decision`, `known_issues`, `reviewers`, `reviews`, `decisions`, `evaluations`, `results`, `usage`, `total_usage`, `review_usage`, `total_duration_ms`, `error`, `strategy_errors`, `configuration` ze skrótami `source_sha256`, `paper_snapshot`).

---

## 3. Klient LLM i agenci (`llm_client.py`, `agents/`)

### `LLMClient` (`backend/peer_review/llm_client.py`)
- Wrapper na `groq.Groq` korzystający z `settings.groq_api_key` i `settings.groq_model`.
- **`generate_structured(system_prompt, user_prompt, schema, max_retries=2, ...)`:** zdejmuje bloki Markdown, waliduje JSON przez Pydantic, ponawia próbę z przekazaniem błędu walidacji, zlicza `calls`, tokeny oraz `duration_ms`; przy błędzie rzuca `LLMClientError`.

### Agenci (`backend/peer_review/agents/`)
- **`ReviewerAgent` (`reviewer.py`):** generuje recenzję (`review_with_usage(paper)`) i koryguje ją w R3 (`revise_review(paper, own_review, peer_reviews, moderation="", peer_dominance=None)`), widząc wyłącznie `Paper` oraz zanonimizowane opinie pozostałych recenzentów (`Peer Reviewer 1`, `Peer Reviewer 2`, ...). Nigdy nie otrzymuje `expected_decision` ani `known_issues`.
- **`EditorAgent` (`editor.py`):** klasyczny pojedynczy agent redaktora dla R4 (`editor_escalation`).
- **`AssociateEditorAgent` (`associate_editor.py`):**
  - `assign(paper, candidates, method, count, seed)` — deterministyczny dobór recenzentów z puli (`select_reviewers`),
  - `moderate(reviewers, reviews, expose_dominance=False)` — regułowa (0 wywołań LLM) wskazówka moderacyjna w R3 przy rozbieżności lub wysokiej dominacji,
  - `recommend(paper, reviewers, reviews)` — rekomendacja `EditorOutput` przez LLM (bez decyzji końcowej).
- **`EditorInChiefAgent` (`editor_in_chief.py`):**
  - `decide(paper, reviewers, reviews, ae_recommendation)` — niezależna decyzja końcowa w trybie `dual_editor` (może nadpisać rekomendację AE z uzasadnieniem).

---

## 4. Strategie E2, dobór recenzentów i dynamika R3

### Strategie redakcyjne (`backend/peer_review/strategies/editorial.py`)
1. **R1 – `majority_based(case)`:** zwykła większość głosów; remis -> `needs_additional_review` (`score = 0.5`). Koszt LLM: `0`.
2. **R2 – `expertise_weighted(case)`:** głosowanie ważone `expertise`; remis (`abs(accept_weight - reject_weight) < 1e-9`) -> `needs_additional_review`. Koszt LLM: `0`.
3. **R3 – `reviewer_discussion(case, llm_client=None, discussion_rounds=1, stop_on_stable=False, moderation=False, expose_dominance=False, discussion_scenario="natural")`:**
   - 1–5 synchronicznych rund dyskusji (wszyscy widzą wspólną migawkę poprzedniej rundy),
   - opcjonalne wczesne zatrzymanie przy braku zmian głosów (`stop_on_stable`), moderacja AE (`moderation`), sygnał dominacji (`expose_dominance`) oraz scenariusze profili z `discussion.py` (`natural`, `neutral_minority`, `dominant_minority`),
   - agregacja końcowa przez `expertise_weighted`, pełny zapis `round_history` i metryk `round_metrics` w `metadata`.
4. **R4 – `adaptive_editorial(case, llm_client=None, dual_editor=False, max_extra_reviews=1)`:**
   - **Jednomyślność (`fast_path`):** natychmiastowa decyzja przy 0 wywołań LLM.
   - **Rozbieżność (tryb klasyczny, `dual_editor=False`):** eskalacja do `EditorAgent` (`editor_escalation`).
   - **Rozbieżność (tryb dwustopniowy, `dual_editor=True`):** `AssociateEditorAgent.recommend()` -> przy `needs_additional_review` dobór do `max_extra_reviews` (`0..2`) dodatkowych recenzentów z `reviewer_pool()` i wygenerowanie ich recenzji -> `EditorInChiefAgent.decide()`.

### Dobór recenzentów (`backend/peer_review/strategies/reviewer_selection.py`)
- Wspólna pula 8 profili (`reviewer_pool()`).
- Deterministyczne metody wyboru w trybie `llm`: `random` (z `seed`), `expertise` (średnie `topic_score`, następnie `expertise`) oraz `complementary` (maksymalizacja krańcowego pokrycia tematów `topics`).

### Dynamika dyskusji (`backend/peer_review/discussion.py`)
- `round_metrics(before, after, profiles)` — liczy `changed_votes`, `changed_count`, `stability`, `majority_alignment_rate`, `dominant_alignment` i liczbę zarzutów przed/po.
- `scenario_profiles(case, scenario)` — generuje profile dla `neutral_minority` i `dominant_minority`, zmieniając wyłącznie `dominance` wybranego recenzenta mniejszości (`0.5` vs `0.95`).

---

## 5. Orkiestracja, zapis, przypadki i ewaluacja

- **`fixtures.py`:** `list_cases()`, `load_case()`, `load_all_cases()` z walidacją `^[a-zA-Z0-9_-]+$`. Zbiór obejmuje 8 syntetycznych przypadków (`case_001.json` – `case_008.json`: 4 `accept`, 4 `reject`).
- **`service.py` (`run_e2_experiment`):**
  - w trybie `llm` obsługuje dobór recenzentów z puli (w `fixture` dobór z puli jest odrzucany błędem `ValueError`),
  - zamraża recenzje w `frozen_case` i uruchamia wybrane strategie niezależnie — błąd pojedynczej strategii trafia do `strategy_errors` i daje status `PARTIAL` zamiast przerywać cały przebieg,
  - zapisuje pełną `configuration` (parametry LLM, ślad doboru, skróty `source_sha256` plików źródłowych), `paper_snapshot` oraz oddzielnie `review_usage` i koszt strategii.
- **`storage.py`:** `generate_run_id`, `save_run`, `load_run`, `list_runs` (zapis do `backend/data/runs/{run_id}.json`, ignorowanego w Git).
- **`evaluation.py`:** `evaluate_decision`, `evaluate_decisions`, `summarize_runs` (accuracy, `false_accept_rate`, `false_reject_rate`, `unresolved_rate`, wykluczenie `FAILED`) oraz `export_summary_csv` (eksport z rozbiciem na `shared_review_*` i koszty strategii).

---

## 6. REST API (`backend/api/main.py`, `backend/api/peer_review.py`)

- `GET /health` — status serwisu.
- `GET /api/peer-review/cases` — lista wszystkich 8 przypadków z metadanymi (`case_id`, `paper_id`, `title`, `expected_decision`, `reviewers_count`, `known_issues_count`, `source`).
- `GET /api/peer-review/cases/{case_id}` — podgląd pełnego przypadku dla operatora UI (`404` / `400`).
- `POST /api/peer-review/runs` — uruchomienie eksperymentu E2 z opcjonalnymi parametrami: `case_id`, `review_source`, `strategies`, `reviewer_selection`, `reviewer_count` (`1..8`), `selection_seed`, `dual_editor`, `max_extra_reviews` (`0..2`), `discussion_rounds` (`1..5`), `stop_on_stable`, `moderation`, `expose_dominance`, `discussion_scenario`.
- `GET /api/peer-review/runs` — lista zapisanych `run_id`.
- `GET /api/peer-review/runs/{run_id}` — odczyt zapisanego `ExperimentRun` (`404` / `400`).
- `GET /api/peer-review/summary` — zbiorcze podsumowanie `summarize_runs` ze wszystkich zapisanych przebiegów.

---

## 7. Frontend (`frontend/src/pages/PeerReview.jsx`, `ReviewInspector.jsx`)

- **`PeerReview.jsx`:** konfiguracja eksperymentu (przypadek, `fixture`/`llm`, metoda doboru i `reviewer_count`, opcje R3 i `dual_editor` w R4), historia przebiegów z `GET /api/peer-review/runs`, wczytywanie po `run_id`, karty porównania R1–R4 i eksport JSON.
- **`ReviewInspector.jsx` + `reviewInspectorUtils.js`:**
  - `CasePreview` — podgląd artykułu, profili, recenzji `fixture` oraz sekcji referencyjnej przed uruchomieniem.
  - `ReviewInspector` — 5 zakładek (`Recenzje i zarzuty`, `Artykuł`, `Agenci`, `Dyskusja R3`, `Decyzje R1–R4` + `Walidacja`) z rekonstrukcją arytmetyki głosów (`voteBreakdown`), historią rund R3 i ścieżką AE/EiC w R4.

---

## 8. Testy automatyczne

- **Backend (`backend/tests/` — 9 plików, 53 funkcje testowe):** `test_editorial.py`, `test_fixtures.py`, `test_storage.py`, `test_evaluation.py`, `test_integration.py`, `test_foundation.py`, `test_editorial_stage2.py`, `test_discussion_stage3.py`, `test_case_preview.py`. Uruchomienie w środowisku z `requirements-dev.txt`: `python -m pytest -q`.
- **Frontend (`frontend/tests/reviewInspector.test.js`):** 3 testy jednostkowe `voteBreakdown`. Uruchomienie: `node --test tests/reviewInspector.test.js`.

---

## 9. Metryki, eksport CSV, protokoły testowe i ograniczenia metodologiczne

### Definicje metryk i interpretacja wyników (`evaluation.py`, `discussion.py`)
- **Statusy przebiegu:** `finished` oznacza powodzenie wszystkich wybranych strategii, `partial` – części, a `failed` – brak ukończonej strategii lub błąd przygotowania przebiegu. Błędy poszczególnych strategii zapisywane są w `strategy_errors`. API zwraca zapisany wynik również wtedy, gdy wszystkie strategie zawiodą — należy sprawdzać pole `status`.
- **Podsumowania (`summarize_runs`):** uwzględniają ukończone strategie z przebiegów `finished` i `partial` oraz raportują `strategy_failures` (nieudana strategia nie jest automatycznie liczona jako błędna decyzja).
- **Wskaźniki błędów:**
  - `false_accept_rate` = błędne akceptacje / przypadki referencyjnie odrzucone (`expected_reject`),
  - `false_reject_rate` = błędne odrzucenia / przypadki referencyjnie zaakceptowane (`expected_accept`),
  - przy braku przypadków danej klasy wartość wynosi `null`; decyzje `needs_additional_review` są zliczane osobno (`unresolved_rate`), ale pozostają w mianownikach odpowiednich klas.
- **Eksport CSV (`export_summary_csv`):** pola `calls`, `prompt_tokens`, `completion_tokens`, `duration_ms` dotyczą konkretnej strategii; `llm_duration_ms` to czas raportowany przez klienta LLM; pola `shared_review_*` to koszt wspólnego generowania recenzji powtarzany w wierszu każdej strategii tego samego przebiegu (**nie należy sumować powtarzanych kosztów wspólnych**). Starsze zapisy bez `review_usage` mają puste pola wspólnego kosztu.
- **Miary dynamiki R3:** `stability`, `majority_alignment_rate` i `dominant_alignment` są **miarami opisowymi**, nie dowodem konformizmu ani przyczynowego wpływu. Brak uprawnionych obserwacji w mianowniku daje `null` (nie `0%`).

### Protokół testu kontrolowanego dla dyskusji R3
Dla porównania wpływu dominacji i moderacji na identycznych recenzjach początkowych:
1. Uruchom tryb `fixture` na `case_001` lub `case_006`, zaznacz wyłącznie strategię `R3`, ustaw `discussion_rounds = 2` i `stop_on_stable = false`.
2. Porównaj `discussion_scenario = "neutral_minority"` oraz `"dominant_minority"` z włączonym `expose_dominance = true` w obu wariantach.
3. Powtórz parę uruchomień z `moderation = true`. (Każda runda R3 wywołuje LLM również w trybie `fixture`).

### Zarejestrowany przebieg z żywym modelem LLM (01.12.2026)
- **Źródło:** `peer_review_case_001_20261201T230621Z_5b15094a.json` (model `openai/gpt-oss-20b`, tryb `llm`, `case_001`, stały dobór 3 recenzentów, 1 runda R3 bez moderacji i sygnałów dominacji, status `finished`).
- **Wynik decyzji:** wszystkie strategie R1–R4 zwróciły `REJECT` (4/4 zgodne ze wzorcem); wszyscy trzej recenzenci wykryli oba błędy referencyjne.
- **Dynamika R3:** liczba zarzutów wzrosła z 17 (`Ekspert: 6`, `Ogólny: 6`, `Początkujący: 5`) do 19 (`Ekspert: 6`, `Ogólny: 8`, `Początkujący: 5`); 0 zmian głosów (`stability = 1.0`, `majority_alignment_rate = null`).
- **Koszt i czas:** 6 wywołań LLM, 11 841 tokenów, 34,42 s (początkowe recenzje: 3 wywołania, 3 997 tokenów; R3: 3 wywołania, 7 844 tokeny / 30,31 s; R1/R2/R4 `fast_path`: 0 dodatkowych wywołań) — wobec wcześniejszego przebiegu: 7 wywołań, 14 239 tokenów, 51,67 s.

### Ograniczenia metodologiczne i techniczne
- Profile recenzentów (`expertise`, `topic_expertise`, `dominance`, `responsiveness`) są instrukcjami w prompcie / założeniami eksperymentalnymi, nie empirycznie zwalidowanymi kompetencjami modelu.
- Rejestracja kosztów wywołań LLM przerwanych wyjątkiem może być niepełna; skróty `source_sha256` i parametry wspierają odtwarzalność konfiguracji, lecz nie gwarantują identycznych odpowiedzi stochastycznego LLM.
- Pojedynczy przebieg (z pominięciem AE/EiC przez `fast_path` na krótkim syntetycznym artykule) nie stanowi podstawy do wniosków statystycznych ani dowodu skuteczności strategii.

