# Kontekst projektu: LLM Peer Review

## 1. Co to za projekt i skąd wziął się obecny układ plików

Repozytorium to prototyp wieloagentowego systemu symulującego recenzowanie artykułów naukowych przez modele LLM (Groq API). Docelowo bada trzy eksperymenty:

- **E1 (Author Strategy Optimization):** strategie odpowiadania autora na recenzje i poprawiania artykułu (A1–A4) — *jeszcze niezaimplementowane*.
- **E2 (Editorial Strategy Optimization):** strategie podejmowania decyzji redakcyjnych na podstawie 3 recenzji (R1–R4) — *główna część obecnie zaimplementowana*.
- **E3 (Joint Strategy Optimization):** wspólna optymalizacja strategii autora i redakcji — *jeszcze niezaimplementowane*.

### Dlaczego w repozytorium jest bałagan

Projekt powstał na bazie wcześniejszego projektu **LLM Society Simulator** (symulatora społeczności agentów z grafem, feedem i WebSocketem). Zamiast usuwać stary kod, nowy system recenzowania został dobudowany obok w `backend/peer_review/` oraz podpięty jako jedna z zakładek w istniejącym frontendzie (`PeerReview.jsx` pod `/peer-review`). Przez to w repozytorium współistnieją:

1. **Nowy moduł Peer Review** (właściwy projekt),
2. **Legacy kod LLM Society Simulator** (stare strony, komponenty, WebSocket, silnik społeczności),
3. **Warstwa przejściowa / adaptery w `peer_review`** (część POC + nowsze E2 z lokalnymi klasami zastępczymi, bo nie wszystkie modele zostały jeszcze przeniesione do `models.py` i `storage.py`).

---

## 2. Pełny rozkład plików w repozytorium

### Katalog główny
- `.gitignore`
- `LICENSE`
- `README.md` — opis założeń projektu (E1–E3, R1–R2, stos technologiczny)
- `start.bat`, `start.sh` — skrypty startowe (instalacja zależności, uruchomienie `uvicorn api.main:app --port 8000` oraz `npm run dev` na porcie `5173`)

### Backend (`backend/`)

**Konfiguracja i punkt wejścia:**
- `backend/main.py` — uruchamia `uvicorn` na `api.main:app` (host `0.0.0.0`, port `8000`)
- `backend/config.py` — `Settings(BaseSettings)` (Pydantic Settings, czyta `.env`: `groq_api_key`, `groq_model="llama-3.1-8b-instant"` + stare parametry symulatora społeczności)
- `backend/.env.example`
- `backend/requirements.txt` (`fastapi==0.115.0`, `uvicorn[standard]==0.30.6`, `groq==0.11.0`, `pydantic==2.9.2`, `pydantic-settings==2.5.2`, `httpx`, `networkx`, `numpy`, `scipy`, `websockets` itd.)

**API (`backend/api/`):**
- `backend/api/__init__.py`
- `backend/api/main.py` — główna aplikacja FastAPI: podpina `peer_review_router`, konfiguruje CORS (`localhost:5173`, `3000`, `*`), a poniżej zawiera wszystkie **legacy** endpointy symulatora społeczności (`/experiments`, `/simulation/*`, `/agents`, `/feed`, `/ws`)
- `backend/api/peer_review.py` — router `/api/peer-review`:
  - `GET /api/peer-review/cases`
  - `POST /api/peer-review/runs` (`case_id`, `review_source`, `strategies`)
  - `GET /api/peer-review/runs/{run_id}`
  - `POST /api/peer-review/experiments/run` (stary endpoint POC tylko dla `case_001`)

