# CCS Hub Optimization Tool — независимый повторный аудит, Round 2

Дата: 2026-09-18  
Проверяемый статус разработки: `READY FOR RE-AUDIT — ROUND 2`  
Итоговый статус аудита: **REJECTED — critical issues**

## 1. Краткий итог

Все семь дефектов предыдущего re-audit (`CCS-REAUDIT-001..007`) исправлены в заявленных сценариях. Независимо воспроизведены `39/39` project tests, `69 PASS + 1 WARNING` runtime, `11/11` UI AppTest, `7/7` adversarial checks и `30/30` brute-force oracle.

Однако расширенная проверка численных границ выявила три дефекта production-модели:

- относительный tolerance фактически расширяет physical annual/storage limits; на допустимых больших значениях подтверждены превышения на 5 и примерно 500 тонн, а post-processing скрывает их;
- валидный и заведомо feasible сценарий с документированными большими costs получает ложный CBC `Infeasible` на Stage 2;
- Stage 3 снова может выбрать более раннее, но строго более дорогое решение и маркировать его `optimal`.

Также подтверждена timing-зависимость отдельного `0.8 s` evidence harness. Это дефект теста, а не solver-status mapping production-кода.

## 2. Severity counts

| Severity | Количество |
| --- | ---: |
| BLOCKER | 0 |
| HIGH | 2 |
| MEDIUM | 1 |
| LOW | 1 |
| INFO | 0 |

## 3. Статус семи дефектов Round 1

| ID | Статус Round 2 | Независимое доказательство |
| --- | --- | --- |
| CCS-REAUDIT-001 | CLOSED | CLI с Unicode/CJK/emoji под CP1251 завершился без `UnicodeEncodeError`, output создан. |
| CCS-REAUDIT-002 | CLOSED | `1e-9 Mt` выбран как положительные `1e-9 Mt`; free capacity/storage больше не обнуляются ошибочно. |
| CCS-REAUDIT-003 | CLOSED | `LpStatus=Optimal` + `LpSolution=Solution Found` преобразуется в `feasible_not_proven_optimal`; реальный timeout sweep подтвердил mapping. |
| CCS-REAUDIT-004 | CLOSED | 400-значительный integer даёт контролируемую validation error и CLI exit 2 без traceback. |
| CCS-REAUDIT-005 | CLOSED | Одинаковые и конфликтующие duplicate `SystemParameters` rows отклоняются с номерами строк. |
| CCS-REAUDIT-006 | CLOSED | `max_co2_mt` убран из UI input, legacy value нормализуется к `flow × life`. |
| CCS-REAUDIT-007 | CLOSED | Late-start Hub Load chart имеет domain `[2025, 2026]`; нулевой первый год сохранён, SVG buttons созданы. |

## 4. Новые подтверждённые дефекты

### CCS-R2-001

**Severity:** HIGH  
**Категория:** MODEL / NUMERICAL / CO2 / UI / EXPORT  
**Файл и место:** `optimizer.py`, `_constraint_tolerance()` строки 114–118; `_add_core_constraints()` строки 244–273; `_solution_invariant_error()` строки 373–394; `generate_results()` строки 698–734; `analytics.py`, `build_result_analytics()` строки 46–51.

**Описание**  
Относительный tolerance `abs(limit) × 1e-11` добавляется непосредственно к annual hub и cumulative storage RHS. Поэтому это не только допуск сравнения: он расширяет физически допустимое множество. Тот же расширенный limit принимается post-solve, после чего отрицательный remainder и превышенный yearly load молча clamp-ятся к нулю/лимиту. Summary, yearly tables, графики и exports могут описывать разные объёмы.

**Как воспроизвести**

1. Annual case: horizon `1`, hub `1,000,000 Mt/y`, storage `2,000,000 Mt`, efficiency `1`; 10 plants по `100,000 Mt/y` и один plant `0.000005 Mt/y`, life `1`, cost `1 EUR/t`.
2. Storage case: horizon/min duration/life `100`, hub `1,000,000 Mt/y`, storage `90,000,000 Mt`; 9 plants по `100,000 Mt/y` и один `0.000005 Mt/y`, cost `1 EUR/t`.
3. Запустить `python audit_evidence/round2_independent_checks.py`.

