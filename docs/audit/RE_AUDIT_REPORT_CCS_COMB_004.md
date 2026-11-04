# CCS Hub — independent re-audit of CCS-COMB-004

Дата: 2026-09-22  
Scope: строгий нулевой допуск Stage 1, exact integer capture objective, выбор scaled/digitwise formulation, сохранение приоритетов Stage 1–3 и общий deadline.  
Production-код в ходе re-audit не изменялся.

## Итог

**REJECTED — critical issues: обнаружены два новых HIGH-дефекта `CCS-COMB-005` и `CCS-COMB-006`.**

Узкое исправление исходного `CCS-COMB-004` независимо подтверждено: сохранённый reproducer проходит `3/3`, прежние `CCS-COMB-002/003` также проходят, а diagnostics сообщает `co2_tolerance_mt=0.0`.

Однако строгий приоритет Stage 1 не обеспечен во всём принимаемом диапазоне:

- `CCS-COMB-005`: соседний положительный capture quantum `4e-8 Mt` оказывается выше текущего digitwise trigger. CBC получает scaled float objective, выбирает меньше CO₂, после чего Stage 2/3 фиксируют уже неверный Stage 1 target. Итог помечается `optimal` и зависит от порядка строк.
- `CCS-COMB-006`: в другом двухзаводском сценарии digitwise formulation действительно выбирается, но CBC возвращает `Infeasible` на первом вызове, хотя нулевой график и явно рассчитанный положительный график допустимы.

Расширенный independent harness дал:

- boundary transition matrix: `30 PASS / 2 FAIL`;
- seeded exhaustive Decimal oracle: `18 PASS / 6 FAIL`;
- targeted repeatability: `CCS-COMB-005` — capacity `3/3 FAIL`, storage `3/3 FAIL`; `CCS-COMB-006` — `3/3 FAIL` в обоих input orders;
- digitwise deadline probe: PASS.

Итого:

- исправление сохранённого `CCS-COMB-004`: **VERIFIED / PASS**;
- строгая математическая корректность Stage 1 во всём supported input domain: **FAIL**;
- итог re-audit: **REJECTED — 2 HIGH defects**.

## Независимые результаты

| Проверка | Результат |
| --- | --- |
| Fresh isolated install from `requirements.txt` | PASS; Python `3.12.14` |
| `pip check` | PASS |
| `compileall` | PASS |
| Project suite | `55/55 PASS` |
| Сохранённый `CCS-COMB-004` harness | `3 PASS / 0 FAIL`; capacity/storage correct |
| Повторяемость сохранённого reproducer | `3/3 PASS` для обоих variants |
| Предыдущий `CCS-COMB-003` harness | `2 PASS / 0 FAIL` |
| Предыдущий `CCS-COMB-002` harness | `2 PASS / 0 FAIL` |
| Неизменённый combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest harness | `11/11 PASS` |
| Adversarial harness | `7/7 PASS`; встроенный brute-force `30/30 PASS` |
| Предыдущий exact-Decimal oracle | `40/40 PASS` |
| Overall deadline/status harness | PASS |
| Новый digitwise Stage 1 deadline probe | PASS; verified incumbent, `feasible_not_proven_optimal`, один CBC-вызов |
| Новый 32-case threshold transition matrix | **`30 PASS / 2 FAIL`** |
| Новый 24-case seeded exact-Decimal oracle | **`18 PASS / 6 FAIL`** |
| Article `cases/case_2.xlsx` | PASS: `optimal`, `334.53 Mt`, `EUR 20,910,915,000` |
| `CCS-COMB-005` targeted capacity/storage | **FAIL**; suboptimal CO₂ помечен `optimal` |
| `CCS-COMB-006` targeted digitwise case | **FAIL**; допустимая модель помечена `infeasible` |

Единственная runtime warning относится к identity математически симметричного optimum; objective корректен и документированного ID-priority нет.

## Проверка заявленного исправления CCS-COMB-004

Сохранённый independent harness `audit_evidence/ccs_comb_003_reaudit_checks.py` и counterexample `audit_evidence/counterexamples/CCS-COMB-004.json` не изменены.

Для capacity и storage variants:

- expected и actual: higher-capture plant;
- capture: `50000.000000004 Mt`;
- cost: `EUR 1,000,000,000,000.08`;
- status: `optimal`;
- `co2_tolerance_mt=0.0`;
- repeatability: `3/3 PASS` каждый.

