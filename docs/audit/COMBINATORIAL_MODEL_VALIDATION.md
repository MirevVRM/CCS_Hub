# CCS Hub — комбинаторная проверка математической модели

Дата: 2026-09-20  
Метод: независимый exhaustive brute-force oracle с `Decimal`; production optimizer используется только для фактического результата.  
Production-код не изменялся.

## Итог

**FAILED — обнаружен 1 HIGH дефект математической оптимальности (`CCS-COMB-001`).**

Всего выполнено проверок: **474** — `442 PASS`, `31 FAIL`, `1 NOT_APPLICABLE`. Тридцать один FAIL — разные воспроизведения одной численной причины, а не 31 независимый defect.

| Набор | Результат |
| --- | --- |
| Ручные малые сценарии | PASS 56, FAIL 1 |
| Combinatorial/pairwise generation | PASS 180 |
| Near-boundary capacity/storage matrix | PASS 30, FAIL 30 |
| Schema/validation contracts | PASS 3 |
| Input-order permutations | PASS 50 |
| Rename/Unicode invariance | PASS 3 |
| Metamorphic properties | PASS 120, NOT_APPLICABLE 1 |

Покрытие generated matrix: emissions `1/2/3`; costs `10/30/100`; lifetimes `1/2/4`; horizons `2/3/4`; efficiency `0.5/0.9/1.0`; capacity и storage в режимах `scarce/exact/abundant`; portfolios из `2–5` предприятий.

## CCS-COMB-001 — CBC объявляет доказанным suboptimal Stage 1

**Severity:** HIGH  
**Категория:** MODEL / NUMERICAL / SOLVER / CO2 / CAPACITY / STORAGE  
**Файл и место:** `optimizer.py:59` (`CBC_PRIMAL_TOLERANCE = 2e-4`) и `optimizer.py:529–543`, функция `_solve()`; option передаётся CBC на строке 539.

**Описание**

На допустимых малых knapsack-сценариях около capacity/storage RHS CBC возвращает `Optimal Solution Found`, хотя выбранный Stage 1 schedule заведомо не максимизирует CO₂. Ошибка не является допустимым float drift: в минимальном production counterexample теряется `2 Mt` из возможных `5 Mt`.

**Минимальный counterexample**

- horizon `1`, efficiency `1`, minimum duration `1`;
- plants: `P1=1`, `P2=2`, `P3=3 Mt/y`;
- annual capacity `5.999999 Mt/y`, storage `100 Mt`;
- costs положительны и не влияют на Stage 1.

**Ручной расчёт**

Все восемь подмножеств легко перебираются. `P1+P2+P3=6` недопустимо, но `P2+P3=5 <= 5.999999` допустимо и является уникальным максимумом. Production выбирает `P1+P2=3` и сообщает `optimal`.

**Expected:** capture `5 Mt`, schedule `P2@Y1 + P3@Y1`, cost `130,000,000 EUR`.  
**Actual:** capture `3 Mt`, schedule `P1@Y1 + P2@Y1`, cost `50,000,000 EUR`, status `optimal`.  
**Impact:** Stage 1 strict priority нарушен; Stage 2/3 затем оптимизируют уже неверно заниженный capture target.

**Подтверждённая причина**

Production задаёт CBC `primalTolerance=2e-4`. Та же ошибка воспроизводится в голой трёхпеременной PuLP/CBC-модели без кода CCS Hub. При `2e-4` и `1e-5` CBC возвращает `3 Mt`; при `1e-6` и `1e-7` — правильные `5 Mt`. Следовательно, комментарий, трактующий `2e-4` как безопасные `0.0002 t` после scaling, неверен для фактического поведения CBC preprocessing/row scaling.

**Распространённость**

В targeted matrix из 60 малых near-boundary случаев ошиблись 30: проблема одинаково проявилась для annual capacity и cumulative storage. При gap `0.0005 Mt` production мог вернуть `4` вместо `5 Mt`; при меньших gap — `3` вместо `5 Mt`.

**Предлагаемое исправление**

Не менять business formula. Удалить чрезмерный custom `primalTolerance` либо установить отдельно доказанное строгое значение (контрпример проходит при `<=1e-6`), затем прогнать всю эту матрицу. Более устойчивый вариант — exact/integer нормализация физических CO₂ rows, аналогичная денежной exact representation, без предположения, что CBC tolerance измеряется непосредственно в исходных tonne units. Сохранить post-solve feasibility checks, но не считать их доказательством optimality.

**Статус:** FAIL — production-код в ходе этой проверки не исправлялся.

## Ограничения актуальной схемы

- `earliest_start` и `latest_start` отсутствуют в `Plant`; индивидуальные start-window кейсы — `NOT APPLICABLE`. Реальная timing-логика проверена через horizon, lifetime, minimum duration, capacity и storage.
- `capture_efficiency` глобальна для сценария. Эквивалентность `2×0.5` и `1×1.0` проверена между двумя сценариями.
- `max_co2_mt` — legacy-derived поле. Оно нормализуется к `emissions × lifetime` и не является независимым MILP constraint.

## Ручные эталонные сценарии

### CASE-001 — Baseline: one unrestricted plant

**Purpose** — Baseline formula and earliest feasible start. (Level A).

**Input** — `T=3`, `capacity=100 Mt/y`, `storage=100 Mt`, `m=1`, `η=1`. P1 Baseline: e=2, c=25, life=3.

**Manual reasoning** — At 2 Mt/y for 3 years, capture is 6 Mt and cost is 6e6 t × 25 EUR/t = 150m EUR; start 1 maximizes capture.

**Expected** — Stage 1 `6 Mt`; Stage 2 `150000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['2', '2', '2']]`; exhaustive variants `4`, feasible `4`.

