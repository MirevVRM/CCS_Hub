# CCS Hub — independent re-audit of CCS-COMB-003

Дата: 2026-09-22  
Scope: exact-Decimal verification и recovery cuts для сохранения Stage 1 target в conditioning, Stage 2 и Stage 3.  
Production-код в ходе re-audit не изменялся.

## Итог

**REJECTED — обнаружен новый HIGH-дефект `CCS-COMB-004`.**

Исправление исходного `CCS-COMB-003` независимо подтверждено на его неизменённых capacity/storage counterexamples: более дешёвый deficient schedule с потерей `2e-8 Mt` исключается, обе стадии восстановления завершаются правильным `optimal`, а общий deadline не позволяет ошибочно заявить доказанный optimum.

Однако проверка соседней границы показала, что exact `Decimal` comparison остаётся tolerance-based. При Stage 1 advantage `4e-9 Mt` и target около `50,000 Mt` относительный допуск равен примерно `5e-9 Mt`. Поэтому Stage 2 принимает более дешёвый schedule с меньшим CO₂, recovery cut не добавляется, а приложение сообщает: `All three lexicographic stages were proven optimal.`

Итого:

- узкое исправление `CCS-COMB-003`: **VERIFIED / PASS**;
- строгий приоритет Stage 1 для всего принимаемого input domain: **FAIL**;
- итог re-audit: **REJECTED — CCS-COMB-004 HIGH**.

## Независимые результаты

| Проверка | Результат |
| --- | --- |
| Fresh isolated install from `requirements.txt` | PASS; Python `3.12.14` |
| `pip check` | PASS |
| `compileall` | PASS |
| Project suite | `55/55 PASS` |
| Неизменённый `CCS-COMB-003` capacity/storage harness | `2 PASS / 0 FAIL` |
| Повторяемость исходного `CCS-COMB-003` harness | `3/3 PASS` для обоих variants |
| Предыдущий `CCS-COMB-002` harness | `2 PASS / 0 FAIL` |
| Независимый lexicographic-recovery deadline probe | PASS; `feasible_not_proven_optimal`, 2 calls, 1 target cut, deadline exhausted |
| Неизменённый combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest harness | `11/11 PASS` |
| Adversarial harness | `7/7 PASS`; встроенный brute-force `30/30 PASS` |
| Exact-Decimal oracle | `40/40 PASS` |
| Overall deadline/status harness | PASS |
| Real `200×50` timeout integration | PASS; `no_solution`, без ложного `optimal` |
| Article `cases/case_2.xlsx` | PASS: `optimal`, `334.53 Mt`, `EUR 20,910,915,000` |
| Новый strict-priority capacity case | **FAIL**; математически suboptimal результат помечен `optimal` |
| Новый strict-priority storage mirror | **FAIL**; математически suboptimal результат помечен `optimal` |
| Повторяемость нового case | capacity `3/3 FAIL`; storage `3/3 FAIL` |

Единственная runtime warning относится к identity математически симметричного optimum; objective при этом корректен и документированного ID-priority нет.

## Проверка заявленного исправления CCS-COMB-003

### Исходный counterexample

Неизменённый independent harness использует horizon `1`, flows `50,000` и `50,000.00000002 Mt/y`, costs `10/20 EUR/t` и физический limit `100,000.00000001 Mt` или Mt/y.

Для annual capacity и cumulative storage:

- expected и actual: P2;
- capture: `50,000.00000002 Mt`;
- status: `optimal`;
- повторяемость: `3/3 PASS`;
- прежние independent harness/counterexample/report сохранили SHA-256.

### Recovery и deadline

В deterministic independent probe clock исчерпывался сразу после первого deficient Stage 2 candidate. Результат:

- status `feasible_not_proven_optimal`;
- возвращён проверенный Stage 1 schedule P2;
- `solver_calls=2`;
- `lexicographic_target_cuts=1`;
- `solver_deadline_exhausted=true`;
- новый CBC-вызов после deadline не выполнялся;
- ложного `optimal` нет.

Следовательно, заявленный механизм recovery и общий deadline работают для shortfall, который код классифицирует как нарушение target.

## CCS-COMB-004 — tolerance разрешает Stage 2 уменьшить доказанный Stage 1 objective

**Severity:** HIGH  
**Категория:** MODEL / NUMERICAL / SOLVER / LEXICOGRAPHIC PRIORITY  
**Файл и место:** `optimizer.py`: CO₂ tolerance policy (lines 40–41, 152–156), `_capture_target_is_preserved` (line 651), target violation decision (lines 817–826), Stage 2 post-check (lines 1315–1320).

### Описание

Два предприятия отличаются по capture на `4e-9 Mt = 0.004 t`. Более крупное предприятие вдвое дороже. Capacity или storage позволяют выбрать только одно.

Stage 1 diagnostics фиксирует правильный unique optimum `50,000.000000004 Mt`. Stage 2 затем выбирает более дешёвое предприятие с `50,000 Mt`. Поскольку shortfall меньше scale-dependent tolerance, exact target recovery не запускается. Stage 3 сохраняет более дешёвое решение, а итоговый status остаётся `optimal`.

Все входные значения принимаются production validation. Разница `4e-9 Mt` в четыре раза больше `MIN_MODEL_VALUE=1e-9 Mt`; никакой input quantum или округление, которое делало бы эти значения эквивалентными, пользователю не объявлены.

