# Dokumentacja techniczna – LLM Peer Review

Szczegółowa dokumentacja architektury, modeli danych, agentów LLM, strategii redakcyjnych, API oraz interfejsu użytkownika systemu **LLM Peer Review**.

---

## 1. Architektura systemu

System składa się z lekkiego frontendu w Reactcie komunikującego się po HTTP/JSON z backendem FastAPI. Cała logika domenowa procesu recenzowania jest odizolowana w pakiecie `backend/peer_review/`.

```text
+----------------------------------+
|  Frontend (React + Vite :5173)   |
|  frontend/src/pages/PeerReview   |
+----------------+-----------------+
                 | HTTP / JSON (fetch)
                 | GET  /api/peer-review/cases
                 | POST /api/peer-review/runs
                 | GET  /api/peer-review/runs/{run_id}
                 v
+----------------------------------+
|  FastAPI (:8000)                 |
|  backend/api/main.py             |
|  backend/api/peer_review.py      |
+----------------+-----------------+
                 |
                 v
+----------------------------------+       +----------------------------------+
|  Orkiestracja                    | ----> |  Warstwa zapisu                  |
|  peer_review/service.py          |       |  peer_review/storage.py          |
|  (run_e2_experiment)             |       |  data/cases/*.json               |
+--------+----------------+--------+       |  data/runs/{run_id}.json         |
         |                |                +----------------------------------+
         |                v
         |       +----------------------------------+
         |       |  Strategie redakcyjne E2         |
         |       |  peer_review/strategies/         |
         |       |  editorial.py (R1, R2, R3, R4)   |
         |       +--------+-------------------------+
         |                |
         v                v
+----------------------------------+
|  Agenci LLM                      |
|  peer_review/agents/reviewer.py  |
|  peer_review/agents/editor.py    |
+----------------+-----------------+
                 |
                 v
+----------------------------------+       +----------------------------------+
|  Klient Groq (Structured JSON)   | ----> |  Groq API                        |
|  peer_review/llm_client.py       |       |  (model z backend/.env)          |
+----------------------------------+       +----------------------------------+
```

---

## 2. Model danych (`backend/peer_review/models.py`)

Wszystkie struktury danych i reguły walidacji oparte są na **Pydantic v2**:

### Enumy
- **`Recommendation`** (`str, Enum`): ocena pojedynczego recenzenta lub decyzja referencyjna przypadku:
  - `"accept"` (`ACCEPT`)
  - `"reject"` (`REJECT`)
- **`EditorialOutcome`** (`str, Enum`): końcowa decyzja strategii redakcyjnej:
  - `"accept"` (`ACCEPT`)
  - `"reject"` (`REJECT`)
  - `"needs_additional_review"` (`NEEDS_ADDITIONAL_REVIEW`) — zwracane przy remisie (R1/R2) lub gdy `EditorAgent` uzna materiał za niejednoznaczny (R4).
- **`DecisionStrategy`** (`str, Enum`): identyfikatory strategii E2:
  - `"majority"` (`MAJORITY` — R1)
  - `"expertise_weighted"` (`EXPERTISE_WEIGHTED` — R2)
  - `"reviewer_discussion"` (`REVIEWER_DISCUSSION` — R3)
  - `"adaptive_editorial"` (`ADAPTIVE_EDITORIAL` — R4)

### Modele domenowe
- **`Paper`**: `id: str`, `title: str`, `abstract: str`, `content: str = ""`, `version: int = 1` (`ge=1`).
- **`ReviewerProfile`**: `id: str`, `name: str`, `expertise: float` (`0.0..1.0`), `criticality: float = 0.5` (`0.0..1.0`), `agreeableness: float = 0.5` (`0.0..1.0`), `dominance: float = 0.5` (`0.0..1.0`).
- **`ReviewIssue`**: `description: str`, `severity: int` (`1..5`), `justification: str = ""`.
- **`Review`**: `paper_id: str`, `reviewer_id: str`, `recommendation: Recommendation`, `issues: list[ReviewIssue]`, `justification: str = ""`.
- **`ReviewCase`**: `paper: Paper`, `reviewers: list[ReviewerProfile]`, `reviews: list[Review]`, `expected_decision: Recommendation`.
  - **Walidator `validate_case`:** wymusza dokładnie **3 różnych recenzentów**, dokładnie **3 recenzje**, pełne dopasowanie `reviewer_id` między recenzjami i profilami (bez duplikatów) oraz zgodność `paper_id` każdej recenzji z `paper.id`.