**Actual** — status `optimal`; capture `6 Mt`; cost `150000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['2', '2', '2']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-002 — Equal CO2, different costs

**Purpose** — Stage 2 must select the cheapest equal-capture plant. (Level A).

**Input** — `T=1`, `capacity=1 Mt/y`, `storage=1 Mt`, `m=1`, `η=1`. P1 A: e=1, c=20, life=1; P2 B: e=1, c=40, life=1; P3 C: e=1, c=60, life=1.

**Manual reasoning** — Each plant gives 1 Mt; capacity admits one; 20 EUR/t is the unique minimum.

**Expected** — Stage 1 `1 Mt`; Stage 2 `20000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `1 Mt`; cost `20000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-003 — Cost order permutation C,A,B

**Purpose** — Input order invariance. (Level A).

**Input** — `T=1`, `capacity=1 Mt/y`, `storage=1 Mt`, `m=1`, `η=1`. P3 C: e=1, c=60, life=1; P1 A: e=1, c=20, life=1; P2 B: e=1, c=40, life=1.

**Manual reasoning** — The feasible objective set is unchanged by row order, so A remains the unique Stage 2 optimum.

**Expected** — Stage 1 `1 Mt`; Stage 2 `20000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `1 Mt`; cost `20000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-004 — Cost order permutation B,C,A

**Purpose** — Input order invariance. (Level A).

**Input** — `T=1`, `capacity=1 Mt/y`, `storage=1 Mt`, `m=1`, `η=1`. P2 B: e=1, c=40, life=1; P3 C: e=1, c=60, life=1; P1 A: e=1, c=20, life=1.

**Manual reasoning** — The feasible objective set is unchanged by row order, so A remains the unique Stage 2 optimum.

**Expected** — Stage 1 `1 Mt`; Stage 2 `20000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `1 Mt`; cost `20000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-005 — Equal cost, different CO2

**Purpose** — Stage 1 must select maximum capture. (Level A).

**Input** — `T=1`, `capacity=3 Mt/y`, `storage=3 Mt`, `m=1`, `η=1`. P1 A: e=1.6, c=30, life=1; P2 B: e=2, c=30, life=1; P3 C: e=3, c=30, life=1.

**Manual reasoning** — Flows 1.6, 2 and 3 cannot be paired under capacity 3; 3 Mt is the unique maximum.

**Expected** — Stage 1 `3 Mt`; Stage 2 `90000000 EUR`; Stage 3 start-sum `1`; schedule `P3@Y1`; annual load `[['3']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `3 Mt`; cost `90000000 EUR`; start-sum `1`; schedule `P3@Y1`; annual load `['3']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-006 — Minimal CO2 difference around 1 Mt

**Purpose** — Preserve a 1e-6 Mt objective difference. (Level A).

**Input** — `T=1`, `capacity=1.000001 Mt/y`, `storage=1.000001 Mt`, `m=1`, `η=1`. P1 P1: e=1.000000, c=30, life=1; P2 P2: e=1.000001, c=30, life=1; P3 P3: e=0.999999, c=30, life=1.

**Manual reasoning** — Only one fits; 1.000001 Mt is exactly larger than 1 and 0.999999 Mt.

**Expected** — Stage 1 `1.000001 Mt`; Stage 2 `30000030.000000 EUR`; Stage 3 start-sum `1`; schedule `P2@Y1`; annual load `[['1.000001']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `1.000001 Mt`; cost `30000030.000000 EUR`; start-sum `1`; schedule `P2@Y1`; annual load `['1.000001']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-007 — Minimal CO2 difference at micro scale

**Purpose** — Preserve a 1e-9 Mt difference near the lower scale. (Level A).

**Input** — `T=1`, `capacity=0.000001001 Mt/y`, `storage=0.000001001 Mt`, `m=1`, `η=1`. P1 P1: e=0.000001000, c=30, life=1; P2 P2: e=0.000001001, c=30, life=1; P3 P3: e=9.99E-7, c=30, life=1.

**Manual reasoning** — Only one fits; 0.000001001 Mt exceeds 0.000001000 Mt by 0.001 tonne.

**Expected** — Stage 1 `0.000001001 Mt`; Stage 2 `30.030000000 EUR`; Stage 3 start-sum `1`; schedule `P2@Y1`; annual load `[['0.000001001']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `0.000001001 Mt`; cost `30.030000000 EUR`; start-sum `1`; schedule `P2@Y1`; annual load `['0.000001001']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-008 — Minimal CO2 difference at 1000 Mt scale

**Purpose** — Preserve a 1e-6 Mt difference at a large scale. (Level A).

**Input** — `T=1`, `capacity=1000.000001 Mt/y`, `storage=1000.000001 Mt`, `m=1`, `η=1`. P1 P1: e=1000.000000, c=30, life=1; P2 P2: e=1000.000001, c=30, life=1; P3 P3: e=999.999999, c=30, life=1.

**Manual reasoning** — Only one fits; 1000.000001 Mt is the unique Stage 1 maximum.

**Expected** — Stage 1 `1000.000001 Mt`; Stage 2 `30000000030.000000 EUR`; Stage 3 start-sum `1`; schedule `P2@Y1`; annual load `[['1000.000001']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `1000.000001 Mt`; cost `30000000030.000000 EUR`; start-sum `1`; schedule `P2@Y1`; annual load `['1000.000001']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-009 — Minimal capture-cost difference

**Purpose** — Exact Stage 2 ordering for a one-EUR total gap. (Level A).

**Input** — `T=1`, `capacity=1 Mt/y`, `storage=1 Mt`, `m=1`, `η=1`. P1 P1: e=1, c=30.000000, life=1; P2 P2: e=1, c=30.000001, life=1; P3 P3: e=1, c=29.999999, life=1.

**Manual reasoning** — Capture is equal; 29.999999 EUR/t is lower than 30 and 30.000001.

**Expected** — Stage 1 `1 Mt`; Stage 2 `29999999.000000 EUR`; Stage 3 start-sum `1`; schedule `P3@Y1`; annual load `[['1']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `1 Mt`; cost `29999999.000000 EUR`; start-sum `1`; schedule `P3@Y1`; annual load `['1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-010 — Two fully symmetric plants

**Purpose** — Distinguish objective correctness from arbitrary identity. (Level A).

**Input** — `T=1`, `capacity=1 Mt/y`, `storage=1 Mt`, `m=1`, `η=1`. P1 P1: e=1, c=30, life=1; P2 P2: e=1, c=30, life=1.

**Manual reasoning** — Either plant is mathematically equivalent; capture, cost and start-sum must match even if ID is arbitrary.

**Expected** — Stage 1 `1 Mt`; Stage 2 `30000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1 / P2@Y1`; annual load `[['1'], ['1']]`; exhaustive variants `4`, feasible `3`.

**Actual** — status `optimal`; capture `1 Mt`; cost `30000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-011 — Earlier tie-break cannot raise cost

**Purpose** — Strict Stage 2 priority over Stage 3. (Level B).

**Input** — `T=2`, `capacity=1 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 ShortCheap: e=1, c=1E-7, life=1; P2 ShortMid: e=1, c=2E-7, life=1; P3 LongExpensive: e=1, c=3E-7, life=2.

**Manual reasoning** — Maximum capture is 2 Mt. Cheap short P1 in year 1 plus long P3 in year 2 costs 0.4 EUR, below the earlier P3-only schedule at 0.6 EUR.

**Expected** — Stage 1 `2 Mt`; Stage 2 `0.4000000 EUR`; Stage 3 start-sum `3`; schedule `P1@Y1+P3@Y2`; annual load `[['1', '1']]`; exhaustive variants `12`, feasible `7`.

**Actual** — status `optimal`; capture `2 Mt`; cost `0.4000000 EUR`; start-sum `3`; schedule `P1@Y1+P3@Y2`; annual load `['1', '1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-012 — Capacity abundant

**Purpose** — Inactive annual-capacity constraint. (Level A).

**Input** — `T=1`, `capacity=100 Mt/y`, `storage=100 Mt`, `m=1`, `η=1`. P1 P1: e=1, c=10, life=1; P2 P2: e=2, c=20, life=1; P3 P3: e=3, c=30, life=1.

**Manual reasoning** — All three total 6 Mt/y, far below 100; Stage 1 selects all.

**Expected** — Stage 1 `6 Mt`; Stage 2 `140000000 EUR`; Stage 3 start-sum `3`; schedule `P1@Y1+P2@Y1+P3@Y1`; annual load `[['6']]`; exhaustive variants `8`, feasible `8`.

**Actual** — status `optimal`; capture `6 Mt`; cost `140000000 EUR`; start-sum `3`; schedule `P1@Y1+P2@Y1+P3@Y1`; annual load `['6']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-013 — Capacity exactly equals demand

**Purpose** — Exact annual boundary. (Level A).

**Input** — `T=1`, `capacity=6 Mt/y`, `storage=100 Mt`, `m=1`, `η=1`. P1 P1: e=1, c=10, life=1; P2 P2: e=2, c=20, life=1; P3 P3: e=3, c=30, life=1.

**Manual reasoning** — All three total exactly 6 Mt/y and must remain feasible.

**Expected** — Stage 1 `6 Mt`; Stage 2 `140000000 EUR`; Stage 3 start-sum `3`; schedule `P1@Y1+P2@Y1+P3@Y1`; annual load `[['6']]`; exhaustive variants `8`, feasible `8`.

**Actual** — status `optimal`; capture `6 Mt`; cost `140000000 EUR`; start-sum `3`; schedule `P1@Y1+P2@Y1+P3@Y1`; annual load `['6']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-014 — Capacity 1e-6 below demand

**Purpose** — Strict annual boundary. (Level A).

**Input** — `T=1`, `capacity=5.999999 Mt/y`, `storage=100 Mt`, `m=1`, `η=1`. P1 P1: e=1, c=10, life=1; P2 P2: e=2, c=20, life=1; P3 P3: e=3, c=30, life=1.

**Manual reasoning** — All three total 6 and are infeasible at 5.999999; the best subset is P2+P3 = 5 Mt.

**Expected** — Stage 1 `5 Mt`; Stage 2 `130000000 EUR`; Stage 3 start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `[['5']]`; exhaustive variants `8`, feasible `7`.

**Actual** — status `optimal`; capture `3 Mt`; cost `50000000 EUR`; start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `['3']`.

**Status** — `FAIL`.

**Notes** — Нет.

### CASE-015 — Very small capacity

**Purpose** — Presolve and optimum under a 2 Mt/y limit. (Level A).

**Input** — `T=1`, `capacity=2 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 A: e=4, c=10, life=1; P2 B: e=2, c=10, life=1; P3 C: e=1, c=10, life=1.

**Manual reasoning** — P1=4 cannot connect; P2=2 beats P3=1 and P2+P3 is infeasible.

**Expected** — Stage 1 `2 Mt`; Stage 2 `20000000 EUR`; Stage 3 start-sum `1`; schedule `P2@Y1`; annual load `[['2']]`; exhaustive variants `8`, feasible `3`.

**Actual** — status `optimal`; capture `2 Mt`; cost `20000000 EUR`; start-sum `1`; schedule `P2@Y1`; annual load `['2']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-016 — One large versus two small

**Purpose** — Reject greedy selection of the largest single plant. (Level C).

**Input** — `T=1`, `capacity=6 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 A: e=5, c=10, life=1; P2 B: e=3, c=10, life=1; P3 C: e=3, c=10, life=1.

**Manual reasoning** — P2+P3 fill 6 Mt/y, exceeding P1's 5 Mt/y.

**Expected** — Stage 1 `6 Mt`; Stage 2 `60000000 EUR`; Stage 3 start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `[['6']]`; exhaustive variants `8`, feasible `5`.

**Actual** — status `optimal`; capture `6 Mt`; cost `60000000 EUR`; start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `['6']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-017 — Cheaper large plant loses Stage 1

**Purpose** — Cost must not influence Stage 1. (Level B).

**Input** — `T=1`, `capacity=6 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 A: e=5, c=10, life=1; P2 B: e=3, c=50, life=1; P3 C: e=3, c=50, life=1.

**Manual reasoning** — P1 is cheaper but captures 5; expensive P2+P3 capture 6 and must win.

**Expected** — Stage 1 `6 Mt`; Stage 2 `300000000 EUR`; Stage 3 start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `[['6']]`; exhaustive variants `8`, feasible `5`.

**Actual** — status `optimal`; capture `6 Mt`; cost `300000000 EUR`; start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `['6']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-018 — Equal capture combinations, cheaper pair

**Purpose** — Stage 2 choice between equal Stage 1 optima. (Level B).

**Input** — `T=1`, `capacity=6 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 A: e=6, c=100, life=1; P2 B: e=3, c=20, life=1; P3 C: e=3, c=20, life=1.

**Manual reasoning** — P1 captures 6 at 600m EUR; P2+P3 capture 6 at 120m EUR.

**Expected** — Stage 1 `6 Mt`; Stage 2 `120000000 EUR`; Stage 3 start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `[['6']]`; exhaustive variants `8`, feasible `5`.

**Actual** — status `optimal`; capture `6 Mt`; cost `120000000 EUR`; start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `['6']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-019 — Storage abundant

**Purpose** — Inactive cumulative-storage constraint. (Level A).

**Input** — `T=2`, `capacity=100 Mt/y`, `storage=100 Mt`, `m=1`, `η=1`. P1 A: e=2, c=10, life=2; P2 B: e=3, c=10, life=2.

**Manual reasoning** — Both start in year 1 and capture 4+6=10 Mt, far below storage 100.

**Expected** — Stage 1 `10 Mt`; Stage 2 `100000000 EUR`; Stage 3 start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `[['5', '5']]`; exhaustive variants `9`, feasible `9`.

**Actual** — status `optimal`; capture `10 Mt`; cost `100000000 EUR`; start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `['5', '5']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-020 — Storage exactly 10 Mt

**Purpose** — Exact cumulative boundary. (Level A).

**Input** — `T=2`, `capacity=100 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 A: e=2, c=10, life=2; P2 B: e=3, c=10, life=2.

**Manual reasoning** — Both plants capture exactly 10 Mt and must remain feasible.

**Expected** — Stage 1 `10 Mt`; Stage 2 `100000000 EUR`; Stage 3 start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `[['5', '5']]`; exhaustive variants `9`, feasible `9`.

**Actual** — status `optimal`; capture `10 Mt`; cost `100000000 EUR`; start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `['5', '5']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-021 — Storage 1e-6 below 10 Mt

**Purpose** — Strict cumulative boundary. (Level A).

**Input** — `T=2`, `capacity=100 Mt/y`, `storage=9.999999 Mt`, `m=1`, `η=1`. P1 A: e=2, c=10, life=2; P2 B: e=3, c=10, life=2.

**Manual reasoning** — Both total 10 and are infeasible at 9.999999; P2 alone gives the best 6 Mt.

**Expected** — Stage 1 `8 Mt`; Stage 2 `80000000 EUR`; Stage 3 start-sum `3`; schedule `P1@Y2+P2@Y1`; annual load `[['3', '5']]`; exhaustive variants `9`, feasible `8`.

**Actual** — status `optimal`; capture `8 Mt`; cost `80000000 EUR`; start-sum `3`; schedule `P1@Y2+P2@Y1`; annual load `['3', '5']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-022 — Very small storage

**Purpose** — Optimize cumulative capture rather than annual flow only. (Level C).

**Input** — `T=2`, `capacity=100 Mt/y`, `storage=3 Mt`, `m=1`, `η=1`. P1 A: e=2, c=10, life=2; P2 B: e=1, c=10, life=2; P3 C: e=1, c=10, life=1.

**Manual reasoning** — P2 captures 2 Mt over two years and P3 adds 1 Mt in year 1, exactly filling storage 3.

**Expected** — Stage 1 `3 Mt`; Stage 2 `30000000 EUR`; Stage 3 start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `[['2', '1']]`; exhaustive variants `18`, feasible `9`.

**Actual** — status `optimal`; capture `3 Mt`; cost `30000000 EUR`; start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `['2', '1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-023 — Capacity-only bottleneck

**Purpose** — Annual capacity is the sole active bottleneck. (Level B).

**Input** — `T=2`, `capacity=2 Mt/y`, `storage=100 Mt`, `m=1`, `η=1`. P1 ShortHigh: e=3, c=10, life=1; P2 LongLow: e=2, c=10, life=2.

**Manual reasoning** — P1 exceeds capacity 2; P2 captures 4 Mt over two years.

**Expected** — Stage 1 `4 Mt`; Stage 2 `40000000 EUR`; Stage 3 start-sum `1`; schedule `P2@Y1`; annual load `[['2', '2']]`; exhaustive variants `6`, feasible `3`.

**Actual** — status `optimal`; capture `4 Mt`; cost `40000000 EUR`; start-sum `1`; schedule `P2@Y1`; annual load `['2', '2']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-024 — Storage-only bottleneck

**Purpose** — Storage is the sole active bottleneck. (Level B).

**Input** — `T=2`, `capacity=100 Mt/y`, `storage=3 Mt`, `m=1`, `η=1`. P1 ShortHigh: e=3, c=10, life=1; P2 LongLow: e=2, c=10, life=2.

**Manual reasoning** — P1 captures 3 Mt; P2 cannot start in year 1 at storage 3 and only captures 2 if delayed, so P1 wins.

**Expected** — Stage 1 `3 Mt`; Stage 2 `30000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['3', '0']]`; exhaustive variants `6`, feasible `3`.

**Actual** — status `optimal`; capture `3 Mt`; cost `30000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['3', '0']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-025 — Capacity and storage both active

**Purpose** — Exercise both physical limits in one optimum. (Level C).

**Input** — `T=3`, `capacity=3 Mt/y`, `storage=7 Mt`, `m=1`, `η=1`. P1 Long: e=2, c=10, life=3; P2 Medium: e=1.5, c=10, life=2; P3 Short: e=1, c=10, life=1.

**Manual reasoning** — P1 contributes 6 Mt over three years and P3 adds 1 Mt in year 1: year-1 load=3 and total storage=7, both exact.

**Expected** — Stage 1 `7 Mt`; Stage 2 `70000000 EUR`; Stage 3 start-sum `2`; schedule `P1@Y1+P3@Y1`; annual load `[['3', '2', '2']]`; exhaustive variants `24`, feasible `16`.

**Actual** — status `optimal`; capture `7 Mt`; cost `70000000 EUR`; start-sum `2`; schedule `P1@Y1+P3@Y1`; annual load `['3', '2', '2']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-026 — Minimum-duration boundary

**Purpose** — Lifetime below/equal/above minimum duration. (Level A).

**Input** — `T=3`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=2`, `η=1`. P1 Below: e=1, c=10, life=1; P2 Equal: e=1, c=10, life=2; P3 Above: e=1, c=10, life=3.

**Manual reasoning** — Lifetime 1 has no allowed start at minimum 2; lifetimes 2 and 3 start in year 1 and capture 2+3 Mt.

**Expected** — Stage 1 `5 Mt`; Stage 2 `50000000 EUR`; Stage 3 start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `[['2', '2', '1']]`; exhaustive variants `6`, feasible `6`.

**Actual** — status `optimal`; capture `5 Mt`; cost `50000000 EUR`; start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `['2', '2', '1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-027 — Remaining-lifetime spectrum

**Purpose** — Manual active-year totals for lifetimes 1,2,5,horizon. (Level A).

**Input** — `T=4`, `capacity=10 Mt/y`, `storage=20 Mt`, `m=1`, `η=1`. P1 P1: e=1, c=10, life=1; P2 P2: e=1, c=10, life=2; P3 P3: e=1, c=10, life=5; P4 P4: e=1, c=10, life=4.

**Manual reasoning** — In horizon 4, active years are 1,2,4,4, so total capture is 11 Mt.

**Expected** — Stage 1 `11 Mt`; Stage 2 `110000000 EUR`; Stage 3 start-sum `4`; schedule `P1@Y1+P2@Y1+P3@Y1+P4@Y1`; annual load `[['4', '3', '2', '2']]`; exhaustive variants `150`, feasible `150`.

**Actual** — status `optimal`; capture `11 Mt`; cost `110000000 EUR`; start-sum `4`; schedule `P1@Y1+P2@Y1+P3@Y1+P4@Y1`; annual load `['4', '3', '2', '2']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-028 — Storage forces a late start

**Purpose** — Late start truncation by horizon/lifetime. (Level C).

**Input** — `T=3`, `capacity=4 Mt/y`, `storage=8 Mt`, `m=1`, `η=1`. P1 DelayedByStorage: e=4, c=10, life=3.

**Manual reasoning** — Start 1 captures 12 Mt and violates storage 8; start 2 captures exactly 8 over years 2-3 and is optimal.

**Expected** — Stage 1 `8 Mt`; Stage 2 `80000000 EUR`; Stage 3 start-sum `2`; schedule `P1@Y2`; annual load `[['0', '4', '4']]`; exhaustive variants `4`, feasible `3`.

**Actual** — status `optimal`; capture `8 Mt`; cost `80000000 EUR`; start-sum `2`; schedule `P1@Y2`; annual load `['0', '4', '4']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-029 — Sequential use of capacity

**Purpose** — Use an early-only plant and delay a longer plant. (Level C).

**Input** — `T=2`, `capacity=2 Mt/y`, `storage=3 Mt`, `m=1`, `η=1`. P1 EarlyOnly: e=2, c=10, life=1; P2 Flexible: e=1, c=10, life=2.

**Manual reasoning** — P1 uses 2 Mt/y in year 1; P2 delayed to year 2 adds 1 Mt, giving 3 versus P2-alone 2.

**Expected** — Stage 1 `3 Mt`; Stage 2 `30000000 EUR`; Stage 3 start-sum `3`; schedule `P1@Y1+P2@Y2`; annual load `[['2', '1']]`; exhaustive variants `6`, feasible `5`.

**Actual** — status `optimal`; capture `3 Mt`; cost `30000000 EUR`; start-sum `3`; schedule `P1@Y1+P2@Y2`; annual load `['2', '1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-030 — Reject intuitive early long connection

**Purpose** — Global timing optimum over a locally attractive early start. (Level C).

**Input** — `T=2`, `capacity=3 Mt/y`, `storage=5 Mt`, `m=1`, `η=1`. P1 Long: e=2, c=10, life=2; P2 ShortHigh: e=3, c=10, life=1.

**Manual reasoning** — Starting P1 in year 1 gives 4 Mt and blocks P2. P2 in year 1 plus delayed P1 in year 2 gives 3+2=5 Mt.

**Expected** — Stage 1 `5 Mt`; Stage 2 `50000000 EUR`; Stage 3 start-sum `3`; schedule `P1@Y2+P2@Y1`; annual load `[['3', '2']]`; exhaustive variants `6`, feasible `5`.

**Actual** — status `optimal`; capture `5 Mt`; cost `50000000 EUR`; start-sum `3`; schedule `P1@Y2+P2@Y1`; annual load `['3', '2']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-031 — Minimum supported efficiency

**Purpose** — Lower numeric efficiency boundary. (Level A).

**Input** — `T=1`, `capacity=1 Mt/y`, `storage=1 Mt`, `m=1`, `η=1E-9`. P1 P1: e=1, c=25, life=1.

**Manual reasoning** — 1 Mt/y × 1e-9 = 1e-9 Mt = 0.001 tonne captured.

**Expected** — Stage 1 `1E-9 Mt`; Stage 2 `0.025000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1E-9']]`; exhaustive variants `2`, feasible `2`.

**Actual** — status `optimal`; capture `1E-9 Mt`; cost `0.025000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1E-9']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-032 — Efficiency 0.5

**Purpose** — Captured-emissions formula. (Level A).

**Input** — `T=1`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=0.5`. P1 P1: e=2, c=25, life=1.

**Manual reasoning** — 2 Mt/y × 0.5 = 1 Mt captured and 25m EUR at 25 EUR/t.

**Expected** — Stage 1 `1.0 Mt`; Stage 2 `25000000.0 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1.0']]`; exhaustive variants `2`, feasible `2`.

**Actual** — status `optimal`; capture `1.0 Mt`; cost `25000000.0 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1.0']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-033 — Efficiency 0.9

**Purpose** — Captured-emissions formula. (Level A).

**Input** — `T=1`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=0.9`. P1 P1: e=2, c=25, life=1.

**Manual reasoning** — 2 Mt/y × 0.9 = 1.8 Mt captured.

**Expected** — Stage 1 `1.8 Mt`; Stage 2 `45000000.0 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1.8']]`; exhaustive variants `2`, feasible `2`.

**Actual** — status `optimal`; capture `1.8 Mt`; cost `45000000.0 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1.8']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-034 — Efficiency 1.0

**Purpose** — Captured-emissions formula. (Level A).

**Input** — `T=1`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 P1: e=2, c=25, life=1.

**Manual reasoning** — 2 Mt/y × 1 = 2 Mt captured.

**Expected** — Stage 1 `2 Mt`; Stage 2 `50000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['2']]`; exhaustive variants `2`, feasible `2`.

**Actual** — status `optimal`; capture `2 Mt`; cost `50000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['2']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-035 — Equivalent captured CO2: 2×0.5

**Purpose** — First half of cross-scenario captured equivalence. (Level A).

**Input** — `T=1`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=0.5`. P1 Raw2: e=2, c=30, life=1.

**Manual reasoning** — The scenario captures 1 Mt.

**Expected** — Stage 1 `1.0 Mt`; Stage 2 `30000000.0 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1.0']]`; exhaustive variants `2`, feasible `2`.

**Actual** — status `optimal`; capture `1.0 Mt`; cost `30000000.0 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1.0']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-036 — Equivalent captured CO2: 1×1.0

**Purpose** — Second half of cross-scenario captured equivalence. (Level A).

**Input** — `T=1`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 Raw1: e=1, c=30, life=1.

**Manual reasoning** — The scenario also captures 1 Mt; global efficiency prevents mixing efficiencies within one portfolio.

**Expected** — Stage 1 `1 Mt`; Stage 2 `30000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1']]`; exhaustive variants `2`, feasible `2`.

**Actual** — status `optimal`; capture `1 Mt`; cost `30000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-037 — Cost conversion for 1 Mt

**Purpose** — Mt-to-tonne monetary conversion. (Level A).

**Input** — `T=1`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 P1: e=1, c=25, life=1.

**Manual reasoning** — 1 Mt × 1,000,000 t/Mt × 25 EUR/t = 25,000,000 EUR.

**Expected** — Stage 1 `1 Mt`; Stage 2 `25000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1']]`; exhaustive variants `2`, feasible `2`.

**Actual** — status `optimal`; capture `1 Mt`; cost `25000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-038 — Cost conversion for 0.5 Mt

**Purpose** — Mt-to-tonne monetary conversion. (Level A).

**Input** — `T=1`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 P1: e=0.5, c=25, life=1.

**Manual reasoning** — 0.5 Mt × 1,000,000 × 25 = 12,500,000 EUR.

**Expected** — Stage 1 `0.5 Mt`; Stage 2 `12500000.0 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['0.5']]`; exhaustive variants `2`, feasible `2`.

**Actual** — status `optimal`; capture `0.5 Mt`; cost `12500000.0 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['0.5']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-039 — Large expensive beats small cheap

**Purpose** — Strict Stage 1 priority. (Level B).

**Input** — `T=1`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 LargeExpensive: e=10, c=100, life=1; P2 SmallCheap: e=9, c=1, life=1.

**Manual reasoning** — Only one fits; 10 Mt at 100 EUR/t must beat 9 Mt at 1 EUR/t.

**Expected** — Stage 1 `10 Mt`; Stage 2 `1000000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['10']]`; exhaustive variants `4`, feasible `3`.

**Actual** — status `optimal`; capture `10 Mt`; cost `1000000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['10']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-040 — Equal cumulative schedules, Stage 3

**Purpose** — Documented earlier-start tie-break. (Level C).

**Input** — `T=2`, `capacity=1 Mt/y`, `storage=2 Mt`, `m=1`, `η=1`. P1 Short: e=1, c=25, life=1; P2 Long: e=1, c=25, life=2.

**Manual reasoning** — P2 from year 1 captures 2 Mt at 50m EUR with start-sum 1. P1 year 1 + P2 year 2 has the same capture/cost but start-sum 3.

**Expected** — Stage 1 `2 Mt`; Stage 2 `50000000 EUR`; Stage 3 start-sum `1`; schedule `P2@Y1`; annual load `[['1', '1']]`; exhaustive variants `6`, feasible `5`.

**Actual** — status `optimal`; capture `2 Mt`; cost `50000000 EUR`; start-sum `1`; schedule `P2@Y1`; annual load `['1', '1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-041 — Dominance baseline

**Purpose** — Reference optimum before adding a dominated plant. (Level A).

**Input** — `T=1`, `capacity=3 Mt/y`, `storage=3 Mt`, `m=1`, `η=1`. P1 Best: e=3, c=30, life=1; P2 Alternative: e=2, c=20, life=1.

**Manual reasoning** — P1 captures 3 Mt and beats P2's 2 Mt.

**Expected** — Stage 1 `3 Mt`; Stage 2 `90000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['3']]`; exhaustive variants `4`, feasible `3`.

**Actual** — status `optimal`; capture `3 Mt`; cost `90000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['3']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-042 — Add an explicitly dominated plant

**Purpose** — A worse same-flow alternative must not change optimum. (Level A).

**Input** — `T=1`, `capacity=3 Mt/y`, `storage=3 Mt`, `m=1`, `η=1`. P1 Best: e=3, c=30, life=1; P2 Alternative: e=2, c=20, life=1; P3 Dominated: e=3, c=50, life=1.

**Manual reasoning** — P3 has the same 3 Mt flow as P1 but higher cost and no lifetime advantage; P1 remains optimal.

**Expected** — Stage 1 `3 Mt`; Stage 2 `90000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['3']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `3 Mt`; cost `90000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['3']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-043 — Add a strictly better plant

**Purpose** — A dominating alternative must replace the prior optimum. (Level A).

**Input** — `T=1`, `capacity=3.1 Mt/y`, `storage=3.1 Mt`, `m=1`, `η=1`. P1 OldBest: e=3, c=30, life=1; P2 P2: e=2, c=20, life=1; P3 Dominant: e=3.1, c=10, life=1.

**Manual reasoning** — P3 captures 3.1 Mt versus 3 and is also cheaper; capacity 3.1 admits it alone.

**Expected** — Stage 1 `3.1 Mt`; Stage 2 `31000000.0 EUR`; Stage 3 start-sum `1`; schedule `P3@Y1`; annual load `[['3.1']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `3.1 Mt`; cost `31000000.0 EUR`; start-sum `1`; schedule `P3@Y1`; annual load `['3.1']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-044 — Four-way symmetry

**Purpose** — Objective correctness under multiple equivalent identities. (Level A).

**Input** — `T=1`, `capacity=2 Mt/y`, `storage=2 Mt`, `m=1`, `η=1`. P1 Sym1: e=1, c=10, life=1; P2 Sym2: e=1, c=10, life=1; P3 Sym3: e=1, c=10, life=1; P4 Sym4: e=1, c=10, life=1.

**Manual reasoning** — Any two of four identical 1 Mt plants fill capacity 2; all have the same three objectives.

**Expected** — Stage 1 `2 Mt`; Stage 2 `20000000 EUR`; Stage 3 start-sum `2`; schedule `P1@Y1+P2@Y1 / P1@Y1+P3@Y1 / P1@Y1+P4@Y1 / P2@Y1+P3@Y1 / P2@Y1+P4@Y1 / P3@Y1+P4@Y1`; annual load `[['2'], ['2'], ['2'], ['2'], ['2'], ['2']]`; exhaustive variants `16`, feasible `11`.

**Actual** — status `optimal`; capture `2 Mt`; cost `20000000 EUR`; start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `['2']`.

**Status** — `PASS`.

**Notes** — Нет.

### CASE-045 — Legacy max_co2 is derived

**Purpose** — Confirm max_co2_mt is not an independent MILP constraint. (Level A).

**Input** — `T=2`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 Legacy: e=1, c=10, life=2.

**Manual reasoning** — The supplied legacy value 999 is normalized to 2×1=2 Mt; capture is governed by flow, lifetime and horizon.

**Expected** — Stage 1 `2 Mt`; Stage 2 `20000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1', '1']]`; exhaustive variants `3`, feasible `3`.

**Actual** — status `optimal`; capture `2 Mt`; cost `20000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1', '1']`.

**Status** — `PASS`.

**Notes** — The actual normalized field is recorded in the result.

### TRAP-001 — Decimal capacity 0.1+0.2

**Purpose** — Binary-float boundary at an exact physical sum. (Level C).

**Input** — `T=1`, `capacity=0.3 Mt/y`, `storage=1 Mt`, `m=1`, `η=1`. P1 P1: e=0.1, c=10, life=1; P2 P2: e=0.2, c=10, life=1.

**Manual reasoning** — Decimal arithmetic gives exactly 0.3, so both plants must fit capacity 0.3.

**Expected** — Stage 1 `0.3 Mt`; Stage 2 `3000000.0 EUR`; Stage 3 start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `[['0.3']]`; exhaustive variants `4`, feasible `4`.

**Actual** — status `optimal`; capture `0.3 Mt`; cost `3000000.0 EUR`; start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `['0.3']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-002 — Decimal storage 0.1+0.2

**Purpose** — Binary-float boundary for cumulative storage. (Level C).

**Input** — `T=1`, `capacity=1 Mt/y`, `storage=0.3 Mt`, `m=1`, `η=1`. P1 P1: e=0.1, c=10, life=1; P2 P2: e=0.2, c=10, life=1.

**Manual reasoning** — The total 0.3 Mt exactly equals storage and must remain feasible.

**Expected** — Stage 1 `0.3 Mt`; Stage 2 `3000000.0 EUR`; Stage 3 start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `[['0.3']]`; exhaustive variants `4`, feasible `4`.

**Actual** — status `optimal`; capture `0.3 Mt`; cost `3000000.0 EUR`; start-sum `2`; schedule `P1@Y1+P2@Y1`; annual load `['0.3']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-003 — Three cheap plants beat every pair

**Purpose** — Combination cost choice among equal-capture packs. (Level C).

**Input** — `T=1`, `capacity=7 Mt/y`, `storage=7 Mt`, `m=1`, `η=1`. P1 P1: e=4, c=100, life=1; P2 P2: e=3, c=100, life=1; P3 P3: e=3, c=10, life=1; P4 P4: e=2, c=10, life=1; P5 P5: e=2, c=10, life=1.

**Manual reasoning** — Several schedules fill 7 Mt; P3+P4+P5 costs 70m EUR and is cheaper than any 7 Mt pair involving P1/P2.

**Expected** — Stage 1 `7 Mt`; Stage 2 `70000000 EUR`; Stage 3 start-sum `3`; schedule `P3@Y1+P4@Y1+P5@Y1`; annual load `[['7']]`; exhaustive variants `32`, feasible `18`.

**Actual** — status `optimal`; capture `7 Mt`; cost `70000000 EUR`; start-sum `3`; schedule `P3@Y1+P4@Y1+P5@Y1`; annual load `['7']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-004 — Short high-flow versus long low-flow

**Purpose** — Same cumulative capture through different shapes. (Level C).

**Input** — `T=2`, `capacity=2 Mt/y`, `storage=2 Mt`, `m=1`, `η=1`. P1 Short: e=2, c=20, life=1; P2 Long: e=1, c=30, life=2.

**Manual reasoning** — Both alternatives capture 2 Mt; short P1 costs 40m, long P2 costs 60m, so P1 wins despite equal start-sum.

**Expected** — Stage 1 `2 Mt`; Stage 2 `40000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['2', '0']]`; exhaustive variants `6`, feasible `4`.

**Actual** — status `optimal`; capture `2 Mt`; cost `40000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['2', '0']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-005 — Minimum duration removes apparent giant

**Purpose** — Prevent an invalid high-flow plant from influencing Stage 1. (Level C).

**Input** — `T=2`, `capacity=4 Mt/y`, `storage=4 Mt`, `m=2`, `η=1`. P1 InvalidGiant: e=4, c=1, life=1; P2 Valid: e=2, c=100, life=2.

**Manual reasoning** — P1 has lifetime 1 and is invalid at minimum duration 2; P2 captures 4 Mt over two years.

**Expected** — Stage 1 `4 Mt`; Stage 2 `400000000 EUR`; Stage 3 start-sum `1`; schedule `P2@Y1`; annual load `[['2', '2']]`; exhaustive variants `2`, feasible `2`.

**Actual** — status `optimal`; capture `4 Mt`; cost `400000000 EUR`; start-sum `1`; schedule `P2@Y1`; annual load `['2', '2']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-006 — Wide cost outlier with material gap

**Purpose** — An unused huge coefficient must not hide the true Stage 2 order. (Level C).

**Input** — `T=2`, `capacity=100000 Mt/y`, `storage=200000 Mt`, `m=1`, `η=1`. P1 P1: e=100000, c=1, life=1; P2 P2: e=100000, c=2, life=1; P3 P3: e=100000, c=1.0000001, life=2; P4 P4: e=100000, c=1000000, life=2.

**Manual reasoning** — Maximum capture is 2 Mt; exact enumeration chooses P1 year 1 plus P3 year 2, not the 10,000-EUR dearer alternative.

**Expected** — Stage 1 `200000 Mt`; Stage 2 `200000010000.0000000 EUR`; Stage 3 start-sum `3`; schedule `P1@Y1+P3@Y2`; annual load `[['100000', '100000']]`; exhaustive variants `36`, feasible `11`.

**Actual** — status `optimal`; capture `200000 Mt`; cost `200000010000.0000000 EUR`; start-sum `3`; schedule `P1@Y1+P3@Y2`; annual load `['100000', '100000']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-007 — Digitwise microscopic cost order

**Purpose** — Exact cost ordering below ordinary display precision. (Level C).

**Input** — `T=2`, `capacity=1 Mt/y`, `storage=2 Mt`, `m=1`, `η=1`. P1 P1: e=1, c=1E-9, life=1; P2 P2: e=1, c=2E-9, life=1; P3 P3: e=1, c=1.0005E-9, life=2; P4 P4: e=1, c=1000000, life=2.

**Manual reasoning** — P1 year 1 + P3 year 2 is cheaper than alternatives by an exact Decimal amount even with the 1e6 EUR/t outlier.

**Expected** — Stage 1 `2 Mt`; Stage 2 `0.0020005000000 EUR`; Stage 3 start-sum `3`; schedule `P1@Y1+P3@Y2`; annual load `[['1', '1']]`; exhaustive variants `36`, feasible `11`.

**Actual** — status `optimal`; capture `2 Mt`; cost `0.0020005000000 EUR`; start-sum `3`; schedule `P1@Y1+P3@Y2`; annual load `['1', '1']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-008 — Tiny capture advantage versus huge cost

**Purpose** — Stage 1 cannot trade 1e-6 Mt for cost. (Level C).

**Input** — `T=1`, `capacity=1.000001 Mt/y`, `storage=1.000001 Mt`, `m=1`, `η=1`. P1 TinyAdvantage: e=1.000001, c=1000000, life=1; P2 AlmostFree: e=1, c=1E-9, life=1.

**Manual reasoning** — P1 captures 1.000001 Mt and must beat the almost-free 1 Mt P2.

**Expected** — Stage 1 `1.000001 Mt`; Stage 2 `1000001000000.000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1.000001']]`; exhaustive variants `4`, feasible `3`.

**Actual** — status `optimal`; capture `1.000001 Mt`; cost `1000001000000.000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1.000001']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-009 — One-EUR total cost gap with outlier

**Purpose** — Exact Stage 2 order in a wide coefficient set. (Level C).

**Input** — `T=1`, `capacity=1 Mt/y`, `storage=1 Mt`, `m=1`, `η=1`. P1 P1: e=1, c=30, life=1; P2 P2: e=1, c=30.000001, life=1; P3 P3: e=1, c=1000000, life=1.

**Manual reasoning** — All capture 1 Mt; 30 EUR/t is exactly 1 EUR total cheaper than 30.000001 EUR/t, while the outlier is irrelevant.

**Expected** — Stage 1 `1 Mt`; Stage 2 `30000000 EUR`; Stage 3 start-sum `1`; schedule `P1@Y1`; annual load `[['1']]`; exhaustive variants `8`, feasible `4`.

**Actual** — status `optimal`; capture `1 Mt`; cost `30000000 EUR`; start-sum `1`; schedule `P1@Y1`; annual load `['1']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-010 — Storage-delayed large versus cheap pair

**Purpose** — Combine storage timing with Stage 2 cost. (Level C).

**Input** — `T=3`, `capacity=4 Mt/y`, `storage=8 Mt`, `m=1`, `η=1`. P1 DelayedExpensive: e=4, c=100, life=3; P2 LongCheap: e=2, c=10, life=3; P3 ShortCheap: e=2, c=10, life=1.

**Manual reasoning** — P1 can only start in year 2 to capture 8 Mt at 800m EUR. P2 over three years plus P3 in year 1 also capture 8 Mt but cost 80m EUR.

**Expected** — Stage 1 `8 Mt`; Stage 2 `80000000 EUR`; Stage 3 start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `[['4', '2', '2']]`; exhaustive variants `32`, feasible `11`.

**Actual** — status `optimal`; capture `8 Mt`; cost `80000000 EUR`; start-sum `2`; schedule `P2@Y1+P3@Y1`; annual load `['4', '2', '2']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-011 — One-year bottleneck changes cheapest schedule

**Purpose** — Use timing to avoid a single-year overload after Stage 1 tie. (Level C).

**Input** — `T=3`, `capacity=3 Mt/y`, `storage=8 Mt`, `m=1`, `η=1`. P1 EarlyCheap: e=3, c=1, life=1; P2 Long: e=2, c=10, life=3; P3 Medium: e=1, c=10, life=2.

**Manual reasoning** — Both candidate families reach 8 Mt. Cheap P1 in year 1 forces P2/P3 to year 2 and gives the lower exact cost.

**Expected** — Stage 1 `8 Mt`; Stage 2 `53000000 EUR`; Stage 3 start-sum `5`; schedule `P1@Y1+P2@Y2+P3@Y2`; annual load `[['3', '3', '2']]`; exhaustive variants `24`, feasible `18`.

**Actual** — status `optimal`; capture `8 Mt`; cost `53000000 EUR`; start-sum `5`; schedule `P1@Y1+P2@Y2+P3@Y2`; annual load `['3', '3', '2']`.

**Status** — `PASS`.

**Notes** — Нет.

### TRAP-012 — Non-greedy four-plant knapsack

**Purpose** — Largest single flow must not determine selection. (Level C).

**Input** — `T=1`, `capacity=10 Mt/y`, `storage=10 Mt`, `m=1`, `η=1`. P1 Largest: e=8, c=1, life=1; P2 Six: e=6, c=10, life=1; P3 FourExpensive: e=4, c=20, life=1; P4 FourCheap: e=4, c=5, life=1.

**Manual reasoning** — P1=8 cannot pair with 4; P2=6 plus either 4 exactly fills 10 and beats 8. Cost chooses the cheaper 4.

**Expected** — Stage 1 `10 Mt`; Stage 2 `80000000 EUR`; Stage 3 start-sum `2`; schedule `P2@Y1+P4@Y1`; annual load `[['10']]`; exhaustive variants `16`, feasible `8`.

**Actual** — status `optimal`; capture `10 Mt`; cost `80000000 EUR`; start-sum `2`; schedule `P2@Y1+P4@Y1`; annual load `['10']`.

**Status** — `PASS`.

**Notes** — Нет.

## Generated combinatorial matrix — все cases

| Case | n/T/η | Capacity / storage | Expected Q / C / tie | Actual Q / C / tie | Schedule | Status |
| --- | --- | --- | --- | --- | --- | --- |
| GEN-001 | 2/2/0.5 | 1.5 / 3.0 | 3.0 / 90000000.0 / 1 | 3.0 / 90000000.0 / 1 | P2@Y1 | PASS |
| GEN-002 | 3/3/0.5 | 3.0 / 3.0 | 3.0 / 175000000.0 / 6 | 3.0 / 175000000.0 / 6 | P1@Y1+P2@Y3+P3@Y2 | PASS |
| GEN-003 | 4/4/0.5 | 5.5 / 4.0 | 4.0 / 100000000.0 / 3 | 4.0 / 100000000.0 / 3 | P1@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-004 | 5/2/0.9 | 2.7 / 16.2 | 5.4 / 540000000.0 / 1 | 5.4 / 540000000.0 / 1 | P5@Y1 | PASS |
| GEN-005 | 2/3/0.9 | 2.7 / 4.5 | 4.5 / 207000000.0 / 2 | 4.5 / 207000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-006 | 3/4/0.9 | 6.4 / 10.8 | 9.0 / 648000000.0 / 2 | 9.0 / 648000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-007 | 4/2/1.0 | 3.0 / 12.0 | 6.0 / 300000000.0 / 5 | 6.0 / 300000000.0 / 5 | P2@Y1+P3@Y2+P4@Y2 | PASS |
| GEN-008 | 5/3/1.0 | 9.0 / 20.0 | 19.0 / 1040000000.0 / 5 | 19.0 / 1040000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-009 | 2/4/1.0 | 6.0 / 9.0 | 8.0 / 380000000.0 / 2 | 8.0 / 380000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-010 | 3/2/0.5 | 1.5 / 2.0 | 2.0 / 20000000.0 / 1 | 2.0 / 20000000.0 / 1 | P3@Y1 | PASS |
| GEN-011 | 4/3/0.5 | 4.0 / 3.0 | 3.0 / 210000000.0 / 3 | 3.0 / 210000000.0 / 3 | P1@Y2+P2@Y1 | PASS |
| GEN-012 | 5/4/0.5 | 6.5 / 6.0 | 6.0 / 205000000.0 / 7 | 6.0 / 205000000.0 / 7 | P2@Y1+P3@Y1+P4@Y4+P5@Y1 | PASS |
| GEN-013 | 2/2/0.9 | 2.7 / 7.2 | 5.4 / 162000000.0 / 1 | 5.4 / 162000000.0 / 1 | P2@Y1 | PASS |
| GEN-014 | 3/3/0.9 | 5.4 / 9.9 | 9.9 / 378000000.0 / 3 | 9.9 / 378000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-015 | 4/4/0.9 | 9.1 / 26.1 | 26.1 / 1017000000.0 / 4 | 26.1 / 1017000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-016 | 5/2/1.0 | 3.0 / 19.0 | 6.0 / 600000000.0 / 1 | 6.0 / 600000000.0 / 1 | P2@Y1 | PASS |
| GEN-017 | 2/3/1.0 | 3.0 / 6.0 | 5.0 / 230000000.0 / 2 | 5.0 / 230000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-018 | 3/4/1.0 | 7.0 / 14.0 | 13.0 / 440000000.0 / 3 | 13.0 / 440000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-019 | 4/2/0.5 | 1.5 / 3.0 | 3.0 / 90000000.0 / 1 | 3.0 / 90000000.0 / 1 | P2@Y1 | PASS |
| GEN-020 | 5/3/0.5 | 4.5 / 3.0 | 3.0 / 50000000.0 / 4 | 3.0 / 50000000.0 / 4 | P1@Y1+P2@Y2+P4@Y1 | PASS |
| GEN-021 | 2/4/0.5 | 3.5 / 3.0 | 3.0 / 90000000.0 / 1 | 3.0 / 90000000.0 / 1 | P1@Y1 | PASS |
| GEN-022 | 3/2/0.9 | 2.7 / 8.1 | 5.4 / 90000000.0 / 2 | 5.4 / 90000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-023 | 4/3/0.9 | 7.2 / 16.2 | 16.2 / 972000000.0 / 4 | 16.2 / 972000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-024 | 5/4/0.9 | 10.9 / 18.0 | 18.0 / 1224000000.0 / 5 | 18.0 / 1224000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-025 | 2/2/1.0 | 3.0 / 6.0 | 4.0 / 100000000.0 / 3 | 4.0 / 100000000.0 / 3 | P1@Y2+P2@Y1 | PASS |
| GEN-026 | 3/3/1.0 | 6.0 / 12.0 | 8.0 / 120000000.0 / 2 | 8.0 / 120000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-027 | 4/4/1.0 | 10.0 / 30.0 | 29.0 / 1130000000.0 / 4 | 29.0 / 1130000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-028 | 5/2/0.5 | 1.5 / 3.0 | 3.0 / 300000000.0 / 1 | 3.0 / 300000000.0 / 1 | P2@Y1 | PASS |
| GEN-029 | 2/3/0.5 | 1.5 / 3.0 | 3.0 / 210000000.0 / 3 | 3.0 / 210000000.0 / 3 | P1@Y2+P2@Y1 | PASS |
| GEN-030 | 3/4/0.5 | 4.0 / 6.0 | 6.0 / 475000000.0 / 5 | 6.0 / 475000000.0 / 5 | P1@Y2+P2@Y2+P3@Y1 | PASS |
| GEN-031 | 4/2/0.9 | 2.7 / 10.8 | 5.4 / 162000000.0 / 1 | 5.4 / 162000000.0 / 1 | P2@Y1 | PASS |
| GEN-032 | 5/3/0.9 | 8.1 / 14.4 | 14.4 / 738000000.0 / 5 | 14.4 / 738000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-033 | 2/4/0.9 | 5.5 / 9.9 | 9.9 / 801000000.0 / 2 | 9.9 / 801000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-034 | 3/2/1.0 | 3.0 / 12.0 | 6.0 / 600000000.0 / 1 | 6.0 / 600000000.0 / 1 | P2@Y1 | PASS |
| GEN-035 | 4/3/1.0 | 8.0 / 14.0 | 13.0 / 610000000.0 / 4 | 13.0 / 610000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-036 | 5/4/1.0 | 12.0 / 21.0 | 16.0 / 1320000000.0 / 3 | 16.0 / 1320000000.0 / 3 | P1@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-037 | 2/2/0.5 | 1.5 / 1.5 | 1.5 / 45000000.0 / 1 | 1.5 / 45000000.0 / 1 | P2@Y1 | PASS |
| GEN-038 | 3/3/0.5 | 3.0 / 4.5 | 4.5 / 325000000.0 / 5 | 4.5 / 325000000.0 / 5 | P1@Y2+P2@Y1+P3@Y2 | PASS |
| GEN-039 | 4/4/0.5 | 5.5 / 3.0 | 3.0 / 60000000.0 / 4 | 3.0 / 60000000.0 / 4 | P3@Y2+P4@Y2 | PASS |
| GEN-040 | 5/2/0.9 | 2.7 / 12.6 | 5.4 / 90000000.0 / 2 | 5.4 / 90000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-041 | 2/3/0.9 | 2.7 / 7.2 | 7.2 / 558000000.0 / 2 | 7.2 / 558000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-042 | 3/4/0.9 | 6.4 / 15.3 | 15.3 / 1143000000.0 / 3 | 15.3 / 1143000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-043 | 4/2/1.0 | 3.0 / 13.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P2@Y1 | PASS |
| GEN-044 | 5/3/1.0 | 9.0 / 20.0 | 19.0 / 540000000.0 / 5 | 19.0 / 540000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-045 | 2/4/1.0 | 6.0 / 17.0 | 16.0 / 760000000.0 / 2 | 16.0 / 760000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-046 | 3/2/0.5 | 1.5 / 3.0 | 3.0 / 300000000.0 / 1 | 3.0 / 300000000.0 / 1 | P2@Y1 | PASS |
| GEN-047 | 4/3/0.5 | 4.0 / 3.0 | 3.0 / 60000000.0 / 3 | 3.0 / 60000000.0 / 3 | P2@Y1+P3@Y2 | PASS |
| GEN-048 | 5/4/0.5 | 6.5 / 4.0 | 4.0 / 40000000.0 / 1 | 4.0 / 40000000.0 / 1 | P2@Y1 | PASS |
| GEN-049 | 2/2/0.9 | 2.7 / 6.3 | 5.4 / 162000000.0 / 1 | 5.4 / 162000000.0 / 1 | P2@Y1 | PASS |
| GEN-050 | 3/3/0.9 | 5.4 / 9.9 | 9.9 / 639000000.0 / 3 | 9.9 / 639000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-051 | 4/4/0.9 | 9.1 / 16.2 | 14.4 / 360000000.0 / 3 | 14.4 / 360000000.0 / 3 | P1@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-052 | 5/2/1.0 | 3.0 / 15.0 | 6.0 / 100000000.0 / 2 | 6.0 / 100000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-053 | 2/3/1.0 | 3.0 / 6.0 | 5.0 / 410000000.0 / 2 | 5.0 / 410000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-054 | 3/4/1.0 | 7.0 / 13.0 | 12.0 / 740000000.0 / 3 | 12.0 / 740000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-055 | 4/2/0.5 | 1.5 / 2.0 | 2.0 / 20000000.0 / 2 | 2.0 / 20000000.0 / 2 | P1@Y1+P4@Y1 | PASS |
| GEN-056 | 5/3/0.5 | 4.5 / 3.0 | 3.0 / 30000000.0 / 1 | 3.0 / 30000000.0 / 1 | P1@Y1 | PASS |
| GEN-057 | 2/4/0.5 | 3.5 / 6.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P1@Y1 | PASS |
| GEN-058 | 3/2/0.9 | 2.7 / 9.0 | 5.4 / 540000000.0 / 1 | 5.4 / 540000000.0 / 1 | P2@Y1 | PASS |
| GEN-059 | 4/3/0.9 | 7.2 / 15.3 | 15.3 / 1179000000.0 / 4 | 15.3 / 1179000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-060 | 5/4/0.9 | 10.9 / 29.7 | 29.7 / 2259000000.0 / 5 | 29.7 / 2259000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-061 | 2/2/1.0 | 3.0 / 8.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P2@Y1 | PASS |
| GEN-062 | 3/3/1.0 | 6.0 / 12.0 | 11.0 / 710000000.0 / 3 | 11.0 / 710000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-063 | 4/4/1.0 | 10.0 / 17.0 | 16.0 / 1000000000.0 / 4 | 16.0 / 1000000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-064 | 5/2/0.5 | 1.5 / 3.0 | 3.0 / 300000000.0 / 1 | 3.0 / 300000000.0 / 1 | P2@Y1 | PASS |
| GEN-065 | 2/3/0.5 | 1.5 / 1.5 | 1.5 / 15000000.0 / 1 | 1.5 / 15000000.0 / 1 | P2@Y1 | PASS |
| GEN-066 | 3/4/0.5 | 4.0 / 3.0 | 3.0 / 300000000.0 / 1 | 3.0 / 300000000.0 / 1 | P1@Y1 | PASS |
| GEN-067 | 4/2/0.9 | 2.7 / 9.9 | 5.4 / 270000000.0 / 5 | 5.4 / 270000000.0 / 5 | P1@Y2+P2@Y1+P3@Y2 | PASS |
| GEN-068 | 5/3/0.9 | 8.1 / 17.1 | 17.1 / 936000000.0 / 5 | 17.1 / 936000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-069 | 2/4/0.9 | 5.5 / 7.2 | 7.2 / 342000000.0 / 2 | 7.2 / 342000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-070 | 3/2/1.0 | 3.0 / 10.0 | 6.0 / 100000000.0 / 2 | 6.0 / 100000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-071 | 4/3/1.0 | 8.0 / 18.0 | 14.0 / 1220000000.0 / 3 | 14.0 / 1220000000.0 / 3 | P1@Y1+P2@Y1+P4@Y1 | PASS |
| GEN-072 | 5/4/1.0 | 12.0 / 34.0 | 33.0 / 2510000000.0 / 5 | 33.0 / 2510000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-073 | 2/2/0.5 | 1.5 / 3.0 | 3.0 / 90000000.0 / 1 | 3.0 / 90000000.0 / 1 | P2@Y1 | PASS |
| GEN-074 | 3/3/0.5 | 3.0 / 3.0 | 3.0 / 30000000.0 / 1 | 3.0 / 30000000.0 / 1 | P1@Y1 | PASS |
| GEN-075 | 4/4/0.5 | 5.5 / 6.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P1@Y1 | PASS |
| GEN-076 | 5/2/0.9 | 2.7 / 16.2 | 5.4 / 540000000.0 / 1 | 5.4 / 540000000.0 / 1 | P2@Y1 | PASS |
| GEN-077 | 2/3/0.9 | 2.7 / 4.5 | 4.5 / 207000000.0 / 2 | 4.5 / 207000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-078 | 3/4/0.9 | 6.4 / 11.7 | 11.7 / 396000000.0 / 3 | 11.7 / 396000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-079 | 4/2/1.0 | 3.0 / 13.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P2@Y1 | PASS |
| GEN-080 | 5/3/1.0 | 9.0 / 17.0 | 16.0 / 820000000.0 / 5 | 16.0 / 820000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-081 | 2/4/1.0 | 6.0 / 9.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P1@Y1 | PASS |
| GEN-082 | 3/2/0.5 | 1.5 / 2.0 | 2.0 / 20000000.0 / 1 | 2.0 / 20000000.0 / 1 | P3@Y1 | PASS |
| GEN-083 | 4/3/0.5 | 4.0 / 4.5 | 4.5 / 135000000.0 / 1 | 4.5 / 135000000.0 / 1 | P3@Y1 | PASS |
| GEN-084 | 5/4/0.5 | 6.5 / 3.0 | 3.0 / 50000000.0 / 5 | 3.0 / 50000000.0 / 5 | P2@Y1+P3@Y3+P5@Y1 | PASS |
| GEN-085 | 2/2/0.9 | 2.7 / 4.5 | 3.6 / 90000000.0 / 3 | 3.6 / 90000000.0 / 3 | P1@Y2+P2@Y1 | PASS |
| GEN-086 | 3/3/0.9 | 5.4 / 9.9 | 7.2 / 108000000.0 / 2 | 7.2 / 108000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-087 | 4/4/0.9 | 9.1 / 26.1 | 26.1 / 1017000000.0 / 4 | 26.1 / 1017000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-088 | 5/2/1.0 | 3.0 / 19.0 | 6.0 / 600000000.0 / 1 | 6.0 / 600000000.0 / 1 | P5@Y1 | PASS |
| GEN-089 | 2/3/1.0 | 3.0 / 9.0 | 8.0 / 620000000.0 / 2 | 8.0 / 620000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-090 | 3/4/1.0 | 7.0 / 18.0 | 17.0 / 1270000000.0 / 3 | 17.0 / 1270000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-091 | 4/2/0.5 | 1.5 / 3.0 | 3.0 / 90000000.0 / 1 | 3.0 / 90000000.0 / 1 | P2@Y1 | PASS |
| GEN-092 | 5/3/0.5 | 4.5 / 3.0 | 3.0 / 50000000.0 / 4 | 3.0 / 50000000.0 / 4 | P1@Y1+P2@Y2+P4@Y1 | PASS |
| GEN-093 | 2/4/0.5 | 3.5 / 4.0 | 4.0 / 400000000.0 / 1 | 4.0 / 400000000.0 / 1 | P2@Y1 | PASS |
| GEN-094 | 3/2/0.9 | 2.7 / 9.9 | 5.4 / 540000000.0 / 1 | 5.4 / 540000000.0 / 1 | P2@Y1 | PASS |
| GEN-095 | 4/3/0.9 | 7.2 / 11.7 | 11.7 / 549000000.0 / 4 | 11.7 / 549000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-096 | 5/4/0.9 | 10.9 / 18.0 | 14.4 / 1188000000.0 / 3 | 14.4 / 1188000000.0 / 3 | P1@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-097 | 2/2/1.0 | 3.0 / 6.0 | 4.0 / 100000000.0 / 3 | 4.0 / 100000000.0 / 3 | P1@Y2+P2@Y1 | PASS |
| GEN-098 | 3/3/1.0 | 6.0 / 15.0 | 14.0 / 970000000.0 / 3 | 14.0 / 970000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-099 | 4/4/1.0 | 10.0 / 19.0 | 18.0 / 600000000.0 / 4 | 18.0 / 600000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-100 | 5/2/0.5 | 1.5 / 2.0 | 2.0 / 20000000.0 / 1 | 2.0 / 20000000.0 / 1 | P3@Y1 | PASS |
| GEN-101 | 2/3/0.5 | 1.5 / 3.0 | 3.0 / 210000000.0 / 3 | 3.0 / 210000000.0 / 3 | P1@Y2+P2@Y1 | PASS |
| GEN-102 | 3/4/0.5 | 4.0 / 6.0 | 6.0 / 475000000.0 / 5 | 6.0 / 475000000.0 / 5 | P1@Y2+P2@Y2+P3@Y1 | PASS |
| GEN-103 | 4/2/0.9 | 2.7 / 10.8 | 5.4 / 162000000.0 / 1 | 5.4 / 162000000.0 / 1 | P2@Y1 | PASS |
| GEN-104 | 5/3/0.9 | 8.1 / 17.1 | 17.1 / 486000000.0 / 5 | 17.1 / 486000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-105 | 2/4/0.9 | 5.5 / 14.4 | 14.4 / 684000000.0 / 2 | 14.4 / 684000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-106 | 3/2/1.0 | 3.0 / 12.0 | 6.0 / 600000000.0 / 1 | 6.0 / 600000000.0 / 1 | P2@Y1 | PASS |
| GEN-107 | 4/3/1.0 | 8.0 / 14.0 | 13.0 / 610000000.0 / 4 | 13.0 / 610000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-108 | 5/4/1.0 | 12.0 / 25.0 | 24.0 / 820000000.0 / 5 | 24.0 / 820000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-109 | 2/2/0.5 | 1.5 / 3.0 | 3.0 / 90000000.0 / 1 | 3.0 / 90000000.0 / 1 | P2@Y1 | PASS |
| GEN-110 | 3/3/0.5 | 3.0 / 3.0 | 3.0 / 175000000.0 / 6 | 3.0 / 175000000.0 / 6 | P1@Y1+P2@Y3+P3@Y2 | PASS |
| GEN-111 | 4/4/0.5 | 5.5 / 3.0 | 3.0 / 90000000.0 / 1 | 3.0 / 90000000.0 / 1 | P1@Y1 | PASS |
| GEN-112 | 5/2/0.9 | 2.7 / 12.6 | 5.4 / 90000000.0 / 2 | 5.4 / 90000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-113 | 2/3/0.9 | 2.7 / 4.5 | 4.5 / 369000000.0 / 2 | 4.5 / 369000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-114 | 3/4/0.9 | 6.4 / 10.8 | 10.8 / 666000000.0 / 3 | 10.8 / 666000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-115 | 4/2/1.0 | 3.0 / 12.0 | 6.0 / 300000000.0 / 5 | 6.0 / 300000000.0 / 5 | P2@Y1+P3@Y2+P4@Y2 | PASS |
| GEN-116 | 5/3/1.0 | 9.0 / 20.0 | 16.0 / 240000000.0 / 4 | 16.0 / 240000000.0 / 4 | P1@Y1+P2@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-117 | 2/4/1.0 | 6.0 / 17.0 | 16.0 / 760000000.0 / 2 | 16.0 / 760000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-118 | 3/2/0.5 | 1.5 / 3.0 | 3.0 / 300000000.0 / 1 | 3.0 / 300000000.0 / 1 | P2@Y1 | PASS |
| GEN-119 | 4/3/0.5 | 4.0 / 3.0 | 3.0 / 150000000.0 / 6 | 3.0 / 150000000.0 / 6 | P2@Y2+P3@Y1+P4@Y3 | PASS |
| GEN-120 | 5/4/0.5 | 6.5 / 6.0 | 6.0 / 205000000.0 / 7 | 6.0 / 205000000.0 / 7 | P2@Y1+P3@Y1+P4@Y4+P5@Y1 | PASS |
| GEN-121 | 2/2/0.9 | 2.7 / 6.3 | 5.4 / 162000000.0 / 1 | 5.4 / 162000000.0 / 1 | P2@Y1 | PASS |
| GEN-122 | 3/3/0.9 | 5.4 / 9.9 | 9.9 / 639000000.0 / 3 | 9.9 / 639000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-123 | 4/4/0.9 | 9.1 / 14.4 | 14.4 / 900000000.0 / 4 | 14.4 / 900000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-124 | 5/2/1.0 | 3.0 / 19.0 | 6.0 / 600000000.0 / 1 | 6.0 / 600000000.0 / 1 | P5@Y1 | PASS |
| GEN-125 | 2/3/1.0 | 3.0 / 6.0 | 5.0 / 230000000.0 / 2 | 5.0 / 230000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-126 | 3/4/1.0 | 7.0 / 13.0 | 10.0 / 720000000.0 / 2 | 10.0 / 720000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-127 | 4/2/0.5 | 1.5 / 2.0 | 2.0 / 20000000.0 / 2 | 2.0 / 20000000.0 / 2 | P1@Y1+P4@Y1 | PASS |
| GEN-128 | 5/3/0.5 | 4.5 / 4.5 | 4.5 / 55000000.0 / 3 | 4.5 / 55000000.0 / 3 | P1@Y1+P2@Y1+P4@Y1 | PASS |
| GEN-129 | 2/4/0.5 | 3.5 / 3.0 | 3.0 / 90000000.0 / 1 | 3.0 / 90000000.0 / 1 | P1@Y1 | PASS |
| GEN-130 | 3/2/0.9 | 2.7 / 8.1 | 5.4 / 90000000.0 / 2 | 5.4 / 90000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-131 | 4/3/0.9 | 7.2 / 15.3 | 12.6 / 1098000000.0 / 3 | 12.6 / 1098000000.0 / 3 | P1@Y1+P2@Y1+P4@Y1 | PASS |
| GEN-132 | 5/4/0.9 | 10.9 / 29.7 | 29.7 / 2259000000.0 / 5 | 29.7 / 2259000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-133 | 2/2/1.0 | 3.0 / 9.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P2@Y1 | PASS |
| GEN-134 | 3/3/1.0 | 6.0 / 12.0 | 11.0 / 420000000.0 / 3 | 11.0 / 420000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-135 | 4/4/1.0 | 10.0 / 30.0 | 29.0 / 1130000000.0 / 4 | 29.0 / 1130000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-136 | 5/2/0.5 | 1.5 / 3.0 | 3.0 / 300000000.0 / 1 | 3.0 / 300000000.0 / 1 | P2@Y1 | PASS |
| GEN-137 | 2/3/0.5 | 1.5 / 1.5 | 1.5 / 15000000.0 / 1 | 1.5 / 15000000.0 / 1 | P2@Y1 | PASS |
| GEN-138 | 3/4/0.5 | 4.0 / 4.0 | 4.0 / 40000000.0 / 1 | 4.0 / 40000000.0 / 1 | P2@Y1 | PASS |
| GEN-139 | 4/2/0.9 | 2.7 / 10.8 | 5.4 / 162000000.0 / 1 | 5.4 / 162000000.0 / 1 | P2@Y1 | PASS |
| GEN-140 | 5/3/0.9 | 8.1 / 14.4 | 14.4 / 738000000.0 / 5 | 14.4 / 738000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-141 | 2/4/0.9 | 5.5 / 7.2 | 5.4 / 162000000.0 / 1 | 5.4 / 162000000.0 / 1 | P1@Y1 | PASS |
| GEN-142 | 3/2/1.0 | 3.0 / 10.0 | 6.0 / 100000000.0 / 2 | 6.0 / 100000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-143 | 4/3/1.0 | 8.0 / 19.0 | 18.0 / 1080000000.0 / 4 | 18.0 / 1080000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-144 | 5/4/1.0 | 12.0 / 21.0 | 20.0 / 1360000000.0 / 5 | 20.0 / 1360000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-145 | 2/2/0.5 | 1.5 / 1.5 | 1.5 / 45000000.0 / 1 | 1.5 / 45000000.0 / 1 | P2@Y1 | PASS |
| GEN-146 | 3/3/0.5 | 3.0 / 3.0 | 3.0 / 30000000.0 / 1 | 3.0 / 30000000.0 / 1 | P1@Y1 | PASS |
| GEN-147 | 4/4/0.5 | 5.5 / 6.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P1@Y1 | PASS |
| GEN-148 | 5/2/0.9 | 2.7 / 16.2 | 5.4 / 540000000.0 / 1 | 5.4 / 540000000.0 / 1 | P5@Y1 | PASS |
| GEN-149 | 2/3/0.9 | 2.7 / 7.2 | 7.2 / 558000000.0 / 2 | 7.2 / 558000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-150 | 3/4/0.9 | 6.4 / 15.3 | 15.3 / 1143000000.0 / 3 | 15.3 / 1143000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-151 | 4/2/1.0 | 3.0 / 13.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P2@Y1 | PASS |
| GEN-152 | 5/3/1.0 | 9.0 / 17.0 | 16.0 / 820000000.0 / 5 | 16.0 / 820000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-153 | 2/4/1.0 | 6.0 / 12.0 | 11.0 / 890000000.0 / 2 | 11.0 / 890000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-154 | 3/2/0.5 | 1.5 / 3.0 | 3.0 / 300000000.0 / 1 | 3.0 / 300000000.0 / 1 | P2@Y1 | PASS |
| GEN-155 | 4/3/0.5 | 4.0 / 3.0 | 3.0 / 60000000.0 / 3 | 3.0 / 60000000.0 / 3 | P2@Y1+P3@Y2 | PASS |
| GEN-156 | 5/4/0.5 | 6.5 / 3.0 | 3.0 / 300000000.0 / 1 | 3.0 / 300000000.0 / 1 | P1@Y1 | PASS |
| GEN-157 | 2/2/0.9 | 2.7 / 4.5 | 3.6 / 90000000.0 / 3 | 3.6 / 90000000.0 / 3 | P1@Y2+P2@Y1 | PASS |
| GEN-158 | 3/3/0.9 | 5.4 / 12.6 | 12.6 / 873000000.0 / 3 | 12.6 / 873000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-159 | 4/4/0.9 | 9.1 / 16.2 | 16.2 / 540000000.0 / 4 | 16.2 / 540000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-160 | 5/2/1.0 | 3.0 / 15.0 | 6.0 / 100000000.0 / 2 | 6.0 / 100000000.0 / 2 | P1@Y1+P3@Y1 | PASS |
| GEN-161 | 2/3/1.0 | 3.0 / 9.0 | 8.0 / 620000000.0 / 2 | 8.0 / 620000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-162 | 3/4/1.0 | 7.0 / 18.0 | 17.0 / 1270000000.0 / 3 | 17.0 / 1270000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-163 | 4/2/0.5 | 1.5 / 3.0 | 3.0 / 90000000.0 / 1 | 3.0 / 90000000.0 / 1 | P2@Y1 | PASS |
| GEN-164 | 5/3/0.5 | 4.5 / 3.0 | 3.0 / 30000000.0 / 1 | 3.0 / 30000000.0 / 1 | P1@Y1 | PASS |
| GEN-165 | 2/4/0.5 | 3.5 / 6.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P1@Y1 | PASS |
| GEN-166 | 3/2/0.9 | 2.7 / 9.9 | 5.4 / 540000000.0 / 1 | 5.4 / 540000000.0 / 1 | P2@Y1 | PASS |
| GEN-167 | 4/3/0.9 | 7.2 / 11.7 | 11.7 / 549000000.0 / 4 | 11.7 / 549000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-168 | 5/4/0.9 | 10.9 / 21.6 | 21.6 / 738000000.0 / 5 | 21.6 / 738000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-169 | 2/2/1.0 | 3.0 / 8.0 | 6.0 / 180000000.0 / 1 | 6.0 / 180000000.0 / 1 | P2@Y1 | PASS |
| GEN-170 | 3/3/1.0 | 6.0 / 12.0 | 11.0 / 710000000.0 / 3 | 11.0 / 710000000.0 / 3 | P1@Y1+P2@Y1+P3@Y1 | PASS |
| GEN-171 | 4/4/1.0 | 10.0 / 19.0 | 16.0 / 400000000.0 / 3 | 16.0 / 400000000.0 / 3 | P1@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-172 | 5/2/0.5 | 1.5 / 2.0 | 2.0 / 20000000.0 / 1 | 2.0 / 20000000.0 / 1 | P3@Y1 | PASS |
| GEN-173 | 2/3/0.5 | 1.5 / 2.0 | 2.0 / 200000000.0 / 1 | 2.0 / 200000000.0 / 1 | P1@Y1 | PASS |
| GEN-174 | 3/4/0.5 | 4.0 / 3.0 | 3.0 / 70000000.0 / 2 | 3.0 / 70000000.0 / 2 | P2@Y1+P3@Y1 | PASS |
| GEN-175 | 4/2/0.9 | 2.7 / 9.9 | 5.4 / 270000000.0 / 5 | 5.4 / 270000000.0 / 5 | P1@Y2+P2@Y1+P3@Y2 | PASS |
| GEN-176 | 5/3/0.9 | 8.1 / 17.1 | 14.4 / 216000000.0 / 4 | 14.4 / 216000000.0 / 4 | P1@Y1+P2@Y1+P4@Y1+P5@Y1 | PASS |
| GEN-177 | 2/4/0.9 | 5.5 / 14.4 | 14.4 / 684000000.0 / 2 | 14.4 / 684000000.0 / 2 | P1@Y1+P2@Y1 | PASS |
| GEN-178 | 3/2/1.0 | 3.0 / 11.0 | 6.0 / 600000000.0 / 1 | 6.0 / 600000000.0 / 1 | P2@Y1 | PASS |
| GEN-179 | 4/3/1.0 | 8.0 / 18.0 | 17.0 / 1310000000.0 / 4 | 17.0 / 1310000000.0 / 4 | P1@Y1+P2@Y1+P3@Y1+P4@Y1 | PASS |
| GEN-180 | 5/4/1.0 | 12.0 / 34.0 | 33.0 / 2510000000.0 / 5 | 33.0 / 2510000000.0 / 5 | P1@Y1+P2@Y1+P3@Y1+P4@Y1+P5@Y1 | PASS |

## Near-boundary capacity/storage matrix — все cases

| Case | Constraint note | Expected Q | Actual Q | Expected schedule | Actual schedule | Status |
| --- | --- | ---: | ---: | --- | --- | --- |
| BOUND-001 | pattern=('1', '2', '3'); rhs=5.999; gap_mt=0.001; constraint=capacity | 5 | 5 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-002 | pattern=('1', '2', '3'); rhs=5.999; gap_mt=0.001; constraint=storage | 5 | 5 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-003 | pattern=('1', '2', '3'); rhs=5.9995; gap_mt=0.0005; constraint=capacity | 5 | 4 | P2@Y1+P3@Y1 | P1@Y1+P3@Y1 | FAIL |
| BOUND-004 | pattern=('1', '2', '3'); rhs=5.9995; gap_mt=0.0005; constraint=storage | 5 | 4 | P2@Y1+P3@Y1 | P1@Y1+P3@Y1 | FAIL |
| BOUND-005 | pattern=('1', '2', '3'); rhs=5.9998; gap_mt=0.0002; constraint=capacity | 5 | 3 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-006 | pattern=('1', '2', '3'); rhs=5.9998; gap_mt=0.0002; constraint=storage | 5 | 3 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-007 | pattern=('1', '2', '3'); rhs=5.9999; gap_mt=0.0001; constraint=capacity | 5 | 3 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-008 | pattern=('1', '2', '3'); rhs=5.9999; gap_mt=0.0001; constraint=storage | 5 | 3 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-009 | pattern=('1', '2', '3'); rhs=5.999999; gap_mt=0.000001; constraint=capacity | 5 | 3 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-010 | pattern=('1', '2', '3'); rhs=5.999999; gap_mt=0.000001; constraint=storage | 5 | 3 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-011 | pattern=('1', '3', '4'); rhs=7.999; gap_mt=0.001; constraint=capacity | 7 | 7 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-012 | pattern=('1', '3', '4'); rhs=7.999; gap_mt=0.001; constraint=storage | 7 | 7 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-013 | pattern=('1', '3', '4'); rhs=7.9995; gap_mt=0.0005; constraint=capacity | 7 | 4 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-014 | pattern=('1', '3', '4'); rhs=7.9995; gap_mt=0.0005; constraint=storage | 7 | 4 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-015 | pattern=('1', '3', '4'); rhs=7.9998; gap_mt=0.0002; constraint=capacity | 7 | 4 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-016 | pattern=('1', '3', '4'); rhs=7.9998; gap_mt=0.0002; constraint=storage | 7 | 4 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-017 | pattern=('1', '3', '4'); rhs=7.9999; gap_mt=0.0001; constraint=capacity | 7 | 4 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-018 | pattern=('1', '3', '4'); rhs=7.9999; gap_mt=0.0001; constraint=storage | 7 | 4 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-019 | pattern=('1', '3', '4'); rhs=7.999999; gap_mt=0.000001; constraint=capacity | 7 | 4 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-020 | pattern=('1', '3', '4'); rhs=7.999999; gap_mt=0.000001; constraint=storage | 7 | 4 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-021 | pattern=('2', '3', '4'); rhs=8.999; gap_mt=0.001; constraint=capacity | 7 | 7 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-022 | pattern=('2', '3', '4'); rhs=8.999; gap_mt=0.001; constraint=storage | 7 | 7 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-023 | pattern=('2', '3', '4'); rhs=8.9995; gap_mt=0.0005; constraint=capacity | 7 | 5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-024 | pattern=('2', '3', '4'); rhs=8.9995; gap_mt=0.0005; constraint=storage | 7 | 5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-025 | pattern=('2', '3', '4'); rhs=8.9998; gap_mt=0.0002; constraint=capacity | 7 | 5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-026 | pattern=('2', '3', '4'); rhs=8.9998; gap_mt=0.0002; constraint=storage | 7 | 5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-027 | pattern=('2', '3', '4'); rhs=8.9999; gap_mt=0.0001; constraint=capacity | 7 | 5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-028 | pattern=('2', '3', '4'); rhs=8.9999; gap_mt=0.0001; constraint=storage | 7 | 5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-029 | pattern=('2', '3', '4'); rhs=8.999999; gap_mt=0.000001; constraint=capacity | 7 | 5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-030 | pattern=('2', '3', '4'); rhs=8.999999; gap_mt=0.000001; constraint=storage | 7 | 5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-031 | pattern=('0.5', '1', '1.5'); rhs=2.999; gap_mt=0.001; constraint=capacity | 2.5 | 2.5 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-032 | pattern=('0.5', '1', '1.5'); rhs=2.999; gap_mt=0.001; constraint=storage | 2.5 | 2.5 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-033 | pattern=('0.5', '1', '1.5'); rhs=2.9995; gap_mt=0.0005; constraint=capacity | 2.5 | 2.5 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-034 | pattern=('0.5', '1', '1.5'); rhs=2.9995; gap_mt=0.0005; constraint=storage | 2.5 | 2.5 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-035 | pattern=('0.5', '1', '1.5'); rhs=2.9998; gap_mt=0.0002; constraint=capacity | 2.5 | 2.0 | P2@Y1+P3@Y1 | P1@Y1+P3@Y1 | FAIL |
| BOUND-036 | pattern=('0.5', '1', '1.5'); rhs=2.9998; gap_mt=0.0002; constraint=storage | 2.5 | 2.0 | P2@Y1+P3@Y1 | P1@Y1+P3@Y1 | FAIL |
| BOUND-037 | pattern=('0.5', '1', '1.5'); rhs=2.9999; gap_mt=0.0001; constraint=capacity | 2.5 | 1.5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-038 | pattern=('0.5', '1', '1.5'); rhs=2.9999; gap_mt=0.0001; constraint=storage | 2.5 | 1.5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-039 | pattern=('0.5', '1', '1.5'); rhs=2.999999; gap_mt=0.000001; constraint=capacity | 2.5 | 1.5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-040 | pattern=('0.5', '1', '1.5'); rhs=2.999999; gap_mt=0.000001; constraint=storage | 2.5 | 1.5 | P2@Y1+P3@Y1 | P1@Y1+P2@Y1 | FAIL |
| BOUND-041 | pattern=('1', '1', '2'); rhs=3.999; gap_mt=0.001; constraint=capacity | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-042 | pattern=('1', '1', '2'); rhs=3.999; gap_mt=0.001; constraint=storage | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-043 | pattern=('1', '1', '2'); rhs=3.9995; gap_mt=0.0005; constraint=capacity | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-044 | pattern=('1', '1', '2'); rhs=3.9995; gap_mt=0.0005; constraint=storage | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-045 | pattern=('1', '1', '2'); rhs=3.9998; gap_mt=0.0002; constraint=capacity | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-046 | pattern=('1', '1', '2'); rhs=3.9998; gap_mt=0.0002; constraint=storage | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-047 | pattern=('1', '1', '2'); rhs=3.9999; gap_mt=0.0001; constraint=capacity | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-048 | pattern=('1', '1', '2'); rhs=3.9999; gap_mt=0.0001; constraint=storage | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-049 | pattern=('1', '1', '2'); rhs=3.999999; gap_mt=0.000001; constraint=capacity | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-050 | pattern=('1', '1', '2'); rhs=3.999999; gap_mt=0.000001; constraint=storage | 3 | 3 | P1@Y1+P3@Y1 | P1@Y1+P3@Y1 | PASS |
| BOUND-051 | pattern=('1', '2', '2'); rhs=4.999; gap_mt=0.001; constraint=capacity | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-052 | pattern=('1', '2', '2'); rhs=4.999; gap_mt=0.001; constraint=storage | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-053 | pattern=('1', '2', '2'); rhs=4.9995; gap_mt=0.0005; constraint=capacity | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-054 | pattern=('1', '2', '2'); rhs=4.9995; gap_mt=0.0005; constraint=storage | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-055 | pattern=('1', '2', '2'); rhs=4.9998; gap_mt=0.0002; constraint=capacity | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-056 | pattern=('1', '2', '2'); rhs=4.9998; gap_mt=0.0002; constraint=storage | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-057 | pattern=('1', '2', '2'); rhs=4.9999; gap_mt=0.0001; constraint=capacity | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-058 | pattern=('1', '2', '2'); rhs=4.9999; gap_mt=0.0001; constraint=storage | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-059 | pattern=('1', '2', '2'); rhs=4.999999; gap_mt=0.000001; constraint=capacity | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |
| BOUND-060 | pattern=('1', '2', '2'); rhs=4.999999; gap_mt=0.000001; constraint=storage | 4 | 4 | P2@Y1+P3@Y1 | P2@Y1+P3@Y1 | PASS |

## Contract checks

| ID | Actual | Status |
| --- | --- | --- |
| CONTRACT-001 | `ValueError: system_parameters.capture_efficiency must be >= 1e-09` | PASS |
| CONTRACT-002 | `['capture_cost_euro_per_t', 'co2_flow_mtpy', 'id', 'max_co2_mt', 'name', 'remaining_life_y']` | PASS |
| CONTRACT-003 | `global SystemParameters.capture_efficiency` | PASS |

## Input-order permutations

| ID | Base | Expected signature | Actual signature | Status |
| --- | --- | --- | --- | --- |
| CASE-002-PERM-1 | CASE-002 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-002-PERM-2 | CASE-002 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-002-PERM-3 | CASE-002 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-002-PERM-4 | CASE-002 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-002-PERM-5 | CASE-002 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-003-PERM-1 | CASE-003 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-003-PERM-2 | CASE-003 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-003-PERM-3 | CASE-003 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-003-PERM-4 | CASE-003 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-003-PERM-5 | CASE-003 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-004-PERM-1 | CASE-004 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-004-PERM-2 | CASE-004 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-004-PERM-3 | CASE-004 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-004-PERM-4 | CASE-004 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-004-PERM-5 | CASE-004 | `([[1, 1]], '1', '20000000', 1)` | `([[1, 1]], '1', '20000000', 1)` | PASS |
| CASE-005-PERM-1 | CASE-005 | `([[3, 1]], '3', '90000000', 1)` | `([[3, 1]], '3', '90000000', 1)` | PASS |
| CASE-005-PERM-2 | CASE-005 | `([[3, 1]], '3', '90000000', 1)` | `([[3, 1]], '3', '90000000', 1)` | PASS |
| CASE-005-PERM-3 | CASE-005 | `([[3, 1]], '3', '90000000', 1)` | `([[3, 1]], '3', '90000000', 1)` | PASS |
| CASE-005-PERM-4 | CASE-005 | `([[3, 1]], '3', '90000000', 1)` | `([[3, 1]], '3', '90000000', 1)` | PASS |
| CASE-005-PERM-5 | CASE-005 | `([[3, 1]], '3', '90000000', 1)` | `([[3, 1]], '3', '90000000', 1)` | PASS |
| CASE-006-PERM-1 | CASE-006 | `([[2, 1]], '1.000001', '30000030.000000', 1)` | `([[2, 1]], '1.000001', '30000030.000000', 1)` | PASS |
| CASE-006-PERM-2 | CASE-006 | `([[2, 1]], '1.000001', '30000030.000000', 1)` | `([[2, 1]], '1.000001', '30000030.000000', 1)` | PASS |
| CASE-006-PERM-3 | CASE-006 | `([[2, 1]], '1.000001', '30000030.000000', 1)` | `([[2, 1]], '1.000001', '30000030.000000', 1)` | PASS |
| CASE-006-PERM-4 | CASE-006 | `([[2, 1]], '1.000001', '30000030.000000', 1)` | `([[2, 1]], '1.000001', '30000030.000000', 1)` | PASS |
| CASE-006-PERM-5 | CASE-006 | `([[2, 1]], '1.000001', '30000030.000000', 1)` | `([[2, 1]], '1.000001', '30000030.000000', 1)` | PASS |
| CASE-007-PERM-1 | CASE-007 | `([[2, 1]], '0.000001001', '30.030000000', 1)` | `([[2, 1]], '0.000001001', '30.030000000', 1)` | PASS |
| CASE-007-PERM-2 | CASE-007 | `([[2, 1]], '0.000001001', '30.030000000', 1)` | `([[2, 1]], '0.000001001', '30.030000000', 1)` | PASS |
| CASE-007-PERM-3 | CASE-007 | `([[2, 1]], '0.000001001', '30.030000000', 1)` | `([[2, 1]], '0.000001001', '30.030000000', 1)` | PASS |
| CASE-007-PERM-4 | CASE-007 | `([[2, 1]], '0.000001001', '30.030000000', 1)` | `([[2, 1]], '0.000001001', '30.030000000', 1)` | PASS |
| CASE-007-PERM-5 | CASE-007 | `([[2, 1]], '0.000001001', '30.030000000', 1)` | `([[2, 1]], '0.000001001', '30.030000000', 1)` | PASS |
| CASE-008-PERM-1 | CASE-008 | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | PASS |
| CASE-008-PERM-2 | CASE-008 | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | PASS |
| CASE-008-PERM-3 | CASE-008 | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | PASS |
| CASE-008-PERM-4 | CASE-008 | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | PASS |
| CASE-008-PERM-5 | CASE-008 | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | `([[2, 1]], '1000.000001', '30000000030.000000', 1)` | PASS |
| CASE-009-PERM-1 | CASE-009 | `([[3, 1]], '1', '29999999.000000', 1)` | `([[3, 1]], '1', '29999999.000000', 1)` | PASS |
| CASE-009-PERM-2 | CASE-009 | `([[3, 1]], '1', '29999999.000000', 1)` | `([[3, 1]], '1', '29999999.000000', 1)` | PASS |
| CASE-009-PERM-3 | CASE-009 | `([[3, 1]], '1', '29999999.000000', 1)` | `([[3, 1]], '1', '29999999.000000', 1)` | PASS |
| CASE-009-PERM-4 | CASE-009 | `([[3, 1]], '1', '29999999.000000', 1)` | `([[3, 1]], '1', '29999999.000000', 1)` | PASS |
| CASE-009-PERM-5 | CASE-009 | `([[3, 1]], '1', '29999999.000000', 1)` | `([[3, 1]], '1', '29999999.000000', 1)` | PASS |
| CASE-011-PERM-1 | CASE-011 | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | PASS |
| CASE-011-PERM-2 | CASE-011 | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | PASS |
| CASE-011-PERM-3 | CASE-011 | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | PASS |
| CASE-011-PERM-4 | CASE-011 | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | PASS |
| CASE-011-PERM-5 | CASE-011 | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | `([[1, 1], [3, 2]], '2', '0.4000000', 3)` | PASS |
| CASE-012-PERM-1 | CASE-012 | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | PASS |
| CASE-012-PERM-2 | CASE-012 | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | PASS |
| CASE-012-PERM-3 | CASE-012 | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | PASS |
| CASE-012-PERM-4 | CASE-012 | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | PASS |
| CASE-012-PERM-5 | CASE-012 | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | `([[1, 1], [2, 1], [3, 1]], '6', '140000000', 3)` | PASS |

## Rename invariance

| ID | Names | Actual schedule | Status |
| --- | --- | --- | --- |
| RENAME-01 | `['ZZZ', 'AAA', 'MMM']` | `[[1, 1]]` | PASS |
| RENAME-02 | `['Завод 🏭', '工場', 'مصنع']` | `[[1, 1]]` | PASS |
| RENAME-03 | `['<script>A</script>', "'quoted'", 'line\nbreak']` | `[[1, 1]]` | PASS |

## Metamorphic properties

| ID | Relation | Base objective | Variant objective | Status |
| --- | --- | --- | --- | --- |
| META-GEN-001-CAP | capacity_up | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-001-STOR | storage_up | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-001-COST | cost_down | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-001-LIFE | lifetime_up | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-001-ADD | alternative_added | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-002-CAP | capacity_up | `['3.0', '175000000.0']` | `['3.0', '175000000.0']` | PASS |
| META-GEN-002-STOR | storage_up | `['3.0', '175000000.0']` | `['5.5', '355000000.0']` | PASS |
| META-GEN-002-COST | cost_down | `['3.0', '175000000.0']` | `['3.0', '100000000.0']` | PASS |
| META-GEN-002-LIFE | lifetime_up | `['3.0', '175000000.0']` | `['3.0', '175000000.0']` | PASS |
| META-GEN-002-ADD | alternative_added | `['3.0', '175000000.0']` | `['3.0', '70000000.0']` | PASS |
| META-GEN-003-CAP | capacity_up | `['4.0', '100000000.0']` | `['4.0', '100000000.0']` | PASS |
| META-GEN-003-STOR | storage_up | `['4.0', '100000000.0']` | `['8.0', '500000000.0']` | PASS |
| META-GEN-003-COST | cost_down | `['4.0', '100000000.0']` | `['4.0', '95000000.0']` | PASS |
| META-GEN-003-LIFE | lifetime_up | `['4.0', '100000000.0']` | `['4.0', '100000000.0']` | PASS |
| META-GEN-003-ADD | alternative_added | `['4.0', '100000000.0']` | `['4.0', '100000000.0']` | PASS |
| META-GEN-004-CAP | capacity_up | `['5.4', '540000000.0']` | `['11.7', '1107000000.0']` | PASS |
| META-GEN-004-STOR | storage_up | `['5.4', '540000000.0']` | `['5.4', '540000000.0']` | PASS |
| META-GEN-004-COST | cost_down | `['5.4', '540000000.0']` | `['5.4', '270000000.0']` | PASS |
| META-GEN-004-LIFE | lifetime_up | `['5.4', '540000000.0']` | `['5.4', '540000000.0']` | PASS |
| META-GEN-004-ADD | alternative_added | `['5.4', '540000000.0']` | `['5.4', '90000000.0']` | PASS |
| META-GEN-005-CAP | capacity_up | `['4.5', '207000000.0']` | `['4.5', '207000000.0']` | PASS |
| META-GEN-005-STOR | storage_up | `['4.5', '207000000.0']` | `['4.5', '207000000.0']` | PASS |
| META-GEN-005-COST | cost_down | `['4.5', '207000000.0']` | `['4.5', '117000000.0']` | PASS |
| META-GEN-005-LIFE | lifetime_up | `['4.5', '207000000.0']` | `['4.5', '207000000.0']` | PASS |
| META-GEN-005-ADD | alternative_added | `['4.5', '207000000.0']` | `['4.5', '81000000.0']` | PASS |
| META-GEN-006-CAP | capacity_up | `['9.0', '648000000.0']` | `['9.0', '648000000.0']` | PASS |
| META-GEN-006-STOR | storage_up | `['9.0', '648000000.0']` | `['9.0', '648000000.0']` | PASS |
| META-GEN-006-COST | cost_down | `['9.0', '648000000.0']` | `['9.0', '378000000.0']` | PASS |
| META-GEN-006-LIFE | lifetime_up | `['9.0', '648000000.0']` | `['10.8', '891000000.0']` | PASS |
| META-GEN-006-ADD | alternative_added | `['9.0', '648000000.0']` | `['10.8', '702000000.0']` | PASS |
| META-GEN-007-CAP | capacity_up | `['6.0', '300000000.0']` | `['11.0', '530000000.0']` | PASS |
| META-GEN-007-STOR | storage_up | `['6.0', '300000000.0']` | `['6.0', '300000000.0']` | PASS |
| META-GEN-007-COST | cost_down | `['6.0', '300000000.0']` | `['6.0', '255000000.0']` | PASS |
| META-GEN-007-LIFE | lifetime_up | `['6.0', '300000000.0']` | `['6.0', '180000000.0']` | PASS |
| META-GEN-007-ADD | alternative_added | `['6.0', '300000000.0']` | `['6.0', '100000000.0']` | PASS |
| META-GEN-008-CAP | capacity_up | `['19.0', '1040000000.0']` | `['19.0', '1040000000.0']` | PASS |
| META-GEN-008-STOR | storage_up | `['19.0', '1040000000.0']` | `['19.0', '1040000000.0']` | PASS |
| META-GEN-008-COST | cost_down | `['19.0', '1040000000.0']` | `['19.0', '1020000000.0']` | PASS |
| META-GEN-008-LIFE | lifetime_up | `['19.0', '1040000000.0']` | `['20.0', '1030000000.0']` | PASS |
| META-GEN-008-ADD | alternative_added | `['19.0', '1040000000.0']` | `['20.0', '1070000000.0']` | PASS |
| META-GEN-009-CAP | capacity_up | `['8.0', '380000000.0']` | `['8.0', '380000000.0']` | PASS |
| META-GEN-009-STOR | storage_up | `['8.0', '380000000.0']` | `['8.0', '380000000.0']` | PASS |
| META-GEN-009-COST | cost_down | `['8.0', '380000000.0']` | `['8.0', '290000000.0']` | PASS |
| META-GEN-009-LIFE | lifetime_up | `['8.0', '380000000.0']` | `['9.0', '270000000.0']` | PASS |
| META-GEN-009-ADD | alternative_added | `['8.0', '380000000.0']` | `['9.0', '410000000.0']` | PASS |
| META-GEN-010-CAP | capacity_up | `['2.0', '20000000.0']` | `['2.0', '20000000.0']` | PASS |
| META-GEN-010-STOR | storage_up | `['2.0', '20000000.0']` | `['3.0', '50000000.0']` | PASS |
| META-GEN-010-COST | cost_down | `['2.0', '20000000.0']` | `['2.0', '20000000.0']` | PASS |
| META-GEN-010-LIFE | lifetime_up | `['2.0', '20000000.0']` | `['2.0', '20000000.0']` | PASS |
| META-GEN-010-ADD | alternative_added | `['2.0', '20000000.0']` | `['2.0', '20000000.0']` | PASS |
| META-GEN-011-CAP | capacity_up | `['3.0', '210000000.0']` | `['3.0', '210000000.0']` | PASS |
| META-GEN-011-STOR | storage_up | `['3.0', '210000000.0']` | `['7.0', '610000000.0']` | PASS |
| META-GEN-011-COST | cost_down | `['3.0', '210000000.0']` | `['3.0', '110000000.0']` | PASS |
| META-GEN-011-LIFE | lifetime_up | `['3.0', '210000000.0']` | `['3.0', '210000000.0']` | PASS |
| META-GEN-011-ADD | alternative_added | `['3.0', '210000000.0']` | `['3.0', '210000000.0']` | PASS |
| META-GEN-012-CAP | capacity_up | `['6.0', '205000000.0']` | `['6.0', '205000000.0']` | PASS |
| META-GEN-012-STOR | storage_up | `['6.0', '205000000.0']` | `['13.0', '940000000.0']` | PASS |
| META-GEN-012-COST | cost_down | `['6.0', '205000000.0']` | `['6.0', '195000000.0']` | PASS |
| META-GEN-012-LIFE | lifetime_up | `['6.0', '205000000.0']` | `['6.0', '205000000.0']` | PASS |
| META-GEN-012-ADD | alternative_added | `['6.0', '205000000.0']` | `['6.0', '205000000.0']` | PASS |
| META-GEN-013-CAP | capacity_up | `['5.4', '162000000.0']` | `['7.2', '180000000.0']` | PASS |
| META-GEN-013-STOR | storage_up | `['5.4', '162000000.0']` | `['5.4', '162000000.0']` | PASS |
| META-GEN-013-COST | cost_down | `['5.4', '162000000.0']` | `['5.4', '81000000.0']` | PASS |
| META-GEN-013-LIFE | lifetime_up | `['5.4', '162000000.0']` | `['5.4', '162000000.0']` | PASS |
| META-GEN-013-ADD | alternative_added | `['5.4', '162000000.0']` | `['5.4', '162000000.0']` | PASS |
| META-GEN-014-CAP | capacity_up | `['9.9', '378000000.0']` | `['9.9', '378000000.0']` | PASS |
| META-GEN-014-STOR | storage_up | `['9.9', '378000000.0']` | `['9.9', '378000000.0']` | PASS |
| META-GEN-014-COST | cost_down | `['9.9', '378000000.0']` | `['9.9', '351000000.0']` | PASS |
| META-GEN-014-LIFE | lifetime_up | `['9.9', '378000000.0']` | `['9.9', '378000000.0']` | PASS |
| META-GEN-014-ADD | alternative_added | `['9.9', '378000000.0']` | `['9.9', '378000000.0']` | PASS |
| META-GEN-015-CAP | capacity_up | `['26.1', '1017000000.0']` | `['26.1', '1017000000.0']` | PASS |
| META-GEN-015-STOR | storage_up | `['26.1', '1017000000.0']` | `['26.1', '1017000000.0']` | PASS |
| META-GEN-015-COST | cost_down | `['26.1', '1017000000.0']` | `['26.1', '855000000.0']` | PASS |
| META-GEN-015-LIFE | lifetime_up | `['26.1', '1017000000.0']` | `['26.1', '1017000000.0']` | PASS |
| META-GEN-015-ADD | alternative_added | `['26.1', '1017000000.0']` | `['26.1', '891000000.0']` | PASS |
| META-GEN-016-CAP | capacity_up | `['6.0', '600000000.0']` | `['12.0', '1200000000.0']` | PASS |
| META-GEN-016-STOR | storage_up | `['6.0', '600000000.0']` | `['6.0', '600000000.0']` | PASS |
| META-GEN-016-COST | cost_down | `['6.0', '600000000.0']` | `['6.0', '300000000.0']` | PASS |
| META-GEN-016-LIFE | lifetime_up | `['6.0', '600000000.0']` | `['6.0', '600000000.0']` | PASS |
| META-GEN-016-ADD | alternative_added | `['6.0', '600000000.0']` | `['6.0', '100000000.0']` | PASS |
| META-GEN-017-CAP | capacity_up | `['5.0', '230000000.0']` | `['5.0', '230000000.0']` | PASS |
| META-GEN-017-STOR | storage_up | `['5.0', '230000000.0']` | `['5.0', '230000000.0']` | PASS |
| META-GEN-017-COST | cost_down | `['5.0', '230000000.0']` | `['5.0', '215000000.0']` | PASS |
| META-GEN-017-LIFE | lifetime_up | `['5.0', '230000000.0']` | `['5.0', '230000000.0']` | PASS |
| META-GEN-017-ADD | alternative_added | `['5.0', '230000000.0']` | `['6.0', '260000000.0']` | PASS |
| META-GEN-018-CAP | capacity_up | `['13.0', '440000000.0']` | `['13.0', '440000000.0']` | PASS |
| META-GEN-018-STOR | storage_up | `['13.0', '440000000.0']` | `['13.0', '440000000.0']` | PASS |
| META-GEN-018-COST | cost_down | `['13.0', '440000000.0']` | `['13.0', '410000000.0']` | PASS |
| META-GEN-018-LIFE | lifetime_up | `['13.0', '440000000.0']` | `['14.0', '470000000.0']` | PASS |
| META-GEN-018-ADD | alternative_added | `['13.0', '440000000.0']` | `['14.0', '470000000.0']` | PASS |
| META-GEN-019-CAP | capacity_up | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-019-STOR | storage_up | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-019-COST | cost_down | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-019-LIFE | lifetime_up | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-019-ADD | alternative_added | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-020-CAP | capacity_up | `['3.0', '50000000.0']` | `['3.0', '50000000.0']` | PASS |
| META-GEN-020-STOR | storage_up | `['3.0', '50000000.0']` | `['7.0', '380000000.0']` | PASS |
| META-GEN-020-COST | cost_down | `['3.0', '50000000.0']` | `['3.0', '35000000.0']` | PASS |
| META-GEN-020-LIFE | lifetime_up | `['3.0', '50000000.0']` | `['3.0', '50000000.0']` | PASS |
| META-GEN-020-ADD | alternative_added | `['3.0', '50000000.0']` | `['3.0', '50000000.0']` | PASS |
| META-GEN-021-CAP | capacity_up | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-021-STOR | storage_up | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-021-COST | cost_down | `['3.0', '90000000.0']` | `['3.0', '45000000.0']` | PASS |
| META-GEN-021-LIFE | lifetime_up | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-021-ADD | alternative_added | `['3.0', '90000000.0']` | `['3.0', '90000000.0']` | PASS |
| META-GEN-022-CAP | capacity_up | `['5.4', '90000000.0']` | `['8.1', '360000000.0']` | PASS |
| META-GEN-022-STOR | storage_up | `['5.4', '90000000.0']` | `['5.4', '90000000.0']` | PASS |
| META-GEN-022-COST | cost_down | `['5.4', '90000000.0']` | `['5.4', '72000000.0']` | PASS |
| META-GEN-022-LIFE | lifetime_up | `['5.4', '90000000.0']` | `['5.4', '90000000.0']` | PASS |
| META-GEN-022-ADD | alternative_added | `['5.4', '90000000.0']` | `['5.4', '90000000.0']` | PASS |
| META-GEN-023-CAP | capacity_up | `['16.2', '972000000.0']` | `['16.2', '972000000.0']` | PASS |
| META-GEN-023-STOR | storage_up | `['16.2', '972000000.0']` | `['16.2', '972000000.0']` | PASS |
| META-GEN-023-COST | cost_down | `['16.2', '972000000.0']` | `['16.2', '792000000.0']` | PASS |
| META-GEN-023-LIFE | lifetime_up | `['16.2', '972000000.0']` | `['16.2', '972000000.0']` | PASS |
| META-GEN-023-ADD | alternative_added | `['16.2', '972000000.0']` | `['16.2', '846000000.0']` | PASS |
| META-GEN-024-CAP | capacity_up | `['18.0', '1224000000.0']` | `['18.0', '1224000000.0']` | PASS |
| META-GEN-024-STOR | storage_up | `['18.0', '1224000000.0']` | `['18.0', '1224000000.0']` | PASS |
| META-GEN-024-COST | cost_down | `['18.0', '1224000000.0']` | `['18.0', '1215000000.0']` | PASS |
| META-GEN-024-LIFE | lifetime_up | `['18.0', '1224000000.0']` | `['18.0', '1188000000.0']` | PASS |
| META-GEN-024-ADD | alternative_added | `['18.0', '1224000000.0']` | `['18.0', '1224000000.0']` | PASS |
| META-START-WINDOW | expand_start_window | `N/A` | `The current Plant schema has no earliest/latest start fields.` | NOT_APPLICABLE |

## Итоговое заключение

Большинство логических ветвей модели — strict lexicographic priority, exact monetary ordering, lifetime/minimum duration, temporal packing, tie-breaker, row/name invariance и metamorphic monotonicity — совпали с независимым oracle. Однако критерий успеха задания не выполнен: валидная near-boundary capacity/storage область содержит воспроизводимые случаи, где Stage 1 помечает существенно suboptimal schedule как `optimal`.

До исправления и повторного прогона `CCS-COMB-001` математический optimum CCS Hub нельзя считать надёжным для всех поддерживаемых входов.

## Финальное дополнение после remediation rounds — 2026-09-23

Историческое заключение выше относится к исходной реализации. Дефекты `CCS-COMB-001` — `CCS-COMB-007` прошли отдельные циклы исправления и независимого re-audit.

Последний открытый дефект `CCS-COMB-007` закрыт: exact Decimal enumeration проверяет общий deadline batch-ами по 64 schedule, оба ранних пути storage/capacity не обходят проверку, а незавершённое доказательство не публикуется как `optimal`.

Итоговая независимая регрессия: project `57/57`, combinatorial oracle `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`, targeted CCS-COMB-007 `10/10`, brute-force `30/30`, exact-Decimal cost oracle `40/40`. Article result: `334.53 Mt`, `EUR 20,910,915,000`, `optimal`.

Актуальное заключение: `ACCEPTED` для комбинаторной проверки математической модели. Полные доказательства и ограничения приведены в `docs/audit/RE_AUDIT_REPORT_CCS_COMB_007.md`.
