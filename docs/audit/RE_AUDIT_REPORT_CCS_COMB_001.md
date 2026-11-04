# CCS Hub — independent re-audit of CCS-COMB-001

Дата: 2026-09-20  
Scope: исправление численной политики CBC после `CCS-COMB-001`.  
Production-код в ходе re-audit не изменялся.

## Итог

**REJECTED — обнаружен новый HIGH-дефект `CCS-COMB-002`.**

Исходный минимальный counterexample `CCS-COMB-001` и все 31 его прежнее воспроизведение теперь проходят. Однако новая scale policy не обеспечивает заявленную точность на всём валидируемом диапазоне величин. При больших, но разрешённых потоках и малой физически значимой разнице CBC принимает нарушающую limit комбинацию; строгая post-solve проверка отклоняет её, и модель с существующим единственным optimum возвращает `numerical_error` без решения.

Статус исправления `CCS-COMB-001`: **частично подтверждён, но remediation не принимается как завершённая для полного поддерживаемого диапазона**.

## Независимые результаты

| Проверка | Результат |
| --- | --- |
| Fresh isolated install from `requirements.txt` | PASS |
| `pip check` | PASS |
| Project suite | `52/52 PASS` |
| Неизменённый combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Исходный `CASE-014` | PASS; `P2+P3`, `5 Mt`, `EUR 130,000,000` |
| Прежняя near-boundary matrix | `60/60 PASS` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest harness | `11/11 PASS` |
| Adversarial harness | `7/7 PASS`; встроенный brute-force `30/30 PASS` |
| Exact-Decimal oracle | `40/40 PASS` |
| Deadline/status harness | PASS |
| Article `cases/case_2.xlsx` | PASS: `optimal`, `334.53 Mt`, `EUR 20,910,915,000` |
| Новый independent scale×precision capacity case | **FAIL** |
| Новый independent scale×precision storage case | **FAIL** |

## CCS-COMB-002 — допустимая scale×precision комбинация возвращает numerical_error

**Severity:** HIGH  
**Категория:** MODEL / NUMERICAL / SOLVER / CAPACITY / STORAGE  
**Файл и место:** `optimizer.py`: `_co2_power_of_ten_scale` (line 156), вычисление `co2_constraint_scale` (line 279), `_add_core_constraints` (line 487), CBC `primalTolerance` option (line 605), post-solve `_solution_invariant_error` (line 665).

### Описание

При physical-row scale `10` разница `1e-8 Mt` превращается в `1e-7` solver units, то есть становится меньше `primalTolerance=1e-6`. CBC принимает физически недопустимое решение с обеими установками. Post-solve проверка корректно обнаруживает превышение, но optimizer не ищет следующий допустимый optimum и возвращает `numerical_error`.

Это безопаснее ложного `optimal`, но математически корректный результат для валидного входа не получен.

### Минимальный input

- horizon: `1`;
- minimum connection time: `1`;
- efficiency: `1.0`;
- P1: `50,000 Mt/y`, `10 EUR/t`, lifetime `1`;
- P2: `50,001 Mt/y`, `20 EUR/t`, lifetime `1`;
- capacity-case: annual limit `100,000.99999999 Mt/y`, storage `100,000,000 Mt`;
- storage-case: capacity `1,000,000 Mt/y`, storage limit `100,000.99999999 Mt`.

Разница между суммой потоков и limit равна `1e-8 Mt = 0.01 t`. Валидация принимает эти значения; разница в 10 раз больше задокументированного минимального model value `1e-9 Mt` и в 50 раз больше post-solve allowance `2e-10 Mt`.

### Ручное доказательство

| Selected | Capture, Mt | Feasible |
| --- | ---: | --- |
| none | 0 | yes |
| P1 | 50,000 | yes |
| P2 | 50,001 | yes |
| P1+P2 | 100,001 | no; limit меньше на `1e-8 Mt` |

Единственный Stage 1 optimum — `P2` с capture `50,001 Mt`. Его стоимость: `50,001 × 1,000,000 × 20 = EUR 1,000,020,000,000`.

### Expected

- status: `optimal`;
- selected: `P2`;
- total captured: `50,001 Mt`;
- total cost: `EUR 1,000,020,000,000`.

### Actual

Для annual capacity:

- status: `numerical_error`;
- solution: отсутствует;
- message: `solution exceeds annual hub capacity in year index 1`.

Для cumulative storage:

- status: `numerical_error`;
- solution: отсутствует;
- message: `solution exceeds cumulative storage capacity`.

В обоих случаях `co2_constraint_scale=10`, `co2_objective_scale=10000`.

Каждый counterexample повторён три раза; capacity и storage дали одинаковый `numerical_error` во всех `3/3` запусках.

### Причина

Scale выбирается только по максимальной activity и target magnitude. Политика не устанавливает нижнюю границу scale, необходимую для различения минимальной поддерживаемой физической разницы относительно CBC primal tolerance.

В данном case:

`physical gap × constraint scale = 1e-8 × 10 = 1e-7 < 1e-6 primalTolerance`.

Поэтому строгий RHS сам по себе не гарантирует строгого поведения CBC. Существующая post-solve проверка обнаруживает нарушение, но не восстанавливает корректный допустимый optimum.

### Как воспроизвести

```powershell
python audit_evidence\ccs_comb_001_reaudit_checks.py
```

Ожидаемый exit code текущей дефектной версии: `1`; summary: `0 PASS / 2 FAIL`.

### Предлагаемое исправление

- Не расширять RHS и не ослаблять post-solve проверку.
- Связать physical-row scaling с минимальной поддерживаемой разницей и `primalTolerance`, либо перевести physical coefficients/RHS в проверяемое целочисленное/Decimal-derived представление.
- Не ограничиваться уменьшением `primalTolerance`: в предыдущей истории более строгие значения уже вызывали false infeasible.
- Если CBC сначала возвращает нарушающий incumbent, предусмотреть корректный re-solve/cut strategy либо контролируемый fallback, который способен найти следующий допустимый optimum.
- Добавить Cartesian boundary regressions по двум осям одновременно: magnitude × gap для capacity и storage, включая `1e-9`, `1e-8`, `1e-7`, `1e-6 Mt` около scale transitions.

## Почему существующие тесты не обнаружили проблему

Прежний 474-case harness проверяет малые потоки, поэтому scale остаётся большим и маленький physical gap хорошо различим в solver units. Новые regression tests проверяют другие magnitudes, но их gap не пересекается с проблемным диапазоном для соответствующего scale. Необходим именно совместный тест `magnitude × precision`, а не отдельные sweeps по каждой оси.

## Article reproducibility

`cases/case_2.xlsx` независимо пересчитан через CLI:

- exit code `0`;
- status `optimal`;
- captured/storage used `334.53 Mt`;
- cost `EUR 20,910,915,000`;
- выбранные starts совпадают с отчётом разработчика.

`ARTICLE REPRODUCIBILITY: PASS — NO OBSERVED NUMERICAL DRIFT`.

Это не закрывает `CCS-COMB-002`: article case не расположен около проблемной scale×precision границы.

## Заключение

- BLOCKER: `0`
- HIGH: `1`
- MEDIUM: `0`
- LOW: `0`
- INFO: `0`

**Финальный статус: REJECTED — CCS-COMB-002 HIGH.**

Production-код не изменён. До исправления `CCS-COMB-002` и повторного independent boundary run заявлять полную математическую надёжность текущей CBC numerical policy нельзя.