Следовательно, конкретный дефект tolerance-based acceptance из Round 3 исправлен. Новый результат не является повторным открытием того же counterexample: оба новых случая находятся в соседних режимах численного представления и выявляют другие failure modes.

## CCS-COMB-005 — scaled Stage 1 теряет положительное преимущество CO₂

**Severity:** HIGH  
**Категория:** MODEL / NUMERICAL / SOLVER / LEXICOGRAPHIC PRIORITY / DETERMINISM  
**Файл и место:** `optimizer.py`: constants `CO2_EXACT_FORMULATION_*` (lines 62–67), `_capture_requires_digitwise_formulation` (lines 387–400), выбор Stage 1 representation (lines 1125–1142).

### Описание

Два предприятия доступны в единственный год:

| Plant | Captured CO₂ | Cost |
| --- | ---: | ---: |
| Higher | `50000.00000004 Mt` | `20 EUR/t` |
| Lower | `50000 Mt` | `10 EUR/t` |

Annual capacity равна `100000.00000002 Mt/y`. Поэтому вместе предприятия превышают limit на `2e-8 Mt`, но каждое по отдельности допустимо. Unique Stage 1 optimum — Higher, поскольку он даёт на `4e-8 Mt` больше CO₂. Стоимость не может влиять на этот выбор.

Production integer representation для case:

- weights: Higher `1250000000001`, Lower `1250000000000`;
- exact unit: `4e-8 Mt`;
- attainable capture: `100000.00000004 Mt`;
- computed relative trigger: приблизительно `1.0000000000004e-8 Mt`;
- результат `_capture_requires_digitwise_formulation`: `False`.

CBC получает scaled float objective. При Higher как первой строке Stage 1 выбирает Lower. Exact recovery последующих стадий лишь сохраняет уже неверный Stage 1 target.

### Как воспроизвести

1. System: horizon `1`, efficiency `1`, minimum connection `1`, capacity `100000.00000002 Mt/y`, storage abundant.
2. Добавить Higher и Lower из таблицы в указанном порядке.
3. Запустить production optimizer.
4. Повторить, заменив capacity на abundant и storage на `100000.00000002 Mt`.
5. Повторить с обратным порядком строк.

Полный machine-readable input: `audit_evidence/counterexamples/CCS-COMB-005.json`.

### Expected

- selected: Higher;
- captured: `50000.00000004 Mt`;
- cost: `EUR 1,000,000,000,000.8`;
- status: `optimal`.

### Actual

- selected: Lower;
- captured: `50000 Mt`;
- cost: `EUR 500,000,000,000`;
- status: `optimal`;
- `capture_conditioning=scaled_float_with_exact_recovery`;
- `solver_calls=3`.

Capacity и storage mirrors воспроизвелись по три раза: `3/3 FAIL` каждый. При перестановке строк unique mathematical optimum выбирается правильно, поэтому результат также нарушает требование независимости Stage 1/2 от input order.

### Причина

GCD reduction само по себе не делает float Stage 1 exact. Текущий trigger оценивает exact quantum относительно верхней оценки attainable capture, но граница недостаточна для фактической устойчивости CBC: `4e-8 Mt` направляется в scaled float path и теряется. Exact post-check Stage 2/3 сравнивает результат с target, который уже был неверно доказан Stage 1, поэтому не может обнаружить утраченный лучший вариант.

### Предлагаемое исправление

Не считать non-digitwise Stage 1 доказанно точным только по текущему эвристическому threshold. Требуется либо exact-safe integer/digit representation для всего supported capture domain, либо независимое доказательство отсутствия решения с integer objective выше найденного target. В любом варианте:

- проверять permutation invariance на соседних значениях по обе стороны trigger;
- при невозможности exact proof возвращать controlled `numerical_error`/`feasible_not_proven_optimal`, а не `optimal`;
- добавить regression для обоих физических limits и обоих порядков строк.

## CCS-COMB-006 — digitwise Stage 1 ложно сообщает Infeasible

**Severity:** HIGH  
**Категория:** MODEL / NUMERICAL / SOLVER / STATUS  
**Файл и место:** `optimizer.py`: `_add_capture_digit_constraints` (lines 403–464), digitwise Stage 1 loop (lines 1132–1164), non-optimal termination branch (lines 1170–1229).

### Описание

System:

