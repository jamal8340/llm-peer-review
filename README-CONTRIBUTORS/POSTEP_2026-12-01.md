# LLM Peer Review – postęp prac 01.12.2026

## Zrealizowane etapy

### Etap 1 – fundament techniczny
- Obsługa zmiennej liczby recenzentów (domyślnie 3).
- Poprawione metryki false accept / false reject, osobne koszty strategii i generowania recenzji.
- Zapis konfiguracji, parametrów LLM, migawki artykułu i skrótów kodu źródłowego.
- Izolacja błędów strategii; status `partial` zachowuje poprawnie wykonane wyniki.

### Etap 1.5 – Review Inspector
- Podgląd artykułu, profili agentów, recenzji, zarzutów, ich wagi i uzasadnień.
- Porównanie opinii przed dyskusją i po niej, wyjaśnienie decyzji R1–R4, walidacja względem wzorca.
- Historia eksperymentów i odczyt zapisanych wyników bez ponownego wywoływania LLM.

### Etap 2 – agenci redakcyjni i dobór recenzentów (E2.1)
- Rozdzielenie Associate Editor (AE) i Editor-in-Chief (EiC) w opcjonalnym wariancie R4.
- Pula 8 syntetycznych ekspertów, kompetencje tematyczne, cele i podatność na argumenty.
- Dobór losowy (seed), kompetencyjny (dopasowanie do tematów) i komplementarny (pokrycie kompetencji zespołu).
- AE rekomenduje decyzję i może zlecić dodatkowe recenzje; EiC wydaje decyzję końcową. Limit dodatkowych recenzji: 0–2.
- Przy jednomyślności R4 nadal stosuje szybką ścieżkę bez wywołania redaktorów.

### Etap 3 – dyskusja recenzentów (E2.2)
- R3: 1–5 rund, wspólna migawka opinii z poprzedniej rundy, opcjonalne zakończenie po braku zmian głosów.
- Regułowa moderacja AE zachęcająca do oceny dowodów zamiast podążania za większością.
- Scenariusze: naturalny, neutralna mniejszość, dominująca mniejszość.
- Zapis historii rund, zmian głosów, argumentów, stabilności, zgodności z większością/dominującym agentem, trafności i kosztów.
- Podgląd przebiegu dyskusji w interfejsie.

## Jak działa system

Agent = profil + prompt + kontekst + wspólny model LLM + walidowana odpowiedź JSON. Profile są założeniami eksperymentalnymi, nie potwierdzonymi kompetencjami modelu.

- Fixture: początkowe recenzje i profile są odczytywane z przypadku. R3 i eskalacja R4 nadal mogą wywoływać LLM.
- LLM: model generuje początkowe recenzje; można wybrać metodę doboru recenzentów.
- R1: większość głosów; R2: głosy ważone ogólną kompetencją; R3: dyskusja i agregacja R2; R4: jednomyślność lub eskalacja do redakcji.
- Wyniki JSON: `backend/data/runs/`. Uruchomienie aplikacji: `start.bat`.

## Wyniki po etapie 3

Źródło: `peer_review_case_001_20261201T230621Z_5b15094a.json` (01.12.2026 23:06 UTC, czyli 02.12.2026 00:06 czasu polskiego).

Model: `openai/gpt-oss-20b`; tryb LLM; status `finished`; brak błędów. Case 001 dotyczy ankiety na 15 studentach i uogólniania wyników na wszystkie uczelnie. Wszyscy trzej recenzenci wykryli oba błędy referencyjne. R1–R4 zwróciły REJECT (4/4 zgodne ze wzorcem).

| Recenzent | Zarzuty przed R3 | Po R3 | Głos |
|---|---:|---:|---|
| Ekspert | 6 | 6 | REJECT |
| Ogólny | 6 | 8 | REJECT |
| Początkujący | 5 | 5 | REJECT |
| Razem | 17 | 19 | 0 zmian |

Recenzent ogólny dodał uwagi o etyce i logicznym powiązaniu danych z wnioskami. Stabilność głosów wyniosła 1,0; poprawność decyzji nie zmieniła się. Wskaźnik przechodzenia do większości jest `null` (brak recenzentów poza większością), a nie 0% konformizmu.

| Metryka | Wcześniejszy run | Aktualny run |
|---|---:|---:|
| Wywołania LLM | 7 | 6 |
| Tokeny | 14 239 | 11 841 |
| Czas całkowity | 51,67 s | 34,42 s |
| Poprawne decyzje | 4/4 | 4/4 |

Aktualnie początkowe recenzje: 3 wywołania, 3 997 tokenów; R3: 3 wywołania, 7 844 tokeny, 30,31 s. R1/R2/R4: 0 dodatkowych wywołań. R3 odpowiada za ok. 66% tokenów. Łączne zużycie spadło o 16,8%, czas o 33,4%; pojedyncze przebiegi nie dowodzą optymalizacji wydajności.

## Stan i ograniczenia

- Etapy 1–3 wraz z 1.5 dostarczone; ostatni JSON potwierdza działanie trybu LLM i zapisu metryk R3.
- W przygotowaniu patcha etapu 3 raportowano 61 zaliczonych testów Python i 3 JS; nie powtarzano ich w tej analizie.
- Ostatni run: stały dobór, 1 runda, brak moderacji i wskazówek dominacji; AE/EiC pominięci przez fast_path. Nie potwierdza działania tych ścieżek na rzeczywistym LLM.
- Liczba zarzutów nie jest miarą ich trafności; artykuły są krótkie, syntetyczne. Brak podstaw do wniosków statystycznych z jednego przypadku.
- Orientacyjny postęp funkcjonalny: 45–50% (subiektywny szacunek, nie stopień ukończenia badań).

## Następny etap 4 – dane i eksperymenty masowe

1. Rozbudować artykuły i zbiór przypadków, niezależnie zweryfikować etykiety oraz zarzuty.
2. Dodać batch runner, powtórzenia, eksport wyników i kontrolę budżetu Groq.
3. Porównać metody doboru i scenariusze dyskusji na identycznych recenzjach wejściowych; zweryfikować AE/EiC na rozbieżnych opiniach.
4. Następnie E1 (autor, rewizja, A1–A4), Shapley, docelowe R4, E3 i walidacja statystyczna.
