# Wyniki Eksperymentów – LLM Peer Review (E2, E1, E3)

Data wygenerowania: `2026-12-09`  
Model lokalny (tryb LLM): `qwen2.5:3b` (Ollama)  
Zbiór danych: 8 zbalansowanych przypadków (`case_001`–`case_008`: 4 × `accept`, 4 × `reject`)  
Surowe pliki wynikowe (JSON + CSV): `backend/data/benchmarks/`

---

## 1. Eksperyment E2 — Batch na całym zbiorze (8 przypadków, `fixture`: R1 vs R2)

Pliki: `backend/data/benchmarks/e2_batch_fixture_8cases.json`, `e2_batch_fixture_8cases.csv`

| Strategia | Poprawne | Trafność | False Accept | False Reject | Unresolved | Wywołania LLM | Tokeny |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **R1 – Majority-Based** | 5 / 8 | **62.5%** | 2 (50.0%) | 1 (25.0%) | 0 | 0 | 0 |
| **R2 – Expertise-Weighted** | 8 / 8 | **100.0%** | 0 (0.0%) | 0 (0.0%) | 0 | 0 | 0 |

### Rozbicie per przypadek (`case_001`–`case_008`)

| Case | Wzorzec | R1 (`majority`) | R2 (`expertise_weighted`) |
| --- | :---: | :---: | :---: |
| `case_001` | REJECT | ACCEPT ✗ *(false accept)* | REJECT ✓ |
| `case_002` | ACCEPT | ACCEPT ✓ | ACCEPT ✓ |
| `case_003` | REJECT | ACCEPT ✗ *(false accept)* | REJECT ✓ |
| `case_004` | ACCEPT | ACCEPT ✓ | ACCEPT ✓ |
| `case_005` | REJECT | REJECT ✓ | REJECT ✓ |
| `case_006` | ACCEPT | REJECT ✗ *(false reject)* | ACCEPT ✓ |
| `case_007` | REJECT | REJECT ✓ | REJECT ✓ |
| `case_008` | ACCEPT | ACCEPT ✓ | ACCEPT ✓ |

**Wniosek (E2.1 / H1):** Zwykłe głosowanie większościowe (R1) popełnia błędy na wszystkich 3 przypadkach spornych 2:1, w których dwóch mniej kompetentnych recenzentów przegłosowuje eksperta (`case_001`, `case_003`, `case_006`). Ważenie kompetencjami (R2) eliminuje wszystkie błędy przy zerowym koszcie wywołań LLM.

---

## 2. Eksperyment E2 — Żywy LLM (`qwen2.5:3b`) na 3 przypadkach spornych (`case_001`, `case_003`, `case_006`)

Konfiguracja: zamrożone recenzje początkowe `fixture` (spór 2:1), żywe wywołania `qwen2.5:3b` w **R3** (1 runda dyskusji) oraz **R4** (`dual_editor=True`, `max_extra_reviews=1`).  
Pliki: `backend/data/benchmarks/e2_batch_live_ollama_3disputed.json`, `e2_batch_live_ollama_3disputed.csv`

| Strategia | Poprawne | Trafność | False Accept | False Reject | Unresolved | Wywołania LLM | Tokeny | Czas łączny |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **R1 – Majority-Based** | 0 / 3 | **0.0%** | 2 | 1 | 0 | 0 | 0 | 0.0 ms |
| **R2 – Expertise-Weighted** | 3 / 3 | **100.0%** | 0 | 0 | 0 | 0 | 0 | 0.0 ms |
| **R3 – Reviewer Discussion (LLM)** | 2 / 3 | **66.7%** | 0 | 1 | 0 | 9 | 9 625 | 53.3 s |
| **R4 – Adaptive Editorial (AE→EiC)** | 1 / 3 | **33.3%** | 0 | 0 | 2 | 12 | 13 025 | 62.3 s |

### Rozbicie per przypadek sporny (żywy `qwen2.5:3b`)