**Фактическое поведение**

- annual: status `optimal`, выбраны все 11 plants, physical load `1,000,000.000005 Mt/y`, то есть превышение примерно `5.000038 t`; yearly result показывает ровно `1,000,000 Mt/y`, summary capture — `1,000,000.000005 Mt`;
- storage: status `optimal`, storage used `90,000,000.0005 Mt`, превышение примерно `499.994 t`, storage remaining показан как `0`.

**Ожидаемое поведение**  
Ни annual capacity, ни storage не превышаются выбранным schedule. Если solver вернул schedule за строгим limit, результат должен быть отклонён как numerical error/fallback, а не скрыт presentation clamp-ом. Все представления результата должны совпадать.

**Причина**  
Relative tolerance масштабируется до `10 t` при hub limit `1,000,000 Mt/y` и до `900 t` при storage `90,000,000 Mt`; он используется как business slack в MILP и validation.

**Предлагаемое исправление**  
Не добавлять scale-relative tolerance к RHS. Оставить строгий tonne-scaled limit; использовать небольшой абсолютный solver/post-check tolerance, ограниченный величиной существенно меньше минимального supported quantum `0.001 t`. Для post-solve всегда пересчитывать raw physical load/storage и при превышении выдавать `numerical_error` либо возвращать доказанное строго feasible решение. Не clamp-ить raw used/load так, чтобы summary и yearly данные расходились.

### CCS-R2-002

**Severity:** HIGH  
**Категория:** MODEL / COST / RANGE / SOLVER  
**Файл и место:** `validation.py`, численные bounds строки 19–28; `optimizer.py`, `_cost_expression()` строки 228–232 и Stage 2 строки 471–489.

**Описание**  
Диапазоны input допускают objective coefficients порядка `1e16–1e17 EUR`, но cost expression не нормализован. CBC ложно объявляет заведомо feasible Stage 2 `Infeasible`.

**Как воспроизвести**

- horizon `2`, hub `10,000 Mt/y`, storage `100,000 Mt`, min duration `1`, efficiency `1`;
- три plants с flow `10,000 Mt/y`, cost `1,000,000 EUR/t`; life: `1`, `1`, `2`;
- известный feasible schedule: plant 1 в year 1 и plant 3 в year 2; capture `20,000 Mt`, total cost `2e16 EUR`;
- запустить `python audit_evidence/round2_independent_checks.py`.

**Фактическое поведение**  
Stage 1 доказывает optimum `20,000 Mt`. Stage 2 возвращает `Infeasible / No Solution Exists`; API не возвращает результат. Sweep показал PASS при single-start cost до `1e14 EUR` и ложный `Infeasible` при `1e16` и `1e17 EUR`.

**Ожидаемое поведение**  
Любая комбинация внутри опубликованных bounds либо корректно решается, либо заранее отклоняется понятной validation error как numerically unsupported. Feasible scenario не должен называться infeasible.

**Причина**  
CO2 rows были масштабированы, но денежная objective/constraint остаётся в raw EUR с очень большими коэффициентами; заявленные input maxima не согласованы с устойчивым диапазоном CBC.

**Предлагаемое исправление**  
Нормализовать денежную objective и Stage 3 cost target общим положительным scale (например, к миллионам/миллиардам EUR или относительно max coefficient), сохраняя raw EUR только для Python recomputation/reporting. Добавить boundary matrix по произведению `flow × years × cost × 1e6`. Альтернатива — существенно сузить documented input bounds и отклонять unsupported total cost до PuLP.

### CCS-R2-003

**Severity:** MEDIUM  
**Категория:** MODEL / COST / FLOATING POINT / DOCUMENTATION  
**Файл и место:** `optimizer.py`, `_cost_tolerance()` строки 110–111 и Stage 3 строки 544–579; `README.md` строки 7–9; `OPTIMIZATION_LOGIC.md` строки 87–95.

**Описание**  
Stage 3 получает constraint `cost3 <= stage2_cost + tolerance`. Это разрешает tie-breaker обменять доказанный minimum cost на более ранний старт, хотя интерфейс и документация обещают strict lexicographic ordering.

