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

## Aktualny status realizacji

- **E2 (zrealizowany):** pełny przepływ eksperymentu E2 z czterema strategiami redakcyjnymi **R1–R4**, obsługą dwóch źródeł recenzji (**`fixture`** oraz **`llm`**), zamrażaniem jednego zestawu 3 recenzji dla sprawiedliwego porównania strategii, zapisem przebiegów (`ExperimentRun`) do JSON oraz interfejsem webowym w Reactcie.
- **E1 i E3 (kolejne etapy):** zaplanowane do implementacji po rozbudowie zbioru przypadków testowych.

## Stos technologiczny

- **Backend:** Python 3.11+, FastAPI, Pydantic v2, Pydantic Settings, Uvicorn, Groq SDK, HTTPX
- **Frontend:** React 18, Vite, Tailwind CSS, React Router

## Struktura katalogów

```text
llm-peer-review/
├── backend/
│   ├── api/                # Aplikacja FastAPI (main.py) i router /api/peer-review (peer_review.py)
│   ├── data/
│   │   ├── cases/          # Przypadki testowe JSON (np. case_001.json)
│   │   └── runs/           # Zapisywane wyniki eksperymentów ({run_id}.json, ignorowane w Git)
│   ├── peer_review/
│   │   ├── agents/         # ReviewerAgent (R3/LLM) oraz EditorAgent (R4)
│   │   ├── strategies/     # Strategie redakcyjne R1–R4 (editorial.py)
│   │   ├── llm_client.py   # Klient Groq z retry i pomiarem czasu/tokenów
│   │   ├── models.py       # Modele Pydantic i enumy
│   │   ├── service.py      # Orkiestracja eksperymentu E2
│   │   └── storage.py      # Odczyt przypadków oraz zapis/odczyt przebiegów
│   ├── tests/              # Testy jednostkowe (unittest)
│   ├── config.py           # Konfiguracja ładowana z backend/.env
│   ├── main.py             # Punkt startowy Uvicorn (port 8000)
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── pages/PeerReview.jsx  # Panel porównania strategii R1–R4 i podgląd recenzji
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

Skopiuj plik przykładowy i uzupełnij klucz API Groq (wymagany w trybie `llm`, w strategii R3 oraz w R4 przy braku pełnej zgodności recenzentów):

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

Aplikacja będzie dostępna pod adresami:
- Frontend: `http://localhost:5173`
- Backend API / Swagger UI: `http://localhost:8000/docs`

### 3. Uruchomienie ręczne

**Backend:**

```bash
cd backend
pip install -r requirements.txt
python main.py
```

**Frontend:**

```bash
cd frontend
npm install
npm run dev
```

Opcjonalnie można wskazać inny adres API przez zmienną środowiskową `VITE_API_URL` (domyślnie `http://localhost:8000`).

### 4. Testy backendu

```bash
cd backend
python -m unittest discover -s tests -v
```