### Минимальный input

- horizon: `1`;
- minimum connection time: `1`;
- efficiency: `1.0`;
- P1 `SlightlyHigher`: `50,000.000000004 Mt/y`, `20 EUR/t`, lifetime `1`;
- P2 `Cheap`: `50,000 Mt/y`, `10 EUR/t`, lifetime `1`;
- capacity variant: capacity `100,000.000000002 Mt/y`, storage `100,000,000 Mt`;
- storage variant: capacity `1,000,000 Mt/y`, storage `100,000.000000002 Mt`.

### Независимое ручное доказательство

| Selected | Capture, Mt | Cost, EUR | Feasible |
| --- | ---: | ---: | --- |
| none | 0 | 0 | yes |
| P1 | 50,000.000000004 | 1,000,000,000,000.08 | yes |
| P2 | 50,000 | 500,000,000,000 | yes |
| P1+P2 | 100,000.000000004 | 1,500,000,000,000.08 | no; limit exceeded by `2e-9 Mt` |

Stage 1 имеет единственный математический optimum P1. Lexicographic Stage 2 не имеет права обменивать `0.004 t` capture на экономию стоимости, какой бы большой эта экономия ни была.

### Expected

- status: `optimal`;
- selected: P1;
- total capture: `50,000.000000004 Mt`;
- total cost: `EUR 1,000,000,000,000.08`.

### Actual

Одинаково для capacity и storage variants:

- status: `optimal`;
- Stage 1 optimum: `50,000.000000004 Mt`;
- selected: P2;
- final capture: `50,000 Mt`;
- final cost: `EUR 500,000,000,000`;
- reported CO₂ tolerance: `5.0000000000004005e-9 Mt`;
- `physical_cover_cuts=1`;
- `lexicographic_target_cuts=0`;
- `solver_calls=4`;
- message: `All three lexicographic stages were proven optimal.`

Оба variants дали тот же mathematically suboptimal `optimal` во всех `3/3` повторениях.

### Причина

`_co2_tolerance_decimal` вычисляет:

`max(1e-9, abs(Stage1 target) × 1e-13)`.

Для target `50,000.000000004 Mt` tolerance равен примерно `5e-9 Mt`. Shortfall более дешёвого P2 равен `4e-9 Mt`, поэтому:

- `_capture_target_is_preserved` возвращает `True`;
- `run_solver` считает `target_violated=False`;
- recovery cut не добавляется;
- Stage 2 post-check также принимает shortfall;
- Stage 3 и финальный status объявляются proven optimal.

Таким образом, `Decimal` используется точно, но бизнес-сравнение остаётся нестрогим. Это противоречит заявленному лексикографическому приоритету и исходному требованию, что Stage 2 не может уменьшить Stage 1 captured CO₂ из-за допуска.

### Как воспроизвести

```powershell
python audit_evidence\ccs_comb_003_reaudit_checks.py
```

Ожидаемый exit code текущей версии: `1`; summary: `1 PASS / 2 FAIL`. PASS относится к deadline semantics; оба mathematical variants падают.

### Предлагаемое исправление

- Сначала явно определить contract: либо каждый различимый и валидируемый input считается математически значимым, либо CO₂ должен иметь документированный quantum и нормализоваться/отклоняться на входе.
- Для строгого contract не использовать relative/absolute tolerance как разрешение ухудшить Stage 1 objective. Exact `Decimal` shortfall `> 0` должен запускать recovery.
- Гарантировать exact Stage 1 optimum, а не только exact сохранение уже найденного target: применить Decimal-derived integer/digitwise representation capture objective либо другую доказуемую exact scheme. Простое уменьшение CBC tolerance не даёт общей гарантии.
- Если ввод квантуется, применить одинаковую единицу в validation, optimizer, UI, exports и oracle; значения между квантами не должны молча приниматься как разные, а затем считаться эквивалентными.
- Добавить regressions вокруг обеих tolerance branches: advantages `1e-9…2e-8 Mt`, magnitudes около relative-tolerance crossover, перестановки IDs/строк и большой cost conflict.

## Почему существующие тесты не обнаружили проблему

Новая developer matrix начинается с advantage `2e-8 Mt`. При magnitude `50,000 Mt` это больше `5e-9 Mt` tolerance, поэтому recovery запускается. Она не проверяет положительные mathematically significant differences внутри текущего tolerance window.

Старый 474-case oracle и 40-case exact-cost oracle используют существенно более крупные capture differences и также не пересекают эту границу.

## Article reproducibility

`cases/case_2.xlsx` независимо пересчитан через CLI в fresh environment:

- exit code `0`;
- status `optimal`;
- captured/storage used `334.53 Mt`;
- cost `EUR 20,910,915,000`;
- выбранный schedule совпадает с developer report.

`ARTICLE REPRODUCIBILITY: PASS — NO OBSERVED NUMERICAL DRIFT`.

Article-case не расположен внутри tolerance window и не опровергает `CCS-COMB-004`.

## Заключение

- BLOCKER: `0`
- HIGH: `1`
- MEDIUM: `0`
- LOW: `0`
- INFO: `0`

**Финальный статус: REJECTED — CCS-COMB-004 HIGH.**

Исправление исходного `CCS-COMB-003` независимо подтверждено, но overall acceptance заблокирован новым минимальным counterexample. Production-код не изменён.