**Как воспроизвести**

- horizon `2`, hub `1 Mt/y`, storage `10 Mt`, efficiency `1`;
- short cheap: flow `1`, cost `1e-9 EUR/t`, life `1`;
- short expensive: flow `1`, cost `2e-9 EUR/t`, life `1`;
- long slightly dearer: flow `1`, cost `1.0005e-9 EUR/t`, life `2`.

**Фактическое поведение**  
Stage 2 minimum cost = `0.0020005 EUR` для `(short cheap, year 1) + (long, year 2)`. Stage 3 выбирает только long в year 1, final cost `0.002001 EUR`, то есть дороже на `5e-7 EUR`, и возвращает `optimal`.

**Ожидаемое поведение**  
Stage 3 рассматривает только решения с тем же минимальным monetary cost; иначе сохраняется Stage 2 schedule. Даже малое расхождение не должно называться тем же lexicographic optimum.

**Причина**  
Tolerance используется как допустимое ухудшение objective, а не только для проверки binary-float representation.

**Предлагаемое исправление**  
После нормализации cost использовать exact Stage 2 target в MILP. При post-check принимать Stage 3 только если recomputed cost не превышает Stage 2 result (кроме ULP-level representation); иначе возвращать Stage 2 schedule. Добавить этот контрпример в regression suite.

### CCS-R2-004

**Severity:** LOW  
**Категория:** TESTING / PERFORMANCE / SOLVER  
**Файл и место:** `audit_evidence/round2_timeout_integration.py`, строки 32 и 42–53.

**Описание**  
Harness считает PASS только если CBC обязательно найдёт incumbent за `0.8 s`. Это зависит от cold/warm state и нагрузки хоста; корректный `no_solution` ошибочно делает evidence script красным.

**Как воспроизвести**  
В clean environment первый запуск дал `no_solution`, exit `1`; последующий sweep того же `200×50`, `9,200` decisions дал `feasible_not_proven_optimal` за `0.8 s`.

**Фактическое поведение**  
Один и тот же корректный production mapping приводит к PASS или FAIL evidence harness в зависимости от того, найден ли incumbent до wall-clock timeout.

**Ожидаемое поведение**  
Integration test должен принимать оба корректных исхода — `no_solution` без incumbent и `feasible_not_proven_optimal` с incumbent — и падать только при ошибочной маркировке unproven solution как `optimal` или при несогласованности solution/status.

**Причина**  
Тест проверяет timing outcome, а не semantic status contract.

**Предлагаемое исправление**  
Сохранить deterministic solution-file contract test; real-CBC test формулировать как invariant над status/incumbent. Performance measurement вынести в отдельный benchmark без pass/fail по обязательному наличию incumbent за фиксированное время.

## 5. Независимые результаты тестирования

