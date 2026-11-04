# CCS Hub Optimization Tool — независимый повторный аудит, Round 3

Дата: 2026-09-18  
Проверяемый статус разработки: `READY FOR RE-AUDIT — ROUND 3`  
Итоговый статус аудита: **REJECTED — critical issues**

## 1. Краткий итог

Заявленные исправления строгих physical RHS, прежнего большого-cost сценария и запрета Stage 3 повышать найденную Stage 2 стоимость подтверждены на контрпримерах Round 2. Annual и storage excess равны `0 t`; однородные decision costs до `1e17 EUR` решаются; прежний разрыв `5e-7 EUR` между Stage 2 и Stage 3 устранён.

Однако новый способ нормализации стоимости не обеспечивает заявленную Stage 2 оптимальность на всём разрешённом диапазоне входов. Один дорогой допустимый вариант задаёт общий scale, после чего разница между двумя реально конкурирующими графиками становится меньше численного разрешения CBC. В независимо рассчитанном сценарии программа 10/10 раз возвращает `optimal`, но выбирает график примерно на `10,000 EUR` дороже строгого optimum при том же максимальном capture. Это дефект основной математической цели, а не только отображения или Stage 3.

Кроме того, project suite не воспроизвёл заявленные `45/45`: чистый запуск дал `44 PASS / 1 FAIL`. Падает старый wall-clock timeout test, который запрещает законный исход `optimal`, если CBC успел решить модель за `0.1 s`. Production status в этом запуске согласован; это LOW-дефект тестового gate.

## 2. Severity counts

| Severity | Количество |
| --- | ---: |
| BLOCKER | 0 |
| HIGH | 1 |
| MEDIUM | 0 |
| LOW | 1 |
| INFO | 0 |

## 3. Статус дефектов Round 2

| ID | Статус Round 3 | Независимое доказательство |
| --- | --- | --- |
| `CCS-R2-001` | CLOSED | Большие annual/storage контрпримеры выбирают строго допустимые графики; превышение `0 t`; RHS больше не расширяются относительным допуском. |
| `CCS-R2-002` | FIXED FOR REPORTED CASE / SUPERSEDED | Известный однородный сценарий `2e16 EUR` и matrix до `1e17 EUR` проходят. Расширенный mixed-scale сценарий выявил новый ложный cost optimum — `CCS-R3-001`. |
| `CCS-R2-003` | CLOSED | Прежний малый сценарий сохраняет `0.0020005 EUR`; Stage 3 не увеличивает доказанную Stage 2 стоимость. |
| `CCS-R2-004` | OPEN | Integration evidence теперь принимает корректные timeout outcomes, но старый `tests/test_round2_regressions.py` всё ещё требует обязательного timeout и ломает полный suite на быстром хосте. См. `CCS-R3-002`. |

Все более ранние `CCS-AUDIT-*` и `CCS-REAUDIT-*` были повторно покрыты неизменёнными runtime/UI/adversarial harness-ами: новых регрессий в этих сценариях не найдено.

## 4. Новые подтверждённые дефекты

### CCS-R3-001

**Severity:** HIGH  
**Категория:** MODEL / COST / SOLVER / FLOATING POINT / DOCUMENTATION  
**Файл и место:** `optimizer.py`, `prepare_model_data()` строки 191–196, `_cost_expression()` строки 236–242, `solve_optimization()` Stage 2/3 строки 474–560; `OPTIMIZATION_LOGIC.md` строки 31, 84 и 98.

**Описание**  
Общий положительный scale действительно сохраняет порядок решений в точной математике, но не гарантирует его сохранение в CBC. Scale выбирается только по максимальному decision cost. При широком диапазоне коэффициентов разность стоимости двух конкурирующих сумм становится численно неразличимой. CBC объявляет более дорогое решение `Optimal Solution Found`; Python проверяет только равенство его raw cost тому же ошибочно принятому Stage 2 результату. Поэтому ни Stage 3 constraint, ни one-ULP post-check не обнаруживают потерянный Stage 2 optimum.

**Как воспроизвести**

Система:

- horizon `2`, start year `2025`;
- annual capacity `100,000 Mt/y`;
- storage `300,000 Mt`;
- minimum duration `1`, efficiency `1`.

Предприятия (все значения находятся внутри опубликованных bounds):

| ID | Flow, Mt/y | Cost, EUR/t | Life, y |
| ---: | ---: | ---: | ---: |
| 1 | 100,000 | 1.0 | 1 |
| 2 | 100,000 | 2.0 | 1 |
| 3 | 100,000 | 1.0000001 | 2 |
| 4 | 100,000 | 1,000,000 | 2 |

Запустить:

```powershell
python audit_evidence\round3_independent_checks.py
```

Ручной расчёт для Stage 1 optimum `200,000 Mt`:

- график A: plant 3 стартует в year 1 и работает два года; cost = `200,000 × 1e6 × 1.0000001 = 200,000,020,000 EUR`;
- график B: plant 1 в year 1 и plant 3 в year 2; cost = `100,000 × 1e6 × 1 + 100,000 × 1e6 × 1.0000001 = 200,000,010,000 EUR`.

