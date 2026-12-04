# Raport statusowy projektu – LLM Peer Review

Dokument podsumowuje aktualny stan prac nad systemem **LLM Peer Review**, zrealizowaną architekturę modułu E2, metodologię eksperymentów, dotychczasowe wyniki weryfikacji oraz plan kolejnych etapów.

---

## 1. Cel projektu i zakres badawczy (E1–E3)

Celem projektu jest budowa wieloagentowego systemu symulującego proces recenzowania artykułów naukowych z wykorzystaniem modeli LLM (Groq API) oraz zbadanie, jak różne strategie autorów i redakcji wpływają na trafność decyzji, stabilność ocen i koszt obliczeniowy (liczbę wywołań LLM, tokeny oraz czas).

Całość prac badawczych podzielona jest na trzy etapy:

- **E1 – Author Strategy Optimization:** badanie strategii odpowiadania na recenzje i poprawiania artykułu przez agenta autora (`A1–A4`) w pętli wielorundowej (`v1 → v2 → re-review`).
- **E2 – Editorial Strategy Optimization (główny cel obecnego etapu):** porównanie strategii podejmowania decyzji redakcyjnych (`R1–R4`) na zamrożonym zestawie trzech recenzji.
- **E3 – Joint Strategy Optimization:** łączne badanie macierzy kombinacji strategii autora i redakcji (`A1–A4 × R1–R4`) wraz z analizą kosztów i stabilności.

---

## 2. Architektura i stos technologiczny

Repozytorium zostało oczyszczone z kodu bazowego symulatora społeczności i zawiera wydzielony, spójny szkielet aplikacji dla procesu recenzowania:

- **Backend:** Python 3.11+, **FastAPI**, **Uvicorn**, **Pydantic v2** (`pydantic-settings`).
- **Klient LLM (`backend/peer_review/llm_client.py`):** wrapper `LLMClient` na **Groq SDK**, obsługujący ustrukturyzowane odpowiedzi JSON (`generate_structured`):
  - automatyczne zdejmowanie bloków Markdown i walidacja odpowiedzi przez schemat Pydantic,
  - mechanizm ponowień (`max_retries=2`) przy pustej odpowiedzi, błędnym JSON-ie lub błędzie walidacji schematu (z przekazaniem komunikatu błędu do poprawy),
  - pomiar czasu wykonania (`duration_ms`) oraz zliczanie tokenów (`prompt_tokens`, `completion_tokens`, `total_tokens`) z `response.usage`,
  - jawny wyjątek `LLMClientError` przy błędzie API lub wyczerpaniu prób.
  - Domyślny model w `backend/config.py`: `llama-3.1-8b-instant`; model zweryfikowany w teście integracyjnym z terminala: `openai/gpt-oss-20b`.
- **Frontend:** **React 18**, **Vite**, **Tailwind CSS** (`frontend/src/pages/PeerReview.jsx`), komunikujący się z backendem przez REST API (`/api/peer-review/cases`, `/api/peer-review/runs`, `/api/peer-review/runs/{run_id}`).

---

## 3. Agenci LLM (`backend/peer_review/agents/`)

- **`ReviewerAgent` (`reviewer.py`):** reprezentuje niezależnego recenzenta opisanego czterema parametrami profilu w skali `0.0..1.0`:
  - `expertise` (kompetencje metodologiczne i merytoryczne),
  - `criticality` (surowość oceny słabych stron),
  - `agreeableness` (konstruktywność stylu recenzji),
  - `dominance` (pewność formułowania sądów).
  Agent zwraca ustrukturyzowany obiekt `Review` zawierający `recommendation` (`accept` / `reject`), `justification` oraz listę błędów `ReviewIssue` (każdy z oceną dotkliwości `severity` w skali `1..5`).
  - **Izolacja danych:** recenzent otrzymuje wyłącznie obiekt `Paper` (`title`, `abstract`, `content`) — nie ma dostępu do pola `expected_decision` (wzorcowej decyzji przypadku) ani do zewnętrznych metadanych ewaluacyjnych.
  - Udostępnia metody `review_with_usage(paper)` (pierwsza recenzja) oraz `revise_review(paper, own_review, peer_reviews)` (korekta po zapoznaniu się z opiniami innych recenzentów w R3).
- **`EditorAgent` (`editor.py`):** agent redaktora (Associate Editor / Editor-in-Chief) uruchamiany w strategii R4 w przypadku sporu lub remisu. Analizuje treść artykułu (`Paper`), wszystkie 3 recenzje (`Review`) oraz pełne profile kompetencyjne recenzentów (`ReviewerProfile`), po czym zwraca `EditorOutput` z decyzją (`accept` / `reject` / `needs_additional_review`), wynikiem `score` (`0.0..1.0`) i uzasadnieniem.

