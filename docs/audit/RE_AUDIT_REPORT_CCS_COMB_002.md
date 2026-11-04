# CCS Hub — independent re-audit of CCS-COMB-002

Дата: 2026-09-22  
Scope: исправление физически недопустимых CBC-incumbent через exact `Decimal` verification и cover cuts.  
Production-код в ходе re-audit не изменялся.

## Итог

**REJECTED — обнаружен новый HIGH-дефект `CCS-COMB-003`.**

Исходный `CCS-COMB-002` исправлен по заявленному механизму: оба неизменённых counterexample (annual capacity и cumulative storage) теперь находят физически допустимый optimum, а не завершаются `numerical_error`. Exact physical verification, cover cut и повторное решение работают; общий deadline не позволяет недопустимому incumbent получить статус `optimal`.

Однако независимый двухпредприятийный case выявил соседнюю численную границу. Stage 1 правильно доказывает уникальный maximum capture, но Stage 2 принимает более дешёвый schedule с меньшим capture, потому что потеря после constraint scaling меньше `CBC primalTolerance`. Exact post-check не выдаёт ложный `optimal`, но возвращает `numerical_error` вместо существующего допустимого optimum.

Итого:

- узкое исправление `CCS-COMB-002`: **VERIFIED / PASS**;
- полная математическая надёжность актуальной numerical policy: **не подтверждена**;
- итог re-audit: **REJECTED — CCS-COMB-003 HIGH**.

## Независимые результаты

| Проверка | Результат |
| --- | --- |
| Fresh isolated install from `requirements.txt` | PASS; Python `3.12.14` |
| `pip check` | PASS |
| Project suite | `53/53 PASS` |
| Исходный `CCS-COMB-002` capacity/storage reproducer | `2 PASS / 0 FAIL` |
| Повторяемость исходного reproducer | capacity `3/3 PASS`; storage `3/3 PASS` |
| Exact physical recovery diagnostics | PASS; по одному cover cut, итог `optimal` |
| Deadline после первого invalid incumbent | PASS; `no_solution`, без ложного `optimal` и без нового CBC-вызова |
| Неизменённый combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest harness | `11/11 PASS` |
| Adversarial harness | `7/7 PASS`; встроенный brute-force `30/30 PASS` |
| Exact-Decimal oracle | `40/40 PASS` |
| Overall deadline/status harness | PASS |
| Article `cases/case_2.xlsx` | PASS: `optimal`, `334.53 Mt`, `EUR 20,910,915,000` |
| Новый Stage 1→2 capacity case | **FAIL**; `numerical_error` |
| Новый Stage 1→2 storage mirror | **FAIL**; `numerical_error` |
| Повторяемость нового case | capacity `3/3 FAIL`; storage `3/3 FAIL` |

Единственная runtime warning — недетерминированная identity математически симметричного optimum; objective корректен и документированного ID-priority нет.

## Проверка заявленного исправления CCS-COMB-002

### Фактическое поведение

Неизменённый independent reproducer с потоками `50,000/50,001 Mt/y` и превышением парного решения на `1e-8 Mt` выполнен для annual capacity и cumulative storage.

В обоих вариантах:

- CBC сначала возвращает физически недопустимый cover;
- exact `Decimal` post-check обнаруживает превышение;
- добавляется один математически допустимый cover constraint;
- та же стадия решается повторно;
- выбирается P2, capture `50,001 Mt`, status `optimal`;
- diagnostics: `physical_cover_cuts=1`, `solver_calls=4`.

### Deadline branch

В отдельном deterministic test deadline исчерпывался после первого недопустимого CBC candidate. Новый solve не запускался, solution не публиковался, status был `no_solution`, `deadline_exhausted=true`. Следовательно, исходное требование «invalid candidate не может стать optimal» подтверждено.

## CCS-COMB-003 — Stage 2 может потерять доказанный Stage 1 capture

**Severity:** HIGH  
**Категория:** MODEL / NUMERICAL / SOLVER / STAGE 1→2 / CAPACITY / STORAGE  
**Файл и место:** `optimizer.py`: exact Stage 1 target и его scaling (lines 913–917), Stage 2 target constraint (line 1099), exact capture post-check (lines 1205–1218); CBC tolerance (line 611).

### Описание

При больших, но допустимых flows два предприятия различаются на `2e-8 Mt = 0.02 t`. Capacity или storage позволяют выбрать только одно. Более крупное предприятие дороже, поэтому ошибка в сохранении Stage 1 target немедленно проявляется в Stage 2: CBC выбирает более дешёвое, но математически худшее по CO₂ предприятие.

Exact post-check правильно обнаруживает потерю CO₂. Однако physical cover recovery не применяется: более дешёвый schedule сам по себе физически допустим и нарушает только лексикографический `Stage1CapturedTarget`. В результате валидная задача с единственным optimum остаётся без результата.

### Минимальный input