График B строго дешевле на `10,000 EUR` при том же capture. Plant 4 допустим, но слишком дорог; его decision cost задаёт `cost_scale_euro = 200,000,000,000`. Нормализованная разница A/B становится только `5e-8`.

**Фактическое поведение**  
Во всех 10 независимых повторах status = `optimal`; Stage 2 minimum и final cost = `200,000,020,000.00003 EUR`; выбран только plant 3 со стартом в year 1. Неверная стоимость уже возникает на Stage 2, поэтому Stage 3 точно фиксирует неверный target. Малый вариант того же дефекта также стабильно возвращает `0.002001 EUR` вместо `0.0020005 EUR`.

**Ожидаемое поведение**  
Stage 2 должен выбрать plant 1/year 1 + plant 3/year 2 и вернуть `200,000,010,000 EUR`, либо заранее отклонить сочетание коэффициентов как numerically unsupported. Нельзя маркировать доказанным `optimal` решение, для которого существует вручную проверяемый более дешёвый график с тем же Stage 1 capture.

**Причина**  
Нормализация ограничивает максимальный coefficient, но не контролирует минимальный различимый objective gap и динамический диапазон конкурирующих линейных комбинаций. Разница `5e-8` normalized units оказывается ниже фактического разрешения оптимизации CBC. Raw-EUR post-check сравнивает Stage 3 только с найденным CBC Stage 2 schedule, а не с истинным optimum.

**Предлагаемое исправление**  
Задать поддерживаемую денежную дискретность и решать Stage 2 в целых денежных units с заранее доказанным безопасным диапазоном, либо использовать solver/формулировку с exact/integer objective semantics. Если гарантировать это для текущих bounds нельзя, до PuLP вычислять numeric conditioning и отклонять модель понятной validation error. Одного scale по max coefficient недостаточно. Regression suite должен содержать mixed-scale портфель, где дорогой невыбранный вариант задаёт scale, а два дешёвых графика отличаются на малую normalized, но материальную raw-EUR сумму.

### CCS-R3-002

**Severity:** LOW  
**Категория:** TESTING / PERFORMANCE / SOLVER  
**Файл и место:** `tests/test_round2_regressions.py`, `SolverStatusRegressionTests.test_real_cbc_short_timeout_is_never_reported_optimal()`, строки 268–290; `DEVELOPMENT_REPORT_ROUND3.md`, строка 25.

**Описание**  
Полный project suite по-прежнему содержит timing-dependent assertion: при лимите `0.1 s` он разрешает только `feasible_not_proven_optimal` или `no_solution` и запрещает `optimal`. На текущем чистом хосте CBC успел доказать все три stages, поэтому корректный production outcome ломает suite.

**Как воспроизвести**

```powershell
python -m unittest discover -s tests -v
```

**Фактическое поведение**  
`Ran 45 tests`; `FAILED (failures=1)`. Падающий test получает `OptimizationStatus.OPTIMAL`; diagnostics показывают `PuLP=Optimal`, `solution=Optimal Solution Found` для stages. Результат чистого запуска: `44 PASS / 1 FAIL`, а не заявленные `45/45`.

**Ожидаемое поведение**  
Real-timeout smoke принимает все внутренне согласованные исходы: доказанный `optimal`, feasible-unproven с incumbent или `no_solution` без incumbent. Детерминированная проверка mapping должна подменять solver status, а не предполагать, что конкретный хост не успеет решить модель.

**Причина**  
Тест связывает correctness с wall-clock performance и скоростью конкретного запуска. Round 3 исправил отдельный integration harness, но не этот test в основном suite.

**Предлагаемое исправление**  
Разрешить `OPTIMAL` при `LpSolutionOptimal`, сохранив assertions согласованности status/solution. Для обязательного timeout использовать deterministic mock/solution-file fixture. Performance outcome оставить benchmark-метрикой без жёсткого ожидания incumbent за фиксированное время.

## 5. Независимые результаты тестирования