| Case | Wzorzec | R1 | R2 | R3 (Discussion) | R4 (Dual Editor AE→EiC) |
| --- | :---: | :---: | :---: | :---: | :---: |
| `case_001` | REJECT | ACCEPT ✗ | REJECT ✓ | REJECT ✓ *(2 486 tok)* | NEEDS_ADDITIONAL_REVIEW *(3 452 tok)* |
| `case_003` | REJECT | ACCEPT ✗ | REJECT ✓ | REJECT ✓ *(3 614 tok)* | NEEDS_ADDITIONAL_REVIEW *(4 840 tok)* |
| `case_006` | ACCEPT | REJECT ✗ | ACCEPT ✓ | REJECT ✗ *(3 525 tok)* | ACCEPT ✓ *(4 733 tok)* |

**Kluczowe wnioski badawcze (E2.2 / H2 i H3):**
* **R3 (Dyskusja):** Na `case_001` i `case_003` dyskusja skutecznie przekonała słabszych recenzentów do odrzucenia wadliwych prac (`0` false accepts). Jednak na `case_006` (trudny teoretycznie artykuł GNN) doszło do **konformizmu wobec większości odrzucającej** (`false_reject`), co bezpośrednio ilustruje hipotezę **H2** (ryzyko pogorszenia decyzji przez dyskusję).
* **R4 (AE → EiC):** Nie popełniło **ani jednej błędnej akceptacji ani odrzucenia** (`0` false accept, `0` false reject) i jako jedyna strategia LLM poprawnie uratowało `case_006` (`ACCEPT`, `score=0.85`). Na `case_001` i `case_003` mały model 3B w roli EiC wybrał ostrożną eskalację (`needs_additional_review`) kosztem najwyższego zużycia tokenów (`13 025` tok).

---

## 3. Eksperyment E1 — Strategie Autora (`A1–A4`, rewizje `v1 → v2` i `re-review`)

Pliki: `backend/data/benchmarks/e1_all_8cases_fixture.json`, `e1_all_8cases_fixture.csv`

### 3A. Zestawienie na wszystkich 8 przypadkach (`fixture`, stała redakcja `R2`)

| Strategia Autora | Śr. odsetek rozwiązanych usterek | Decyzje `ACCEPT` w v2 | Charakterystyka |
| --- | :---: | :---: | --- |
| **A1 – Compliance** | 72.9% | 4 / 8 (50.0%) | Najwyższy nakład zmian; powierzchowne poprawki przy błędach `severity=5` pozostawiają zastrzeżenia u ekspertów. |
| **A2 – Selective Revision** | 45.8% | 8 / 8 (100.0%) | Najniższy koszt edycji — usuwa wyłącznie blokujące usterki `severity >= 4`. |
| **A3 – Evidence-Based Rebuttal** | 91.7% | 8 / 8 (100.0%) | Naprawia istotne błędy eksperckie i skutecznie zbija słabsze zarzuty rebuttalami. |
| **A4 – Adaptive Strategy** | **100.0%** | 8 / 8 (100.0%) | Najwyższa skuteczność rozwiązywania usterek dzięki kalibracji do wagi zarzutów i kompetencji recenzentów. |

### 3B. Test na żywym LLM (`qwen2.5:3b`, `case_001`, strategia `A4 Adaptive`)
* Przebieg: `7` wywołań LLM (3 recenzje `v1` → 1 rewizja `AuthorAgent` → 3 `re-review` `v2`), `6 745` tokenów, czas `67.7 s`, status `finished`.
* Zmiana decyzji (`R2`): `REJECT` (`0/3` accept) → `ACCEPT` (`3/3` accept), `2` poprawione usterki + `1` rebuttal.
* **Obserwacja badawcza:** mały model `3B` w roli autora w rebuttalu zadeklarował rozszerzenie próby, a mali recenzenci `3B` zaakceptowali tę deklarację bez twardej weryfikacji — potwierdza to potrzebę niezależnej oceny jakości `v2` (a nie wyłącznie zgody symulowanych agentów).

---

## 4. Eksperyment E3 — Macierz 4×4 (`A1–A4 × R1–R4`, 8 przypadków × 2 powtórzenia)

Pliki: `backend/data/benchmarks/e3_matrix_8cases_2reps.json`, `e3_matrix_8cases_2reps.csv`  
Liczba komórek macierzy: `16` (`16` uruchomień na komórkę = `256` ewaluacji), czas całkowity: `< 20 ms` (tryb `fixture`), stabilność per przypadek: `100%`.