**Nowy moduł Peer Review (`backend/peer_review/`):**
- `backend/peer_review/__init__.py`
- `backend/peer_review/models.py` — bazowe modele POC: `Recommendation` (`accept`, `reject`), `DecisionStrategy` (`majority`, `expertise_weighted`), `Paper`, `ReviewerProfile`, `ReviewIssue`, `Review`, `EditorialDecision`, `ReviewCase` (walidator wymuszający dokładnie 3 różnych recenzentów i 3 recenzje dla tego samego artykułu)
- `backend/peer_review/llm_client.py` — wydzielony klient Groq (`LLMClient`, `generate_structured`, `LLMUsage`, `LLMClientError`, `sum_llm_usage`): retry przy pustej odpowiedzi/błędnym JSON/walidacji Pydantic, zdejmowanie fence'ów markdown, pomiar `duration_ms` i tokenów z `response.usage`
- `backend/peer_review/agents/__init__.py`
- `backend/peer_review/agents/reviewer.py` — `ReviewerAgent`: `review_with_usage(paper)`, `review(paper)` (kompatybilność wsteczna) oraz `revise_review(paper, own_review, peer_reviews)` (1 runda z zanonimizowanymi recenzjami 2 pozostałych recenzentów dla R3)
- `backend/peer_review/agents/editor.py` — `EditorAgent`: `decide(case)` (agent AE/EiC dla R4 przy sporze lub remisie; dostaje artykuł, 3 recenzje i pełne profile recenzentów; zwraca `accept` / `reject` / `needs_additional_review`)
- `backend/peer_review/strategies/__init__.py`
- `backend/peer_review/strategies/editorial.py` — strategie R1–R4:
  - `majority_based` (R1) i `expertise_weighted` (R2) — przy remisie zwracają `EditorialOutcome.NEEDS_ADDITIONAL_REVIEW`
  - `reviewer_discussion` (R3) — 1 runda dyskusji z zanonimizowanymi recenzjami, potem agregacja
  - `adaptive_editorial` (R4) — przy zgodzie 3/3 szybka decyzja bez LLM (0 tokenów), przy sporze/remisie wywołuje `EditorAgent`
- `backend/peer_review/service.py` — orkiestracja E2 (`run_e2_experiment`, `list_cases`, `load_case`, `save_run`, `load_run`, `ExperimentRun`, `StrategyResult`): ładuje przypadek, pobiera recenzje z pliku (`fixture`) lub generuje przez LLM (`llm`), zamraża je w jednym `ReviewCase`, odpala wybrane strategie, ewaluuje poprawność i zapisuje wynik (w tym status `failed` przy błędzie) do `backend/data/runs/{run_id}.json`
- `backend/peer_review/engine.py` — **stary** prosty runner POC (R1+R2 na `case_001.json`, używany przez `test_editorial.py` i stary endpoint `/experiments/run`)
- `backend/peer_review/llm_experiment.py` — **stary** skrypt CLI do ręcznego odpalenia recenzentów LLM + R1/R2 z terminala

**Dane i testy (`backend/data/`, `backend/tests/`):**
- `backend/data/cases/case_001.json` — jedyny przypadek testowy w repo (artykuł `paper_001`, 3 recenzentów o ekspertyzach `0.9`, `0.5`, `0.3`, 3 zamrożone recenzje, `expected_decision: "reject"`)
- `backend/tests/__init__.py`
- `backend/tests/test_editorial.py` — 6 testów jednostkowych (`unittest`) sprawdzających R1 (`majority`), R2 (`expertise_weighted`), walidację `ReviewCase` / `ReviewerProfile` oraz `engine.run_experiment`

**Legacy kod LLM Society Simulator (`backend/`):**
- `backend/agents/__init__.py`, `agent.py`, `factory.py`, `models.py`
- `backend/analysis/__init__.py`, `graph.py`, `opinions.py`
- `backend/simulation/__init__.py`, `engine.py`, `experiments.py`

### Frontend (`frontend/`)
- `frontend/index.html`, `package.json` (React 18, Vite 5, Tailwind 3, Zustand, Recharts, D3, React Router 6), `package-lock.json`, `postcss.config.js`, `tailwind.config.js`, `vite.config.js`
- `frontend/src/main.jsx`, `frontend/src/index.css`
- `frontend/src/App.jsx` — główny layout z bocznym menu i routingiem; łączy się na starcie przez WebSocket (`connectWS()` z `simStore.js`) do legacy symulatora i wystawia trasy: `/`, `/experiments`, `/peer-review`, `/graph`, `/feed`, `/report`
- **Nowy ekran Peer Review:**
  - `frontend/src/pages/PeerReview.jsx` — łączy się z `import.meta.env.VITE_API_URL || 'http://localhost:8000'`, pobiera listę przypadków (`GET /api/peer-review/cases`), pozwala wybrać `case_id`, tryb `fixture`/`llm`, strategie R1–R4, uruchomić eksperyment (`POST /api/peer-review/runs`), wczytać zapisany run po `run_id` (`GET /api/peer-review/runs/{run_id}`), wyświetla tabelę 3 zamrożonych recenzji, karty porównania R1–R4 (decyzja, trafność, score, czas, tokeny, uzasadnienie) oraz eksport JSON