- horizon: `1`;
- minimum connection time: `1`;
- efficiency: `1.0`;
- P1 `Cheap`: `50,000 Mt/y`, `10 EUR/t`, lifetime `1`;
- P2 `SlightlyHigher`: `50,000.00000002 Mt/y`, `20 EUR/t`, lifetime `1`;
- capacity variant: capacity `100,000.00000001 Mt/y`, storage `100,000,000 Mt`;
- storage variant: capacity `1,000,000 Mt/y`, storage `100,000.00000001 Mt`.

Все значения проходят актуальную production validation.

### Независимое ручное доказательство

| Selected | Capture, Mt | Cost, EUR | Feasible |
| --- | ---: | ---: | --- |
| none | 0 | 0 | yes |
| P1 | 50,000 | 500,000,000,000 | yes |
| P2 | 50,000.00000002 | 1,000,000,000,000.4 | yes |
| P1+P2 | 100,000.00000002 | 1,500,000,000,000.4 | no; limit exceeded by `1e-8 Mt` |

Stage 1 имеет единственный optimum P2: его capture больше P1 на `2e-8 Mt`. Поэтому Stage 2 не имеет права выбирать P1, даже несмотря на меньшую стоимость.

### Expected

- status: `optimal`;
- selected: P2;
- Stage 1 capture: `50,000.00000002 Mt`;
- Stage 2 minimum cost при этом capture: `EUR 1,000,000,000,000.4`.

### Actual

Одинаково для capacity и storage variants:

- Stage 1 optimum: `50,000.00000002 Mt`;
- Stage 2 candidate: P1, `50,000 Mt`;
- status: `numerical_error`;
- returned solution: отсутствует;
- `co2_constraint_scale=10`;
- `physical_cover_cuts=0`;
- `solver_calls=2`;
- message: `Stage 2 failed the post-solve capture invariant: 50000 Mt < 50000 Mt`.

Сообщение округляет разные значения одинаково и потому не показывает пользователю фактическую потерю `2e-8 Mt`.

### Причина

Stage 1 optimum сначала вычисляется точно через `Decimal`, но Stage 2 target задаётся CBC как float-row, умноженная на общий physical `co2_constraint_scale`.

В counterexample:

`2e-8 Mt × 10 = 2e-7 solver units < primalTolerance 1e-6`.

CBC поэтому считает P1 допустимым для `captured2 >= stage1_optimum_scaled`. Production post-check использует более строгую политику:

`max(1e-9, 50000 × 1e-13) = 5e-9 Mt`.

Потеря `2e-8 Mt` больше `5e-9 Mt`, поэтому post-check обоснованно отклоняет candidate. Recovery loop существует только для физических capacity/storage violations и не восстанавливает schedule после нарушения exact Stage 1 target.

### Как воспроизвести

```powershell
python audit_evidence\ccs_comb_002_reaudit_checks.py
```

Ожидаемый exit code текущей версии: `1`; summary: `0 PASS / 2 FAIL`.

### Предлагаемое исправление

- Не ослаблять `_co2_tolerance`, не расширять physical RHS и не принимать потерю Stage 1 objective как стоимость численного допуска.
- Представлять `Stage1CapturedTarget` в exact integer/Decimal-derived масштабе, который различает все поддерживаемые capture coefficients, либо добавить отдельный доказанно корректный recovery loop для lexicographic target violations.
- Для candidate с exact capture ниже target допустим valid recovery cut, требующий выбрать хотя бы одну ранее не выбранную decision variable: при положительных capture coefficients candidate и все его subsets также ниже target. Реализация должна учитывать mutually exclusive starts, exact post-check и общий deadline.
- Применить ту же гарантию к conditioning pass и Stage 3, где повторно используется Stage 1 target.
- Улучшить diagnostic formatting: выводить exact/достаточно точные значения и фактическую разницу.
- Добавить regression matrix не только `physical limit magnitude × excess`, но и `alternative objective magnitude × Stage 1 difference × cost conflict` для Stage 1→2 и Stage 2→3.

## Почему существующие тесты не обнаружили проблему

Новые regressions `CCS-COMB-002` варьируют magnitude и малое превышение physical RHS. Они проверяют exact capacity/storage recovery, но не создают конфликт, где два физически допустимых schedules отличаются на малую величину Stage 1 objective и более слабый schedule дешевле. Широкий 474-case oracle в основном использует малые целые коэффициенты и также не попадает в эту scale×objective-difference границу.

## Article reproducibility

`cases/case_2.xlsx` независимо пересчитан через CLI в fresh environment:

- exit code `0`;
- status `optimal`;
- captured/storage used `334.53 Mt`;
- cost `EUR 20,910,915,000`;
- выбранный schedule совпадает с developer report.

`ARTICLE REPRODUCIBILITY: PASS — NO OBSERVED NUMERICAL DRIFT`.

Article-case не находится около выявленной Stage 1 target boundary и не опровергает `CCS-COMB-003`.

## Заключение

- BLOCKER: `0`
- HIGH: `1`
- MEDIUM: `0`
- LOW: `0`
- INFO: `0`

**Финальный статус: REJECTED — CCS-COMB-003 HIGH.**

Исправление исходного `CCS-COMB-002` независимо подтверждено, но overall acceptance заблокирован новым минимальным counterexample. Production-код не изменён.