| Autor \ Redakcja | **R1 Majority** | **R2 Weighted** | **R3 Discussion** | **R4 Adaptive** | Śr. rozwiązane usterki |
| --- | :---: | :---: | :---: | :---: | :---: |
| **A1 Compliance** | acc 50% / accept 100% | **acc 100% / accept 50%** | **acc 100% / accept 50%** | **acc 100% / accept 50%** | 72.9% |
| **A2 Selective** | acc 50% / accept 100% | acc 50% / accept 100% | acc 50% / accept 100% | acc 50% / accept 100% | 45.8% |
| **A3 Rebuttal** | acc 50% / accept 100% | acc 50% / accept 100% | acc 50% / accept 100% | acc 50% / accept 100% | 91.7% |
| **A4 Adaptive** | acc 50% / accept 100% | acc 50% / accept 100% | acc 50% / accept 100% | acc 50% / accept 100% | **100.0%** |

**Wniosek (E3 / H1):** Widać wyraźną współzależność między strategią autora a redakcji — przy `A1 Compliance` samo głosowanie `R1` przepuszcza niepoprawnie poprawione prace (`100% accept`, `50%` zgodności ze wzorcem `v1`), podczas gdy `R2–R4` zachowują `100%` selektywności wobec rezydualnych zastrzeżeń eksperta. Przy silniejszych strategiach rewizji (`A3`, `A4`) odsetek rozwiązanych usterek rośnie do `91.7%–100%`.

---

## 5. Stabilność decyzji na żywym LLM (3 powtórzenia) oraz Atrybucja Shapleya

Pliki: `backend/data/benchmarks/e2_stability_live_ollama_3reps.json`, `backend/data/benchmarks/shapley_disputed_cases.json`

### 5A. Stabilność przy 3 powtórzeniach na żywej Ollamie (`qwen2.5:3b`, `case_001`, tryb `llm`)
* Łączny koszt 3 pełnych powtórzeń: `5 107` tokenów, `42.6 s`.

| Strategia | Decyzje (3 powtórzenia) | Decyzja dominująca | Stabilność | Trafność |
| --- | :---: | :---: | :---: | :---: |
| **R1 – Majority-Based** | `reject`, `reject`, `reject` | `reject` | **100.0%** | 100.0% |
| **R2 – Expertise-Weighted** | `reject`, `reject`, `reject` | `reject` | **100.0%** | 100.0% |
| **R4 – Adaptive Editorial** | `reject`, `reject`, `reject` | `reject` | **100.0%** | 100.0% |

### 5B. Dokładna atrybucja wartości Shapleya recenzentów (wpływ na decyzję vs wkład w poprawność)

| Case (wzorzec) | Recenzent (`expertise`, głos) | Wpływ na decyzję (`ACCEPT`) | Wkład w poprawność decyzji |
| --- | --- | :---: | :---: |
| `case_001` (`reject`) | `reviewer_1` (`0.90`, `reject`) | **-0.833** | **+1.000** |
| `case_001` (`reject`) | `reviewer_2` (`0.50`, `accept`) | +0.167 | 0.000 |
| `case_001` (`reject`) | `reviewer_3` (`0.30`, `accept`) | +0.167 | 0.000 |
| `case_003` (`reject`) | `reviewer_1` (`0.95`, `reject`) | **-0.833** | **+1.000** |
| `case_003` (`reject`) | `reviewer_2` (`0.40`, `accept`) | +0.167 | 0.000 |
| `case_003` (`reject`) | `reviewer_3` (`0.25`, `accept`) | +0.167 | 0.000 |
| `case_006` (`accept`) | `reviewer_1` (`0.90`, `accept`) | **+0.833** | **+1.000** |
| `case_006` (`accept`) | `reviewer_2` (`0.45`, `reject`) | -0.167 | 0.000 |
| `case_006` (`accept`) | `reviewer_3` (`0.35`, `reject`) | -0.167 | 0.000 |

**Wniosek (E2.3 / Shapley):** Rozdzielenie wpływu na decyzję od wkładu w poprawność jasno identyfikuje recenzenta eksperckiego jako jedynego kontrybutora do trafności decyzji (`+1.000`) w przypadkach spornych 2:1, podczas gdy dwaj słabsi recenzenci generują niezerowy wpływ kierunkowy (`±0.167`) przy zerowym wkładzie w poprawność (`0.000`).

