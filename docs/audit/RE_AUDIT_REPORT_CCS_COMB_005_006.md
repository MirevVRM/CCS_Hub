# CCS Hub — independent re-audit of CCS-COMB-005 / CCS-COMB-006

Дата: 2026-09-22  
Scope: exact Decimal Stage 1 proof, mandatory digitwise path above enumeration threshold, exact physical capacity/storage rows, Decimal presolve, Stage 1 target preservation and shared deadline.  
Production-код в ходе re-audit не изменялся.

## Итог

**ACCEPTED WITH MAJOR REMARKS — исправления `CCS-COMB-005` и `CCS-COMB-006` подтверждены, обнаружен новый MEDIUM-дефект `CCS-COMB-007`.**

Математическая корректность заявленных исправлений независимо подтверждена:

- исходные capacity/storage и row-order counterexamples `CCS-COMB-005` теперь выбирают точный maximum CO₂;
- исходный mixed-lifetime counterexample `CCS-COMB-006` больше не получает ложный `infeasible`;
- ровно `10,000` графиков корректно проходят exhaustive Decimal proof;
- `14,641` и `16,807` графиков корректно переходят на mandatory digitwise Stage 1;
- 12 дополнительных digitwise-моделей по `16,807` графиков полностью совпали с независимым exhaustive Decimal oracle;
- capacity/storage и Stage 1/2/3 lexicographic objectives совпали во всех новых математических проверках;
- false `optimal` и false `infeasible` в проверенных сценариях не обнаружены.

Однако exact Decimal enumerator проверяет monotonic deadline только после полного перебора. Для модели ровно с `10,000` графиками публичный вызов с budget `0.4 s` завершался за `0.730–0.754 s` (`3/3`). Controlled instant-CBC probe с budget `0.1 s` занимал `0.625 s`. Status оставался консервативным `feasible_not_proven_optimal`, поэтому дефект относится к deadline/performance, а не к математическому optimum.

Итого:

- `CCS-COMB-005`: **VERIFIED / FIXED**;
- `CCS-COMB-006`: **VERIFIED / FIXED**;
- математическая модель на проверенных boundaries: **PASS**;
- overall monotonic deadline во время enumeration: **FAIL — CCS-COMB-007 MEDIUM**.

## Независимые результаты

| Проверка | Результат |
| --- | --- |
| Fresh isolated install from `requirements.txt` | PASS; Python `3.12.14` |
| `pip check` | PASS |
| Clean source compile | PASS |
| Project suite | `56/56 PASS` |
| Неизменённый `CCS-COMB-005/006` independent harness | `3/3` полных запуска PASS |
| Threshold transition matrix | `32/32 PASS` |
| Seeded Decimal oracle | `24/24 PASS` |
| Exact threshold case | PASS; `10,000` schedules, `exact_decimal_enumeration` |
| First above-threshold case | PASS; `14,641` schedules, `digitwise_exact` |
| Digitwise conflict + reverse order | `2/2 PASS`; `16,807` schedules each |
| Дополнительный randomized digitwise oracle | `12/12 PASS`; `16,807` schedules each |
| Decimal presolve equal/below boundaries | `4/4 PASS` |
| Неизменённый combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest harness | `11/11 PASS` |
| Adversarial harness | `7/7 PASS`; встроенный brute-force `30/30 PASS` |
| Exact-cost Decimal oracle | `40/40 PASS` |
| Existing deadline/status harness | PASS |
| Real CBC `200×50`, budget `0.8 s` | PASS; controlled `no_solution`, no false `optimal` |
| Article `cases/case_2.xlsx` | PASS: `optimal`, `334.53 Mt`, `EUR 20,910,915,000` |
| Новый enumeration deadline probe | **FAIL**; `0.4 s` budget → `0.730–0.754 s` |

Единственная runtime warning относится к identity математически симметричного optimum; objective корректен и документированного ID-priority нет.

## Проверка CCS-COMB-005

Неизменённые audit harness, counterexample и предыдущий report сохранили исходные SHA-256.

Targeted case:

- Higher: `50000.00000004 Mt`, `20 EUR/t`;
- Lower: `50000 Mt`, `10 EUR/t`;
- physical limit: `100000.00000002 Mt` или Mt/y;
- Higher имеет строгий Stage 1 advantage `4e-8 Mt`;
- capacity и storage mirrors проверены в обоих row orders.

Результат:

- expected и actual selected plant: Higher;
- capture: `50000.00000004 Mt`;
- cost: `EUR 1,000,000,000,000.8`;
- status: `optimal`;
- conditioning: `exact_decimal_enumeration`;
- targeted repeatability внутри harness: `3/3 PASS` для capacity и `3/3 PASS` для storage;
- весь unchanged harness выполнен отдельно три раза: `3/3 PASS`.

Следовательно, float Stage 1 candidate больше не используется как математическое доказательство малой модели; exact enumeration независимо устанавливает target до Stage 2/3.

## Проверка CCS-COMB-006

Targeted case:

