# LLM Peer Review POC

Proof of Concept systemu symulującego proces recenzowania artykułów naukowych z wykorzystaniem agentów LLM.

## Cel projektu

Celem projektu jest badanie i optymalizacja strategii autorów i redakcji czasopism naukowych w środowisku wieloagentowym.

Projekt obejmuje trzy główne eksperymenty:

- **E1 – Author Strategy Optimization:** optymalizacja strategii odpowiadania na recenzje i poprawiania artykułów.
- **E2 – Editorial Strategy Optimization:** optymalizacja strategii podejmowania decyzji redakcyjnych.
- **E3 – Joint Strategy Optimization:** wspólna optymalizacja strategii autora i redakcji.

## Aktualny zakres POC

Obecny POC koncentruje się na E2. Dostępne są cztery strategie:

- R1 – Majority-Based;
- R2 – Expertise-Weighted;
- R3 – Reviewer Discussion (jedna runda dyskusji);
- R4 – Adaptive Editorial (decyzja automatyczna przy jednomyślności, redaktor LLM przy rozbieżności).

Repozytorium zawiera osiem syntetycznych przypadków z domyślnie trzema recenzentami. Model `ReviewCase` obsługuje dowolną dodatnią liczbę recenzentów, pod warunkiem jednej recenzji na uczestnika. Dostępne są tryby `fixture` (gotowe recenzje) i `llm` (generowanie recenzji). R3 i eskalacja R4 nadal potrzebują LLM również w trybie `fixture`.

## Technologie

- Python 3.11+
- FastAPI
- Groq API / LLM
- React
- Vite
- Zustand

## Status

Działa podstawowy POC E2. Trwa rozbudowa infrastruktury eksperymentalnej. Pełne E1, docelowe R4, osobne role AE/EiC, dobór recenzentów, Shapley i E3 pozostają do wykonania. Szczegóły: [STATUS_PROJEKTU.md](README-CONTRIBUTORS/STATUS_PROJEKTU.md).

## Baza projektu

Projekt rozwijany na podstawie wcześniejszego symulatora społeczności agentów LLM (`studioProjektowe2`). Wybrane mechanizmy backendu i frontendu będą adaptowane do symulacji recenzowania naukowego.

## Plan rozwoju

1. Przygotowanie repozytorium i środowiska.
2. Implementacja modeli artykułów, recenzji i decyzji.
3. Implementacja strategii redakcyjnych R1 i R2.
4. Integracja agentów LLM.
5. Opracowanie metryk i porównywanie wyników.
6. Rozszerzenie o eksperymenty E1, E2 i E3.

## Uruchamianie

Zalecane Python 3.11 lub 3.12 (ze względu na przypięte zależności) i Node.js.
W katalogu `backend` utwórz i aktywuj środowisko wirtualne, a następnie:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python main.py
```

W drugim terminalu, w katalogu `frontend`:

```bash
npm ci
npm run dev
```

Ekran Peer Review: `http://localhost:5173/peer-review`. API: `http://localhost:8000/docs`.
Do testu bez klucza wybierz `fixture` i R1/R2. Aby korzystać z trybu `llm` lub strategii wymagających LLM, utwórz `backend/.env` na podstawie `.env.example` i ustaw własny `GROQ_API_KEY` oraz dostępny `GROQ_MODEL`. Nie commituj `.env`.

## Wyniki i metryki

- Każdy przebieg jest zapisywany w `backend/data/runs/`. Nowe zapisy zawierają migawkę artykułu, konfigurację, skróty SHA-256 źródeł i `review_usage` (wspólne generowanie początkowych recenzji). `usage` w decyzji/wyniku jest kosztem konkretnej strategii, a `usage` na poziomie przebiegu jest sumą zarejestrowanych kosztów.
- `finished` oznacza powodzenie wszystkich wybranych strategii, `partial` – części, `failed` – brak ukończonej strategii lub błąd przygotowania przebiegu. W `strategy_errors` zapisane są błędy poszczególnych strategii. API zwraca zapisany wynik także wtedy, gdy wszystkie strategie zawiodą; należy sprawdzić pole `status`.
- Podsumowanie uwzględnia poprawnie ukończone strategie z przebiegów `partial` i `finished`, pokazuje liczbę błędów strategii. Nieudana strategia nie jest automatycznie liczona jako błędna decyzja.
- `false_accept_rate` = błędne akceptacje / przypadki referencyjnie odrzucone; `false_reject_rate` = błędne odrzucenia / przypadki referencyjnie zaakceptowane. Jeśli brak danej klasy, wartość wynosi `null`. Nierozstrzygnięte decyzje liczone są osobno, ale pozostają w mianownikach odpowiednich klas.
- W CSV pola `calls`, `prompt_tokens`, `completion_tokens`, `duration_ms` dotyczą danej strategii; `llm_duration_ms` to czas raportowany przez klienta LLM, a `shared_review_*` to koszt wspólnych recenzji, powtarzany dla każdej strategii w przebiegu. Nie należy sumować powtarzanych kosztów wspólnych. Starsze zapisy bez `review_usage` mają puste pola wspólnego kosztu.
- Koszty wywołań zakończonych wyjątkiem mogą być niepełne. Parametry i skróty źródeł wspierają odtwarzalność konfiguracji, ale nie gwarantują identycznych odpowiedzi stochastycznego LLM. Na razie nie ma niezależnej walidacji naukowej wszystkich przypadków.

## Licencja

Zgodnie z plikiem LICENSE w repozytorium.