| Test ID | Проверка | Input | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- |
| R3-ENV-001 | Clean install | Python 3.12.14 + exact `requirements.txt` | Install | Installed | PASS |
| R3-ENV-002 | Dependency consistency | `pip check` | No broken requirements | No broken requirements | PASS |
| R3-SUITE-001 | Project suite | unittest discovery | 45 pass | 44 pass, 1 fail | FAIL |
| R3-RUNTIME-001 | Runtime harness | Полная матрица | 69 PASS, 1 tie warning | 69 PASS, 1 WARNING | PASS |
| R3-UI-001 | UI AppTest | 11 сценариев | 11 pass | 11 pass | PASS |
| R3-ADV-001 | Adversarial harness | 7 regressions | 7 pass | 7 pass | PASS |
| R3-ORACLE-001 | Brute-force oracle | 30 tiny random models | Exact objectives match | 30/30 match | PASS |
| R3-CAP-001 | Strict annual capacity | Round 2 large-limit counterexample | Excess 0 t | Excess 0 t | PASS |
| R3-STOR-001 | Strict cumulative storage | Round 2 large-limit counterexample | Excess 0 t | Excess 0 t | PASS |
| R3-COST-001 | Large homogeneous costs | Decision costs through `1e17 EUR` | Feasible optimum | Optimal | PASS |
| R3-STAGE3-001 | Exact Stage 2 target | Prior `5e-7 EUR` counterexample | No cost increase | `0.0020005 EUR`, increase 0 | PASS |
| R3-COST-002 | Mixed cost dynamic range, small | Scale set by unused expensive option | `0.0020005 EUR` | `0.002001 EUR`, status optimal | FAIL |
| R3-COST-003 | Mixed cost dynamic range, material | Four plants above; exact manual oracle | `200,000,010,000 EUR` | `200,000,020,000.00003 EUR` | FAIL |
| R3-REPEAT-001 | Повторяемость нового дефекта | Material scenario ×10 | Correct minimum each run | Wrong result 10/10 | FAIL |
| R3-TIMEOUT-001 | Real CBC timeout contract | `200×50`, bounded runtime | Internally consistent status | Correct `optimal` on this host | PASS |
| R3-SERVER-001 | Streamlit server | Headless port 8767 | Health/root 200 | `200 ok`, root 200 | PASS |
| R3-COMPILE-001 | Compile gate | Production/tests/evidence | Success | Success | PASS |
| R3-WORD-001 | Native Word insertion | Fresh Round 3 SVG | Insert/reopen | Не выполнялось | NOT TESTED |

## 6. UI, exports, документация и зависимости

- Streamlit AppTest прошёл `11/11`: пустой портфель, Unicode/HTML-like/long name, charts, stale-state invalidation, malformed session state, duplicate labels и controlled errors остаются исправными.
- Headless Streamlit server вернул `/_stcore/health = 200 ok` и root HTTP `200`; процесс после проверки остановлен.
- Adversarial checks подтвердили CP1251 CLI, `1e-9 Mt`, solver-status mapping, huge integer, duplicate parameters, derived max CO₂ и `30/30` brute-force oracle на прежнем узком генераторе.
- Exact dependency pins установились с нуля; `pip check` и compile-all прошли.
- `README.md`/`OPTIMIZATION_LOGIC.md` корректно описывают формулы, но утверждение, что общий положительный scale сохраняет cost ordering, верно только в точной арифметике и не выполняется в фактическом CBC решении `CCS-R3-001`.
- Native Word Round 3 не выполнялся. SVG path покрыт AppTest/регрессиями, а `chart_export.py` имеет SHA-256 `59729FA126DA7C47D1629D095714F6B5458F44AE745ED1A7500A35773FCB1B7F`; это не заменяет новый нативный Word gate.

## 7. Baseline и неизменность заданий

- `AUDIT_TASK.md`: `402AD1BEA13FD5C8B86638CBEB4CFE120E69A4E58C7D73123E745F16D58C1E63`;
- `DEVELOPMENT_TASK.md`: `8E8EA640FC7677346BE9A339B2BCA9252ECDE30ED8A46A16553E3F7D922AF1E5`;
- `DEVELOPMENT_TASK_ROUND2.md`: `269532DB620A2AB2FF98B34DE22C456252B1066BAEDE316FDCC657C52183FA71`;
- `DEVELOPMENT_TASK_ROUND3.md`: `11D5CD978CF52124113CA191CAC537530451640DE207D4AF49ED641F96BD4CAC`.

Production-код в ходе независимого аудита не изменялся. Добавлены только audit evidence `audit_evidence/round3_independent_checks.py`, настоящий отчёт и обновление журнала аудита.

## 8. Непроверенные части и остаточные риски

- `NOT TESTED`: повторная нативная вставка свежего SVG в Microsoft Word в Round 3.
- Не выполнен exhaustive benchmark на максимальных `100,000` binary decisions; `200×50` остаётся smoke/timeout проверкой.
- `30/30` brute-force oracle использует малые целочисленные costs и поэтому не покрывает широкий mixed-scale диапазон, выявивший `CCS-R3-001`.
- При полностью равных capture/cost/start aggregate identity предприятия остаётся намеренно не заданной; это документированное ограничение, не новый дефект.
- Даже после исправления нужен numeric stress matrix по отношению max/min decision cost и по минимальному pairwise objective gap, а не только sweep абсолютного максимума.

## 9. Финальное заключение

**REJECTED — critical issues**

Основание: `CCS-R3-001` нарушает второй бизнес-приоритет модели — минимизацию capture cost после сохранения максимального CO₂ — и при этом выдаёт неверному решению статус `optimal`. Ошибка воспроизводится на полностью допустимых данных и даёт материальную разницу около `10,000 EUR`. Поэтому проекту нельзя присвоить `ACCEPTED`, несмотря на исправление физических RHS и прежних однородных large-cost сценариев.