### Modele metryk i przebiegu eksperymentu
- **`LLMUsage`**: `model: str = ""`, `prompt_tokens: int = 0`, `completion_tokens: int = 0`, `total_tokens: int = 0`, `duration_ms: float = 0.0`.
- **`EditorialDecision`**: wynik pojedynczej strategii (`paper_id`, `strategy`, `recommendation: EditorialOutcome`, `justification`, `score` w `0.0..1.0`, `duration_ms`, `usage: LLMUsage | None`, `metadata: dict`).
- **`StrategyResult`**: wynik strategii w ramach przebiegu eksperymentu — pola jak w `EditorialDecision` plus `correct: bool` (porównanie `recommendation` z `expected_decision`).
- **`ExperimentRun`**: pełny zapis uruchomienia (`run_id`, `case_id`, `paper_id`, `review_source: "fixture" | "llm"`, `status: "completed" | "failed"`, `expected_decision`, `reviewers`, `reviews`, `results`, `total_duration_ms`, `total_usage`, `created_at`, `error: str | None`).

---

## 3. Klient LLM i agenci (`llm_client.py`, `agents/`)

### `LLMClient` (`backend/peer_review/llm_client.py`)
- Wydzielony wrapper na `groq.Groq` korzystający z `settings.groq_api_key` i `settings.groq_model`.
- **`generate_structured(system_prompt, user_prompt, schema, max_retries=2, temperature=0.4, max_tokens=1200) -> tuple[T, LLMUsage]`:**
  - Zdejmuje ewentualne bloki Markdown (`` ```json ... ``` ``).
  - Parsuje JSON i waliduje go przez `schema.model_validate(...)`.
  - W razie pustej odpowiedzi, błędu `JSONDecodeError` lub `ValidationError` ponawia próbę do `max_retries` razy, przekazując modelowi komunikat błędu do poprawy.
  - Sumuje zużycie tokenów z `response.usage` oraz mierzy czas wykonania (`duration_ms`) przez `time.perf_counter()`.
  - Po wyczerpaniu prób lub przy błędzie API rzuca jawny wyjątek `LLMClientError`.

### `ReviewerAgent` (`backend/peer_review/agents/reviewer.py`)
- Przyjmuje `ReviewerProfile` i opcjonalnie `LLMClient`.
- Buduje prompt systemowy na bazie cech profilu (`expertise`, `criticality`, `agreeableness`, `dominance`), nakazując ocenę merytoryczną bez zmyślania szczegółów.
- **Izolacja od ground truth:** agent otrzymuje wyłącznie `Paper` (tytuł, abstrakt, treść) — nigdy nie ma dostępu do `expected_decision`.
- **`review_with_usage(paper) -> tuple[Review, LLMUsage]`** (oraz skrót `review(paper) -> Review`): generuje pierwszą recenzję ustrukturyzowaną do `ReviewerOutput`.
- **`revise_review(paper, own_review, peer_reviews) -> tuple[Review, LLMUsage]`**: wykorzystywana w strategii R3. Recenzent dostaje artykuł, swoją pierwotną recenzję oraz **zanonimizowane** recenzje pozostałych 2 recenzentów (`Peer Reviewer 1`, `Peer Reviewer 2` bez `reviewer_id` i nazwisk) i może podtrzymać lub zmienić ocenę.

### `EditorAgent` (`backend/peer_review/agents/editor.py`)
- Agent Associate Editor / Editor-in-Chief używany w strategii R4 przy sporze lub remisie.
- **`decide(case) -> tuple[EditorOutput, LLMUsage]`**: przekazuje do LLM treść artykułu oraz wszystkie 3 recenzje połączone z pełnymi profilami recenzentów. Zwraca `recommendation` (`accept` | `reject` | `needs_additional_review`), `score` (`0.0..1.0`) oraz `justification`.

---

## 4. Strategie redakcyjne E2 (`backend/peer_review/strategies/editorial.py`)

Wszystkie cztery funkcje przyjmują `ReviewCase` i zwracają `EditorialDecision`:

1. **R1 – `majority_based(case)`:**
   - Zlicza głosy `ACCEPT` vs `REJECT`.
   - Przy remisie zwraca `EditorialOutcome.NEEDS_ADDITIONAL_REVIEW`; w przeciwnym razie decyzję większości. `score` to udział głosów za akceptacją (`accept_count / len(reviews)`). Koszt LLM: `0` tokenów.

2. **R2 – `expertise_weighted(case)`:**
   - Sumuje wagi `expertise` recenzentów głosujących za `ACCEPT` i `REJECT`.
   - Wymaga `sum(expertise) > 0`. Przy remisie (`abs(accept_weight - reject_weight) < 1e-9`) zwraca `EditorialOutcome.NEEDS_ADDITIONAL_REVIEW`. `score` to `accept_weight / total_weight`. Koszt LLM: `0` tokenów.