---

## 4. Zaimplementowane strategie redakcyjne E2 (`backend/peer_review/strategies/editorial.py`)

Wszystkie strategie przyjmują `ReviewCase` i zwracają ujednolicony model `EditorialDecision`:

| Kod | Funkcja / ID | Mechanizm działania | Koszt dodatkowych wywołań LLM |
| --- | --- | --- | --- |
| **R1** | `majority_based` (`majority`) | Zwykłe głosowanie większościowe. Przy remisie zwraca `EditorialOutcome.NEEDS_ADDITIONAL_REVIEW`. | 0 |
| **R2** | `expertise_weighted` (`expertise_weighted`) | Głosowanie ważone parametrem `expertise` recenzentów. Przy remisie zwraca `EditorialOutcome.NEEDS_ADDITIONAL_REVIEW`. | 0 |
| **R3** | `reviewer_discussion` (`reviewer_discussion`) | 1 runda deliberacji: każdy z 3 recenzentów dostaje swoją recenzję i **zanonimizowane** opinie pozostałej dwójki (`Peer Reviewer 1`, `Peer Reviewer 2` bez ID i nazwisk), może zmienić ocenę przez `revise_review`, po czym następuje agregacja `expertise_weighted`. | 3 wywołania (`revise_review`) |
| **R4** | `adaptive_editorial` (`adaptive_editorial`) | Tryb adaptacyjny: przy pełnej zgodzie `3/3` wydaje szybką decyzję algorytmiczną (`fast_path`), a przy sporze lub remisie przekazuje sprawę do `EditorAgent` (`editor_escalation`). | 0 przy zgodzie `3/3`; 1 przy sporze |

---

## 5. Dane testowe i metodologia eksperymentów

### Zbiór przypadków (`backend/data/cases/`)
Obecnie w repozytorium znajduje się 1 syntetyczny przypadek kontrolowany: **`case_001.json`**:
- **Artykuł (`paper_001`):** *„Wpływ technologii AI na edukację”* — celowo wbudowany poważny błąd metodologiczny (ankieta na zaledwie 15 studentach i nieuprawnione uogólnienie wniosków na wszystkie uczelnie).
- **Profile 3 recenzentów:**
  1. `reviewer_1` (*Ekspert metodologiczny*, `expertise=0.9`, `criticality=0.8`) — `reject`, wskazuje błąd krytyczny `severity=5` (zbyt mała próba i nieuprawnione uogólnianie).
  2. `reviewer_2` (*Recenzent ogólny*, `expertise=0.5`, `criticality=0.4`) — `accept` (*„Temat interesujący i aktualny”*).
  3. `reviewer_3` (*Początkujący recenzent*, `expertise=0.3`, `criticality=0.2`) — `accept` (*„Artykuł dobrze się czyta”*).
- **Decyzja referencyjna (`expected_decision`):** `reject`.

### Mechanizm zamrażania recenzji (`service.py`) i zapis przebiegów (`storage.py`)
Funkcja `run_e2_experiment(case_id, review_source, strategies)` zapewnia rzetelne porównanie strategii dzięki **zamrażaniu recenzji**:
1. W trybie **`fixture`** pobierane są deterministyczne recenzje z pliku przypadku (0 wywołań LLM dla etapu recenzji).
2. W trybie **`llm`** trzej recenzenci generują recenzje na żywo przez Groq API, po czym są one **zamrażane w jednym wspólnym obiekcie `ReviewCase`** (`frozen_case`).
3. Wszystkie wybrane strategie (`R1–R4`) uruchamiane są na tym **identycznym zestawie 3 recenzji** — dzięki temu losowość modelu językowego na etapie pisania recenzji nie zniekształca porównania samych strategii decyzyjnych.
4. Wynik (`ExperimentRun`) zapisywany jest przez `storage.py` do pliku `backend/data/runs/{run_id}.json` (rejestrowane są: decyzje, pole `correct`, `score`, `duration_ms`, `usage`, a w przypadku błędu zapisywany jest przebieg ze statusem `"failed"` oraz treścią w polu `error`).

---

## 6. Dotychczasowe wyniki testów i weryfikacji

