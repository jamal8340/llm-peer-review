# LLM Peer Review

Wieloagentowy system symulujący proces recenzowania artykułów naukowych z wykorzystaniem modeli LLM (Groq API). Projekt bada wpływ strategii autorów oraz redakcji czasopism naukowych na trafność i koszt podejmowanych decyzji redakcyjnych.

## Dokumentacja projektu

Obowiązujące dokumenty projektu:
- [TODO.md](TODO.md) — aktualny 4-tygodniowy plan prac zespołu (Checkpointy 0–4)
- [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md) — pełna dokumentacja techniczna (architektura, modele, agenci, R1–R4, API)
- [docs/RAPORT_DLA_PROWADZACEGO.md](docs/RAPORT_DLA_PROWADZACEGO.md) — raport statusowy z dotychczasowych wyników i testów

## Cel projektu i eksperymenty badawcze

Projekt podzielony jest na trzy etapy badawcze:

- **E1 – Author Strategy Optimization:** badanie strategii odpowiadania na recenzje i poprawiania artykułów przez agenta autora (warianty A1–A4).
- **E2 – Editorial Strategy Optimization:** porównanie strategii podejmowania decyzji redakcyjnych na tym samym zestawie recenzji (warianty R1–R4).
- **E3 – Joint Strategy Optimization:** wspólna optymalizacja strategii autora i redakcji (kombinacje A×R) oraz analiza stabilności i kosztów.

## Aktualny zakres (E2)

Obecna wersja koncentruje się na eksperymencie **E2**. Dostępne są cztery strategie redakcyjne:

- **R1 – Majority-Based:** głosowanie większościowe (przy remisie `needs_additional_review`);
- **R2 – Expertise-Weighted:** głosowanie ważone ekspertyzą recenzentów;
- **R3 – Reviewer Discussion:** wielorundowa dyskusja z zanonimizowanymi recenzjami i opcjonalną moderacją;
- **R4 – Adaptive Editorial:** szybka ścieżka przy jednomyślności, eskalacja do `EditorAgent` (lub duetu `AssociateEditorAgent` + `EditorInChiefAgent`) przy rozbieżności.

Repozytorium zawiera osiem syntetycznych przypadków (`case_001.json` – `case_008.json`), obsługuje tryby `fixture` (gotowe recenzje) oraz `llm` (generowanie recenzji przez Groq), a także panel inspekcji przypadków (`ReviewInspector.jsx`) i podsumowania przebiegów.

## Stos technologiczny

- **Backend:** Python 3.11 / 3.12, FastAPI, Pydantic v2, Pydantic Settings, Uvicorn, Groq SDK, HTTPX
- **Frontend:** React 18, Vite, Tailwind CSS, React Router

## Struktura katalogów

```text
llm-peer-review/
├── backend/
│   ├── api/                # Aplikacja FastAPI (main.py) i router /api/peer-review (peer_review.py)
│   ├── data/
│   │   ├── cases/          # Przypadki testowe JSON (case_001.json – case_008.json)
│   │   └── runs/           # Zapisywane wyniki eksperymentów ({run_id}.json, ignorowane w Git)
│   ├── peer_review/
│   │   ├── agents/         # ReviewerAgent, EditorAgent, AssociateEditorAgent, EditorInChiefAgent
│   │   ├── strategies/     # Strategie redakcyjne R1–R4 (editorial.py) i dobór recenzentów
│   │   ├── discussion.py   # Metryki i scenariusze dyskusji R3
│   │   ├── evaluation.py   # Ewaluacja decyzji i podsumowania przebiegów
│   │   ├── fixtures.py     # Ładowanie przypadków testowych
│   │   ├── llm_client.py   # Klient Groq z retry i pomiarem czasu/tokenów
│   │   ├── models.py       # Modele Pydantic i enumy
│   │   ├── service.py      # Orkiestracja eksperymentu E2
│   │   └── storage.py      # Zapis/odczyt przebiegów
│   ├── tests/              # Testy jednostkowe i integracyjne
│   ├── config.py           # Konfiguracja ładowana z backend/.env
│   ├── main.py             # Punkt startowy Uvicorn (port 8000)
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── src/
│   │   ├── pages/PeerReview.jsx       # Panel porównania strategii R1–R4 i podsumowań
│   │   ├── pages/ReviewInspector.jsx  # Podgląd przypadków testowych
│   │   ├── App.jsx
│   │   ├── main.jsx
│   │   └── index.css
│   └── package.json
├── docs/
│   ├── DOCUMENTATION.md            # Pełna dokumentacja techniczna
│   ├── RAPORT_DLA_PROWADZACEGO.md  # Raport statusowy projektu
│   └── archive/                    # Archiwum starych materiałów (nieaktualne)
├── start.bat               # Uruchomienie backendu + frontendu na Windows
└── start.sh                # Uruchomienie backendu + frontendu na Linux/macOS
```

## Konfiguracja i uruchamianie

### 1. Zmienne środowiskowe (`backend/.env`)

Skopiuj plik przykładowy i uzupełnij klucz API Groq (wymagany w trybie `llm`, w R3 oraz przy eskalacji R4):

```bash
cp backend/.env.example backend/.env
```

Zawartość `backend/.env`:

```env
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=llama-3.1-8b-instant
```

### 2. Szybkie uruchomienie

- **Windows:** uruchom `start.bat`
- **Linux / macOS:** uruchom `./start.sh`

### 3. Uruchomienie ręczne i testy

**Backend:**

```bash
cd backend
python -m pip install -r requirements-dev.txt
python -m pytest -q
python main.py
```

**Frontend:**

```bash
cd frontend
npm ci
node --test tests/reviewInspector.test.js
npm run dev
```

Ekran Peer Review: `http://localhost:5173/peer-review`. API docs: `http://localhost:8000/docs`.
Do szybkiego testu bez klucza API Groq wybierz tryb `fixture` oraz strategie `R1` i `R2` (R3 oraz eskalacja R4 wymagają klucza `GROQ_API_KEY` także w trybie `fixture`).
Opcjonalnie można wskazać inny adres API przez `VITE_API_URL` (domyślnie `http://localhost:8000`).