3. **R3 – `reviewer_discussion(case, llm_client=None)`:**
   - Przeprowadza **1 rundę dyskusji**: każdy z 3 recenzentów otrzymuje zanonimizowane recenzje pozostałych dwóch przez `ReviewerAgent.revise_review(...)`.
   - Zaktualizowane 3 recenzje są następnie agregowane przez `expertise_weighted(...)`.
   - Zlicza łączne `LLMUsage`, czas `duration_ms` oraz zapisuje w `metadata` listę zmian głosów (`changed_votes`) i zrewidowane recenzje (`revised_reviews`).

4. **R4 – `adaptive_editorial(case, llm_client=None)`:**
   - **Ścieżka szybka (konsensus 3/3):** gdy wszyscy recenzenci są zgodni (`accept_count == 3` lub `reject_count == 3`), natychmiast zwraca `ACCEPT` (`score=1.0`) lub `REJECT` (`score=0.0`) przy **0 dodatkowych wywołań LLM** (`metadata.mode = "fast_path"`).
   - **Eskalacja (spór lub remis):** wywołuje `EditorAgent.decide(case)`, który analizuje artykuł, recenzje i profile recenzentów (`metadata.mode = "editor_escalation"`, `llm_calls = 1`).

---

## 5. Orkiestracja, zapis i format danych (`service.py`, `storage.py`, `backend/data/`)

### Przebieg `run_e2_experiment` (`backend/peer_review/service.py`)
1. Normalizuje listę strategii (domyślnie uruchamia wszystkie 4: R1–R4).
2. Ładuje przypadek przez `load_case(case_id)` z `backend/data/cases/{case_id}.json`.
3. Pobiera 3 recenzje zgodnie z `review_source`:
   - `"fixture"`: używa recenzji zapisanych w pliku przypadku.
   - `"llm"`: wywołuje `ReviewerAgent.review_with_usage` dla każdego z 3 profili.
4. **Zamrożenie recenzji:** buduje wspólny `frozen_case: ReviewCase` i przekazuje ten sam zestaw 3 recenzji do każdej wybranej strategii, co gwarantuje sprawiedliwe porównanie R1–R4.
5. Wylicza `correct` dla każdej strategii, sumuje `total_duration_ms` oraz `total_usage`, po czym zapisuje `ExperimentRun` ze statusem `"completed"` przez `save_run`.
6. **Obsługa błędów:** w przypadku wyjątku podczas generowania recenzji lub wykonywania strategii zapisuje `ExperimentRun` ze statusem `"failed"` i komunikatem w polu `error`, a następnie przekazuje wyjątek dalej.

### Zapis i walidacja identyfikatorów (`backend/peer_review/storage.py`)
- Funkcje `list_cases()`, `load_case(case_id)`, `save_run(run)`, `load_run(run_id)`.
- Wszystkie `case_id` i `run_id` są walidowane wyrażeniem `^[a-zA-Z0-9_-]+$` (ochrona przed path traversal).
- Przebiegi zapisywane są jako JSON w `backend/data/runs/{run_id}.json` (katalog istnieje w repo dzięki `.gitkeep`, a same pliki `*.json` są ignorowane przez `.gitignore`).

### Format przypadku (`backend/data/cases/case_001.json`)
```json
{
  "paper": {
    "id": "paper_001",
    "title": "Wpływ technologii AI na edukację",
    "abstract": "Badanie dotyczące zastosowania AI w edukacji.",
    "content": "Autor analizuje wyniki ankiety przeprowadzonej na 15 studentach...",
    "version": 1
  },
  "reviewers": [
    { "id": "reviewer_1", "name": "Ekspert metodologiczny", "expertise": 0.9, "criticality": 0.8 },
    { "id": "reviewer_2", "name": "Recenzent ogólny", "expertise": 0.5, "criticality": 0.4 },
    { "id": "reviewer_3", "name": "Początkujący recenzent", "expertise": 0.3, "criticality": 0.2 }
  ],
  "reviews": [ ... ],
  "expected_decision": "reject"
}
```

---

## 6. REST API (`backend/api/main.py`, `backend/api/peer_review.py`)

### `GET /health`
Sprawdzenie stanu serwisu:
```json
{
  "status": "ok",
  "service": "LLM Peer Review"
}
```

### `GET /api/peer-review/cases`
Zwraca listę dostępnych przypadków z `backend/data/cases/*.json`:
```json
{
  "cases": [
    {
      "case_id": "case_001",
      "paper_id": "paper_001",
      "title": "Wpływ technologii AI na edukację",
      "expected_decision": "reject",
      "reviewers_count": 3
    }
  ]
}
```

### `POST /api/peer-review/runs`
Uruchamia eksperyment E2, zamraża recenzje i zapisuje wynik.

**Request:**
```json
{
  "case_id": "case_001",
  "review_source": "fixture",
  "strategies": ["majority", "expertise_weighted", "reviewer_discussion", "adaptive_editorial"]
}
```
(`strategies` jest opcjonalne — `null` uruchamia wszystkie 4 strategie).