### Wyniki deterministyczne (`fixture` na `case_001.json`)
Przypadek `case_001` celowo obrazuje przewagę uwzględniania kompetencji nad zwykłą większością głosów:
- **R1 (`majority`):** wydaje błędną decyzję **`accept`** (`score = 2/3 ≈ 0.67`, `correct = false`), ponieważ dwóch mniej kompetentnych recenzentów (`0.5` i `0.3`) przegłosowuje eksperta (`0.9`).
- **R2 (`expertise_weighted`):** wydaje poprawną decyzję **`reject`** (`score = 0.8 / 1.7 ≈ 0.47`, `correct = true`), ponieważ waga eksperta (`0.9`) przewyższa sumę wag zwolenników akceptacji (`0.5 + 0.3 = 0.8`).
- **R3 (`reviewer_discussion`):** na `case_001` (spór `2:1`) przeprowadza 1 rundę zanonimizowanej wymiany argumentów (3 wywołania LLM) przed agregacją końcową.
- **R4 (`adaptive_editorial`):** na `case_001` (brak jednomyślności `2:1`) eskaluje sprawę do `EditorAgent` (1 wywołanie LLM); w przypadkach jednomyślnych `3/3` zwraca decyzję natychmiast przy 0 tokenach.

### Test integracyjny z żywym modelem LLM (`openai/gpt-oss-20b` na `case_001`)
Zapisany przebieg w `docs/notes/result.txt` potwierdził poprawne działanie agentów na rzeczywistym modelu Groq (`openai/gpt-oss-20b`):
- Wszyscy trzej recenzenci niezależnie wskazali **`reject`**.
- Trafnie zidentyfikowano rzeczywiste braki tekstu: zbyt małą próbę (`15 studentów`), brak strategii doboru próby, brak opisu kwestionariusza, brak analizy statystycznej, nieuprawnioną generalizację na wszystkie uczelnie oraz brak informacji o zgodzie etycznej (`severity` od `3` do `5`).
- Obie uruchomione wówczas strategie (`majority` oraz `expertise_weighted`) wydały spójną decyzję **`reject`** (`score = 0.0`, `correct = true`), zgodną z `expected_decision`.

### Testy jednostkowe i stan katalogu `backend/data/runs/`
- W `backend/tests/test_editorial.py` zaimplementowano 9 testów jednostkowych (`TestEditorialStrategies`) weryfikujących:
  - poprawność decyzji i `score` dla R1 oraz R2 na `case_001`,
  - obsługę remisu w R2 (`EditorialOutcome.NEEDS_ADDITIONAL_REVIEW`, `score = 0.5`),
  - walidatory `ReviewCase` (wymóg dokładnie 3 recenzentów) i `ReviewerProfile` (zakres `expertise`),
  - strategię R3 z użyciem `_StubLLMClient` (3 wywołania, `45` tokenów, zmiana 2 głosów),
  - ścieżkę szybką R4 przy jednomyślności `3/3` (`0` tokenów, `llm_calls = 0`),
  - zapis/odczyt w `storage.py` oraz orkiestrację `run_e2_experiment` w trybie `fixture`.
- Składnia i poprawność AST całego backendu zostały zweryfikowane (`python -m compileall` oraz `ast.parse` bez błędów); pełne uruchomienie `python -m unittest` w docelowym środowisku wymaga zainstalowania paczek z `backend/requirements.txt`.
- Katalog `backend/data/runs/` zawiera obecnie wyłącznie plik `.gitkeep` (brak zapisanych plików `*.json` z uruchomień w repozytorium).

---

## 7. Aktualny stan realizacji i kolejne kroki

| Element projektu | Status | Zakres i dalsze działania |
| --- | --- | --- |
| Architektura, klient Groq (`llm_client.py`), modele (`models.py`), zapis (`storage.py`) | **Zrobione** | Czysty szkielet FastAPI + Pydantic v2, retry JSON, pomiar czasu i tokenów. |
| Strategie redakcyjne E2 (`R1–R4`), `ReviewerAgent`, `EditorAgent`, API i UI (`PeerReview.jsx`) | **Zrobione** | Pełny przepływ E2 (tryby `fixture` i `llm`), porównywarka R1–R4 i wczytywanie po `run_id`. |
| Testy jednostkowe (`test_editorial.py`) | **Zrobione (kodowo)** | 9 testów pokrywających R1–R4, walidację, `storage` i `service`; do odpalenia po instalacji `requirements.txt`. |
| Rozszerzony zbiór przypadków (`backend/data/cases/*.json`) | **W trakcie** | Obecnie 1 przypadek (`case_001.json`); potrzebne kolejne przypadki `accept`, `reject` oraz przypadki sporne/graniczne. |
| Eksperyment **E1** (`AuthorAgent`, rewizje `v1 → v2`, strategie `A1–A4`) | **Do zrobienia** | Dodanie `AuthorAgent`, metody `re_review`, wersjonowania artykułu i widoku diff w UI. |
| Eksperyment **E3** (macierz `A1–A4 × R1–R4`, stabilność, koszty) | **Do zrobienia** | Moduł `evaluation.py`, orkiestrator macierzy 4×4, powtórzenia, benchmarki i wizualizacja wyników. |