| Test ID | Проверка | Input | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- |
| R2-ENV-001 | Clean install | Python 3.12.14 + exact requirements | Install | Installed | PASS |
| R2-ENV-002 | Dependency consistency | `pip check` | No broken requirements | No broken requirements | PASS |
| R2-SUITE-001 | Project suite | unittest discovery | 39 pass | 39 pass | PASS |
| R2-RUNTIME-001 | Runtime harness | Full harness | 69 PASS, 1 tie warning | 69 PASS, 1 WARNING | PASS |
| R2-UI-001 | UI AppTest | Full harness | 11 pass | 11 pass | PASS |
| R2-ADV-001 | Seven Round 2 regressions | Adversarial harness | 7 pass | 7 pass | PASS |
| R2-ORACLE-001 | Exact enumeration | 30 random tiny MILP | Same capture/cost/start aggregate | All match | PASS |
| R2-CP1251-001 | Unicode CLI | CJK/emoji name, CP1251 | Controlled success | Exit 0, output created | PASS |
| R2-TINY-001 | Minimum supported capture | `1e-9 Mt` | Positive selection | `1e-9 Mt` selected | PASS |
| R2-STATUS-001 | Synthetic CBC status | `Optimal` + `Solution Found` | Unproven feasible | Correct mapping | PASS |
| R2-STATUS-002 | Real CBC timeout | `200×50`, `0.8 s` | Never false optimal | `no_solution` cold; feasible-unproven warm | PASS |
| R2-HUGE-001 | Huge JSON integer | 400 digits | Controlled error | ValueError/exit 2, no traceback | PASS |
| R2-XLSX-001 | Duplicate parameters | Same/conflicting rows | Reject | Rejected with rows | PASS |
| R2-DERIVED-001 | Legacy max CO2 | Contradictory `max_co2_mt` | Normalize | Normalized; hidden in UI | PASS |
| R2-HUB-001 | Late-start chart data | 2025 zero, 2026 load | Both years | Domain `[2025, 2026]` | PASS |
| R2-SVG-001 | Actual AppTest SVG path | Late-start Unicode chart | Export controls created | Four SVG buttons, no app error | PASS |
| R2-SERVER-001 | Streamlit startup | Headless port 8766 | HTTP 200 | HTTP 200 | PASS |
| R2-CAP-001 | Strict annual capacity | Limit `1,000,000`, +5 t candidate | No exceed | +5.000038 t selected; output clamped | FAIL |
| R2-STOR-001 | Strict cumulative storage | Limit `90,000,000`, +500 t candidate | No exceed | +499.994 t selected; remaining 0 | FAIL |
| R2-CONSIST-001 | Summary/yearly consistency | One-year capacity case | Same captured/load total | Summary exceeds yearly load by 5 t | FAIL |
| R2-COST-001 | Large documented cost | Single-start `1e16 EUR` | Feasible optimum | Stage 2 `Infeasible` | FAIL |
| R2-STAGE3-001 | Strict cost lexicography | Cost gap `5e-7 EUR` | Keep Stage 2 minimum | Earlier, more expensive Stage 3 | FAIL |
| R2-TIMEHARNESS-001 | Fixed `0.8 s` evidence claim | Cold/warm runs | Stable semantic test | PASS/FAIL depends on incumbent timing | WARNING |
| R2-COMPILE-001 | Compile | Production/tests/evidence | Success | Success | PASS |
| R2-WORD-001 | Native Word insertion | Fresh Hub Load SVG | Insert/reopen | Native app unavailable | NOT TESTED |

## 6. UI, export и документация

- Streamlit state invalidation, partial state handling, duplicate labels, empty portfolio, no-start message и feasible-unproven presentation остаются зелёными.
- Новый full-horizon Hub chart фактически формируется без exception; late-start zero year присутствует в Vega-Lite domain.
- SVG generation выполняется до создания download button, поэтому наличие всех четырёх SVG buttons в AppTest подтверждает успешную сериализацию новых chart objects.
- Word 16.0 повторно не проверен: native surface отсутствовал. Предыдущий re-audit подтверждал Word insertion для того же неизменённого `chart_export.py`, но новый Hub chart не был повторно вставлен в Word.
- Документация теперь правильно описывает units, derived `max_co2_mt`, timeout statuses и скрытые business assumptions. Но утверждения, что numeric tolerances «не являются business relaxations» и что Stage 3 сохраняет cost, противоречат `CCS-R2-001` и `CCS-R2-003`.

## 7. Непроверенные части и остаточные риски

- `NOT TESTED`: нативная вставка именно нового Hub Load SVG в Microsoft Word в Round 2; native apps отсутствовали в доступном computer-use inventory.
- Не выполнялся exhaustive worst-case benchmark для всех `100,000` разрешённых decision variables; `200×50` проверялся как timeout smoke.
- Arbitrary identity при полностью равных capture/cost/start aggregate остаётся ожидаемо недетерминированной; интерфейс теперь не обещает приоритет по identity.
- Даже после исправления найденных проблем останутся обычные solver/host/version risks; boundary tests должны выполняться на pinned PuLP/CBC и на всех поддерживаемых Python/Windows конфигурациях.

## 8. Финальное заключение

**REJECTED — critical issues**

Основание: два HIGH напрямую нарушают физическую допустимость и корректную классификацию feasible scenario, а MEDIUM нарушает заявленную лексикографическую минимизацию стоимости. Зелёные текущие suites не покрывают эти масштабные численные контрпримеры.

Production-код в ходе аудита не изменялся. Созданы только audit evidence, progress и настоящий отчёт.