**Response (`200 OK`, obiekt `ExperimentRun`):**
```json
{
  "run_id": "run_a1b2c3d4e5f6",
  "case_id": "case_001",
  "paper_id": "paper_001",
  "review_source": "fixture",
  "status": "completed",
  "expected_decision": "reject",
  "reviewers": [ ... ],
  "reviews": [ ... ],
  "results": [
    {
      "strategy": "majority",
      "recommendation": "accept",
      "correct": false,
      "score": 0.6666666666666666,
      "justification": "Majority vote: ACCEPT=2, REJECT=1",
      "duration_ms": 0.05,
      "usage": { "model": "llama-3.1-8b-instant", "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "duration_ms": 0.0 },
      "metadata": {}
    }
  ],
  "total_duration_ms": 1240.5,
  "total_usage": { "model": "llama-3.1-8b-instant", "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "duration_ms": 0.0 },
  "created_at": "2026-12-04T20:00:00+00:00",
  "error": null
}
```
Kody błędów: `404` (brak przypadku), `400` (niepoprawny `case_id`, `review_source` lub nazwa strategii), `500` (błąd wykonania/LLM).

### `GET /api/peer-review/runs/{run_id}`
Pobiera zapisany przebieg po jego identyfikatorze (`404`, jeśli nie istnieje; `400`, jeśli `run_id` ma niedozwolone znaki).

---

## 7. Frontend (`frontend/src/pages/PeerReview.jsx`, `frontend/src/App.jsx`)

Ekran główny dostępny pod `/` oraz `/peer-review`, łączący się z `import.meta.env.VITE_API_URL || 'http://localhost:8000'`.

Funkcjonalności widoku:
- **Konfiguracja eksperymentu:** wybór `case_id` pobieranego z `GET /api/peer-review/cases`, przełącznik źródła recenzji (`fixture` vs `llm`), wybór dowolnego podzbioru strategii R1–R4.
- **Wczytywanie zapisanego przebiegu:** pole `run_id` + przycisk wywołujący `GET /api/peer-review/runs/{run_id}`.
- **Podsumowanie przebiegu:** `run_id`, `case_id`, `paper_id`, tryb, decyzja referencyjna, łączny czas (`total_duration_ms`) i zużycie tokenów (`total_usage.total_tokens`).
- **Tabela 3 zamrożonych recenzji:** recenzent, ekspertyza, rekomendacja (`ACCEPT`/`REJECT`), liczba uwag i maksymalna waga (`severity`), uzasadnienie.
- **Karty porównania R1–R4:** nazwa strategii, decyzja (`ACCEPT`, `REJECT`, `NEEDS ADDITIONAL REVIEW`), badge trafności (`Poprawna decyzja` / `Błędna decyzja`), `score`, czas wykonania (`ms`), zużycie tokenów oraz uzasadnienie.
- **Eksport:** przycisk pobierania pełnego JSON-a (`peer_review_{run_id}.json`).

---

## 8. Testy i dalszy rozwój (E1, E3)

### Testy jednostkowe (`backend/tests/test_editorial.py`)
Zestaw testów w `unittest` obejmuje:
- `majority_based` (R1) i `expertise_weighted` (R2) na `case_001` oraz weryfikację wartości `score`,
- obsługę remisu w `expertise_weighted` (`EditorialOutcome.NEEDS_ADDITIONAL_REVIEW`),
- walidację `ReviewCase` (wymóg 3 recenzentów) i `ReviewerProfile` (zakres `expertise`),
- `reviewer_discussion` (R3) z użyciem `_StubLLMClient` (sprawdzenie 3 zanonimizowanych wywołań, zmiany głosów i sumy tokenów),
- `adaptive_editorial` (R4) na jednomyślnej decyzji 3/3 (fast-path, `0` wywołań LLM, `0` tokenów),
- integrację `storage.py` (`list_cases`, `load_case`, `save_run`, `load_run`) oraz `service.run_e2_experiment` w trybie `fixture`.

### Kolejne etapy planu badawczego
- **Rozbudowa zbioru przypadków:** dodanie kolejnych artykułów testowych o zróżnicowanej jakości wraz z niezależną oceną referencyjną.
- **Eksperyment E1 (strategie autora A1–A4):** implementacja agenta autora, mechanizmu odpowiadania na uwagi recenzentów oraz wersjonowania artykułów (`Paper.version`).
- **Eksperyment E3 (optymalizacja łączna A×R):** badanie 16 kombinacji strategii autora i redakcji, wielokrotne powtórzenia eksperymentów, analiza kosztów tokenów/czasu oraz atrybucja wpływu (np. wartości Shapleya).