- horizon `3`;
- annual capacity `3000.0000002 Mt/y`;
- storage `4000.0000002 Mt`;
- efficiency `1`;
- minimum connection `1`.

Plants:

| Plant | Flow | Cost | Lifetime | max_co2 |
| --- | ---: | ---: | ---: | ---: |
| Long | `1000.000000064 Mt/y` | `4 EUR/t` | `3` | `3000.000000192 Mt` |
| Short | `1000.000000053 Mt/y` | `29 EUR/t` | `1` | `1000.000000053 Mt` |

Manual proof:

- null schedule is feasible because all connection decisions are optional;
- Long starting in 2025 uses `1000.000000064 Mt/y`, leaving annual margin `2000.000000136 Mt/y`;
- its total capture is `3000.000000192 Mt`, leaving storage margin `1000.000000008 Mt`;
- Long + Short would total `4000.000000245 Mt` and exceed storage by `4.5e-8 Mt`;
- therefore unique Stage 1 optimum is Long at start index 1.

The exact capture unit is `1e-9 Mt`, and production selects the digitwise formulation.

### Как воспроизвести

Запустить input из `audit_evidence/counterexamples/CCS-COMB-006.json` через `prepare_model_data` и `solve_optimization`.

### Expected

- status: `optimal`;
- selected: Long, start index `1`;
- captured: `3000.000000192 Mt`;
- cost: `EUR 12,000,000,000.768`.

### Actual

- status: `infeasible`;
- solution: `None`;
- `solver_calls=1`;
- Stage 2/3 не запускаются.

Результат стабилен `3/3` и не меняется при перестановке plants. Отдельный feasibility-only solve тех же core constraints с нулевой objective возвращает `Optimal` и null schedule, что дополнительно изолирует ошибку в численной Stage 1 formulation/solve, а не в исходной допустимости бизнес-модели.

### Причина

Digitwise selection не гарантирует устойчивость всей CBC-модели. Точные Decimal weights представлены auxiliary integer digit/carry rows, но CBC всё равно решает смешанную численную систему вместе с scaled physical constraints. На данном принимаемом input первый digitwise solve ложно завершается `Infeasible`. Код доверяет этому status и не выполняет ни exact feasibility sanity-check, ни alternative recovery.

### Предлагаемое исправление

- Никогда не публиковать `Infeasible` для этой модели без проверки известного допустимого null schedule; противоречие должно переводиться как минимум в `numerical_error` и запускать numerically independent retry.
- Проверить exact integerization не только objective, но и физических CO₂ rows либо использовать formulation/solver, где proof сохраняется на всём supported decimal domain.
- После каждой digitwise стадии проверять полученный status относительно сохранённого verified incumbent; `Infeasible` не может отменять уже известную допустимость без изменения constraints.
- Добавить targeted regression с exact Decimal oracle, обоими input orders и отдельной проверкой core feasibility.

## Почему прежние зелёные harnesses не обнаружили проблемы

Сохранённый 474-case oracle и 40-case exact-cost oracle не покрывают переход между scaled и digitwise capture formulations на этих magnitude/quantum combinations.

Developer regression matrix для `CCS-COMB-004` использует фиксированные преимущества и подтверждает исходный defect. Независимая transition matrix добавила соседние advantages `1e-9`, `3e-9`, `5e-9`, `8e-9`, `1e-8`, `1.6e-8`, `2e-8`, `4e-8` при magnitude `50000`, оба порядка строк и capacity/storage mirrors. Именно `4e-8` пересекло эвристический trigger и выявило `CCS-COMB-005`.

Seeded oracle дополнительно генерировал 2–4 plants, horizon 2–3, magnitudes `1/1000/50000` и exact `1e-9` perturbations. Из 24 моделей шесть не совпали с exhaustive Decimal optimum: четыре получили ложный `infeasible`, две завершились suboptimal `optimal`.

## Deadline и status semantics

Новый probe принудительно исчерпал общий budget после первого digitwise Stage 1 solve. Production:

- не запустил следующий CBC call;
- вернул проверенный incumbent;
- status `feasible_not_proven_optimal`;
- `solver_calls=1`;
- `solver_deadline_exhausted=true`.

Общий deadline в проверенном branch работает корректно и не является причиной найденных дефектов.

## Article reproducibility

`cases/case_2.xlsx` независимо пересчитан через CLI в fresh environment:

- exit code `0`;
- status `optimal`;
- captured/storage used `334.53 Mt`;
- cost `EUR 20,910,915,000`;
- выбранный schedule совпадает с developer report.