- horizon `3`;
- Long: `1000.000000064 Mt/y`, lifetime `3`;
- Short: `1000.000000053 Mt/y`, lifetime `1`;
- capacity `3000.0000002 Mt/y`;
- storage `4000.0000002 Mt`.

Expected optimum Long at start index `1`:

- capture `3000.000000192 Mt`;
- cost `EUR 12,000,000,000.768`;
- annual and storage constraints strictly feasible.

Actual полностью совпал с expected, status `optimal`; оба input orders проходят. Ложный `infeasible` не воспроизводится.

Дополнительная проверка mandatory digitwise path:

- cutoff `14,641`: PASS;
- conflict cases `16,807`, forward/reverse: PASS;
- 12 seeded models × `16,807` schedules: `12/12 PASS`;
- полный lexicographic triple `(capture, cost, start-sum)` совпал с независимым exhaustive Decimal oracle;
- physical capacity/storage exact во всех случаях.

Это подтверждает не только обход малого counterexample через enumeration, но и работу нового digitwise/physical formulation выше порога.

## Проверка порога 10,000 combinations

### Ровно на пороге

Четыре plants, horizon `9`: `(9 + 1)^4 = 10,000` графиков.

- expected/actual capture: `36.0000001800 Mt`;
- expected/actual cost: `EUR 900,000,003.24`;
- expected/actual Stage 3 start sum: `4`;
- diagnostics: `exact_decimal_enumeration`;
- status: `optimal`.

### Выше порога

Те же четыре plants, horizon `10`: `(10 + 1)^4 = 14,641` график.

- expected/actual capture: `40.0000002000 Mt`;
- expected/actual cost: `EUR 1,000,000,003.60`;
- expected/actual start sum: `4`;
- diagnostics: `digitwise_exact`;
- status: `optimal`.

Переход алгоритма не изменяет lexicographic result.

## CCS-COMB-007 — Decimal enumeration игнорирует deadline до окончания полного перебора

**Severity:** MEDIUM  
**Категория:** SOLVER / PERFORMANCE / DEADLINE  
**Файл и место:** `optimizer.py`, `_enumerate_exact_stage1` (lines 404–458), особенно loop lines 422–452 и единственная проверка времени в return line 458; вызов из `solve_optimization` lines 1403–1405.

### Описание

Функция получает absolute monotonic deadline, но внутри `itertools.product` время не проверяется. `monotonic() < deadline` вычисляется только после перебора всех комбинаций.

Это означает, что новый Python/Decimal этап не охватывается реально исполняемым общим budget. После превышения budget status формируется корректно, но вызывающий поток остаётся занят до полного завершения enumeration.

### Как воспроизвести

System:

- horizon `99`;
- capacity `10 Mt/y`;
- storage `1000 Mt`;
- minimum duration `1`;
- efficiency `1`.

Plants:

- P1: flow `1.000000001`, cost `10`, lifetime `99`;
- P2: flow `1.000000003`, cost `20`, lifetime `99`.

У каждого plant 99 starts плюс вариант no-start: `100 × 100 = 10,000` combinations, то есть последний exhaustive case перед digitwise cutoff.

Вызвать:

`solve_optimization(model, solver_time_limit_seconds=0.4)`.

Machine-readable reproducer: `audit_evidence/counterexamples/CCS-COMB-007.json`.

### Expected

Enumerator периодически проверяет `monotonic()` и прекращает перебор около общего deadline. Возвращается лучший проверенный incumbent со статусом `feasible_not_proven_optimal`.

Разумный process-overhead допустим, но Python loop не должен продолжаться до полного обхода всех `10,000` графиков после expiry.

### Actual

Real CBC, три независимых запуска при budget `0.4 s`:

| Run | Elapsed | Status | CBC calls | Deadline flag |
| --- | ---: | --- | ---: | --- |
| 1 | `0.752 s` | `feasible_not_proven_optimal` | 1 | true |
| 2 | `0.754 s` | `feasible_not_proven_optimal` | 1 | true |
| 3 | `0.730 s` | `feasible_not_proven_optimal` | 1 | true |

Дополнительная изоляция:

- direct enumerator: deadline `0.001 s`, elapsed `0.578 s`;
- controlled instant-CBC public workflow: budget `0.1 s`, elapsed `0.625 s`;
- поэтому превышение нельзя объяснить только запуском CBC process.

False `optimal` не возникает; impact — нарушение time budget, зависание вызывающего UI/API дольше заявленного и неправильная полнота deadline coverage.

### Причина

В loop lines 422–452 отсутствует проверка `monotonic() >= deadline`. Проверка line 458 только классифицирует уже завершённый полный перебор как просроченный.

### Предлагаемое исправление

- Проверять deadline внутри outer enumeration loop, желательно батчами для низкого overhead.
- При expiry немедленно вернуть best-so-far solution и `completed=False`.
- Сохранить текущую консервативную семантику `feasible_not_proven_optimal`.
- Добавить публичный regression на ровно `10,000` combinations с instant-CBC clock и real-time sanity bound.

## Existing deadline и large-model semantics

Существующие проверки CBC deadline проходят:

- before Stage 1: no solve after expiry;
- between stages: verified incumbent;
- digitwise CBC passes: каждому вызову передаётся только remaining time;
- before Stage 3: Stage 2 incumbent возвращается как unproven tie-break;
- `200×50`, `9,200` binary decisions, `0.8 s`: controlled `no_solution`, false `optimal` отсутствует.

`CCS-COMB-007` ограничен новым pure-Python enumeration branch и не опровергает эти CBC-specific results.

## Article reproducibility

`cases/case_2.xlsx` независимо пересчитан через CLI в fresh environment:

- exit code `0`;
- status `optimal`;
- captured/storage used `334.53 Mt`;
- cost `EUR 20,910,915,000`;
- selected schedule совпадает с development report.

`ARTICLE REPRODUCIBILITY: PASS — NO OBSERVED NUMERICAL DRIFT`.

## Таблица тестирования

| Test ID | Проверка | Input | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- |
| C56-REG-001 | Unchanged re-audit harness | Все sections | PASS | 3 full runs PASS | PASS |
| C56-005-CAP | CCS-COMB-005 capacity | Higher/Lower, `4e-8` advantage | Higher | Higher | PASS |
| C56-005-STO | CCS-COMB-005 storage | Storage mirror | Higher | Higher | PASS |
| C56-005-PERM | CCS-COMB-005 row order | Forward/reverse | Same optimum | Same optimum | PASS |
| C56-006-001 | CCS-COMB-006 mixed lifetime | Original case | Long, optimal | Long, optimal | PASS |
| C56-006-PERM | CCS-COMB-006 row order | Forward/reverse | Same optimum | Same optimum | PASS |
| C56-CUT-001 | Enumeration cutoff | `10,000` schedules | Exact oracle | Exact match | PASS |
| C56-CUT-002 | First above cutoff | `14,641` schedules | Digitwise exact | Exact match | PASS |
| C56-DIG-001 | Digitwise conflict | `16,807`, forward | Exact oracle | Exact match | PASS |
| C56-DIG-002 | Digitwise permutation | `16,807`, reverse | Same objective | Same objective | PASS |
| C56-DIG-003 | Random digitwise matrix | 12 × `16,807` | 12 exact matches | 12 exact matches | PASS |
| C56-PRE-001 | Decimal presolve | equal/below capacity/storage | 4 boundaries | 4 correct | PASS |
| C56-DEAD-001 | Direct enumeration deadline | 10,000 choices, `0.001 s` | Stop near expiry | `0.578 s` | FAIL |
| C56-DEAD-002 | Controlled public deadline | Instant CBC, `0.1 s` | Stop near expiry | `0.625 s` | FAIL |
| C56-DEAD-003 | Real public deadline | Real CBC, `0.4 s` | Stop near expiry | `0.730–0.754 s` | FAIL |
| C56-BASE-001 | Project suite | Repository tests | All pass | `56/56` | PASS |
| C56-BASE-002 | Existing combinatorial | 474 rows | 473 PASS, 1 N/A | Same | PASS |
| C56-BASE-003 | Runtime | Existing harness | 69 PASS, 1 warning | Same | PASS |
| C56-BASE-004 | UI | AppTest | 11 PASS | 11 PASS | PASS |
| C56-BASE-005 | Adversarial / brute force | Existing harness | 7/7 and 30/30 | Same | PASS |
| C56-BASE-006 | Exact cost oracle | 40 cases | 40/40 | 40/40 | PASS |
| C56-TIMEOUT | Real CBC large model | `200×50`, `0.8 s` | Controlled status | `no_solution` | PASS |
| C56-ARTICLE | Article workbook | `case_2.xlsx` | Published result | Exact match | PASS |
| C56-ENV-001 | `pip check` | Fresh environment | No broken requirements | PASS | PASS |
| C56-ENV-002 | Source compile | Production/tests/harnesses | Exit 0 | Exit 0 | PASS |
| C56-WORD | Native Word SVG insertion | Export unchanged; outside mathematical scope | Prior evidence only | Not rerun | NOT TESTED |

## Артефакты

- Independent re-audit harness: `audit_evidence/ccs_comb_005_006_reaudit_checks.py`.
- Counterexample: `audit_evidence/counterexamples/CCS-COMB-007.json`.
- Unchanged source harness: `audit_evidence/ccs_comb_004_reaudit_checks.py`.
- Unchanged counterexamples: `audit_evidence/counterexamples/CCS-COMB-005.json`, `CCS-COMB-006.json`.
- Source task: `docs/audit/COMBINATORIAL_MODEL_VALIDATION_TASK.md`.

## Финальное заключение

**ACCEPTED WITH MAJOR REMARKS.**

- BLOCKER: `0`
- HIGH: `0`
- MEDIUM: `1`
- LOW: `0`
- INFO: `0`

Исправления двух HIGH-дефектов математической модели приняты: независимые small exact и mandatory digitwise проверки проходят, строгий приоритет Stage 1–3 сохранён.

До полного `ACCEPTED` остаётся `CCS-COMB-007`: exact enumeration должна уважать общий deadline внутри цикла. Native Word не проверялся повторно, поскольку export production code не менялся.