- **Legacy ekrany i komponenty LLM Society Simulator:**
  - `frontend/src/stores/simStore.js`
  - `frontend/src/pages/Dashboard.jsx`, `Experiments.jsx`, `ExperimentModal.jsx`, `FeedPage.jsx`, `GraphPage.jsx`, `ReportPage.jsx`
  - `frontend/src/components/agents/AgentList.jsx`, `feed/FeedStream.jsx`, `graph/ForceGraph.jsx`, `metrics/Charts.jsx`, `ui/index.jsx`, `ui/SimControls.jsx`

### Dokumentacja (`docs/`, `README-CONTRIBUTORS/`)
- `docs/opis_projektu_llm_peer_review.pdf` — wygenerowany raport PDF o projekcie
- `docs/legacy/DOCUMENTATION.md`, `TODO.docx` — dokumentacja starego symulatora
- `README-CONTRIBUTORS/Plan_POC_LLM_instrukcja_implementacji.docx`, `STATUS_PROJEKTU.md`, `result.txt` — notatki kontrybutorów i zapis testu LLM z terminala

---

## 3. Co trzeba wiedzieć przy sprzątaniu, żeby nic nie zepsuć

1. **Lokalne adaptery w `peer_review/` (duplikacja tymczasowa):**
   - `models.py` nadal ma tylko `Recommendation` (`accept`/`reject`) i `DecisionStrategy` (`majority`/`expertise_weighted`), a `EditorialDecision.recommendation` jest typowane jako `Recommendation`.
   - Dlatego `llm_client.py` definiuje lokalnie `LLMUsage` (w bloku `try/except ImportError` z `models.py`), `strategies/editorial.py` definiuje `EditorialOutcome` (`NEEDS_ADDITIONAL_REVIEW`), `ExtendedDecisionStrategy` i `StrategyDecision`, a `service.py` definiuje lokalnie `ExperimentRun`, `StrategyResult` oraz plikowe `save_run`/`load_run` (w `backend/data/runs/`).
   - **Jak to ładnie posprzątać:** przenieść `EditorialOutcome`, rozszerzony `DecisionStrategy` (R1–R4), `LLMUsage`, `StrategyResult` i `ExperimentRun` docelowo do `backend/peer_review/models.py`, wydzielić `save_run`/`load_run`/`list_cases`/`load_case` do `backend/peer_review/storage.py`, a ewaluację do `evaluation.py`.

2. **Zachowanie wstecznej kompatybilności testów (`backend/tests/test_editorial.py`):**
   - `test_editorial.py` importuje `run_experiment` z `peer_review.engine` oraz `majority_based`, `expertise_weighted` z `peer_review.strategies.editorial`.
   - Sprawdza m.in. `result.recommendation == Recommendation.ACCEPT` (działa również dla `EditorialOutcome.ACCEPT`, bo oba to `str, Enum` o wartości `"accept"`), `majority.score == 2/3`, `weighted.score == 0.8/1.7` oraz `output["results"]`.
   - Jeśli `engine.py` lub `llm_experiment.py` mają zostać usunięte jako przestarzałe, trzeba najpierw zaktualizować `test_editorial.py` i usunąć legacy endpoint `POST /api/peer-review/experiments/run` z `api/peer_review.py` (oraz dopisać testy dla R3, R4, `llm_client`, `service` i API).

3. **Oddzielenie kodu legacy (`LLM Society Simulator`):**
   - Obecnie `backend/api/main.py` miesza `peer_review_router` ze starymi endpointami `/simulation/*` i `/ws`.
   - `frontend/src/App.jsx` wywołuje `connectWS()` przy montowaniu aplikacji nawet wtedy, gdy użytkownik korzysta tylko z `/peer-review`, a boczne menu pokazuje głównie zakładki starego symulatora.
   - Przy sprzątaniu trzeba zdecydować: albo wydzielić `peer_review` jako czysty app bez legacy (`agents/`, `analysis/`, `simulation/`, stare strony Reacta i `docs/legacy/`), albo jawnie odseparować je w nawigacji/routerze, uważając na `backend/config.py` (tam też są nieużywane przez `peer_review` pola starego symulatora) i `requirements.txt` (`networkx`, `numpy`, `scipy`, `websockets`).

4. **Środowisko uruchomieniowe:**
   - W lokalnym Pythonie na maszynie mogą nie być zainstalowane paczki z `backend/requirements.txt`, a frontend wymaga `npm install`. Do trybu `llm` oraz R3/R4 (przy sporze) potrzebny jest `GROQ_API_KEY` w `backend/.env`.
   - Wszystkie dotychczasowe zmiany są na lokalnym branchu `main` (po fast-forward merge z `feature/e2-strategies-api`).