`ARTICLE REPRODUCIBILITY: PASS — NO OBSERVED NUMERICAL DRIFT`.

Article-case не покрывает новые threshold/digitwise boundaries и не опровергает `CCS-COMB-005/006`.

## Таблица тестирования

| Test ID | Проверка | Input | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- |
| C4-REG-001 | Сохранённый CCS-COMB-004 capacity | Original counterexample | Higher, exact Stage 1 | Higher, optimal | PASS |
| C4-REG-002 | Сохранённый CCS-COMB-004 storage | Storage mirror | Higher, exact Stage 1 | Higher, optimal | PASS |
| C4-REG-003 | Повторяемость исходного fix | 3 runs each | 6 correct | 6 correct | PASS |
| C4-OLD-001 | CCS-COMB-003 regression | Capacity/storage | 2 correct | 2 correct | PASS |
| C4-OLD-002 | CCS-COMB-002 regression | Capacity/storage | 2 correct | 2 correct | PASS |
| C4-BASE-001 | Project suite | Repository tests | All pass | 55/55 | PASS |
| C4-BASE-002 | Existing combinatorial | 474 rows | 473 PASS, 1 N/A | Same | PASS |
| C4-BASE-003 | Runtime | Existing harness | 69 PASS, 1 tie warning | Same | PASS |
| C4-BASE-004 | UI | AppTest harness | 11 PASS | 11 PASS | PASS |
| C4-BASE-005 | Adversarial / brute force | Existing harness | 7/7 and 30/30 | Same | PASS |
| C4-BASE-006 | Exact-cost Decimal oracle | 40 cases | 40/40 | 40/40 | PASS |
| C4-NEW-001 | Transition matrix | 32 boundary/order/limit cases | 32 exact matches | 30 match, 2 mismatch | FAIL |
| C4-NEW-002 | Seeded mixed exact oracle | 24 tiny cases | 24 exact matches | 18 match, 6 mismatch | FAIL |
| C4-005-CAP | Scaled threshold capacity | 2 plants, advantage `4e-8` | Higher | Lower, `optimal` | FAIL |
| C4-005-STO | Scaled threshold storage | Capacity mirror | Higher | Lower, `optimal` | FAIL |
| C4-005-REP | Repeatability | 3 runs each | 6 correct | 6 failures | FAIL |
| C4-005-PERM | Row permutation | Same unique optimum | Same plant/objective | Outcome changes | FAIL |
| C4-006-001 | Digitwise feasibility | 2 plants, horizon 3 | Long, `optimal` | `infeasible` | FAIL |
| C4-006-REP | Digitwise repeatability | 3 runs × 2 orders | 6 correct | 6 false infeasible | FAIL |
| C4-DEADLINE | Digitwise Stage 1 budget | Forced expiry | Verified incumbent, no new solve | Correct | PASS |
| C4-ARTICLE | Article workbook | `case_2.xlsx` | `334.53 Mt`, stated cost | Exact match | PASS |
| C4-ENV-001 | `pip check` | Fresh venv | No broken requirements | PASS | PASS |
| C4-ENV-002 | `compileall` | Repository source | Exit 0 | Exit 0 | PASS |
| C4-WORD | Native Word SVG insertion | Export code unchanged; outside mathematical scope | Prior evidence only | Not rerun | NOT TESTED |

## Артефакты

- Independent harness: `audit_evidence/ccs_comb_004_reaudit_checks.py`.
- Counterexample `CCS-COMB-005`: `audit_evidence/counterexamples/CCS-COMB-005.json`.
- Counterexample `CCS-COMB-006`: `audit_evidence/counterexamples/CCS-COMB-006.json`.
- Source task: `docs/audit/COMBINATORIAL_MODEL_VALIDATION_TASK.md`.

## Финальное заключение

**REJECTED — critical issues.**

- BLOCKER: `0`
- HIGH: `2`
- MEDIUM: `0`
- LOW: `0`
- INFO: `0`

Не проверено в этом математическом re-audit: native Word insertion; экспортный production-код не изменялся и к найденным дефектам не относится.

Остающийся риск: зелёные fixed regression suites не дают доказательства для соседних численных режимов. Пока `CCS-COMB-005/006` не исправлены и независимо не перепроверены, status `optimal`/`infeasible` нельзя считать надёжным для всех валидируемых high-magnitude decimal inputs.
