# CCS Hub Optimization Tool — независимый повторный аудит Round 5

Дата: 2026-09-18  
Статус разработчика на входе: `READY FOR RE-AUDIT — ROUND 5`  
Итог независимого аудита: **ACCEPTED**

## 1. Резюме

Оба замечания Round 4 независимо перепроверены и закрыты:

- `CCS-R4-001` — общий monotonic deadline действительно применяется ко всему `solve_optimization()`, а не заново к каждому CBC-вызову;
- `CCS-R4-002` — документация Stage 2 теперь соответствует production-коду: нормализованный objective используется только для conditioning, а минимум стоимости доказывается exact integer / digitwise моделью.

Новых подтверждённых дефектов не найдено. Все проверенные математические, численные, validation, CLI, UI, export и stale-state регрессии прошли. Финальный статус основан не на developer report, а на новом clean environment, полном project suite, независимых harness-ах, oracle-проверках, реальном CBC performance probe и дополнительных детерминированных deadline-boundary тестах.

Активные замечания по severity:

| Severity | Количество |
| -------- | ---------- |
| BLOCKER | 0 |
| HIGH | 0 |
| MEDIUM | 0 |
| LOW | 0 |
| INFO | 0 |

Известное `WARNING` о выборе identity среди полностью равнозначных предприятий не является дефектом: после всех трёх критериев модель не задаёт четвёртый приоритет, и это явно описано в `OPTIMIZATION_LOGIC.md`.

## 2. Независимость, неизменность заданий и scope

Production-код в ходе аудита не изменялся. Добавлен только независимый evidence-файл `audit_evidence/round5_independent_checks.py`, настоящий отчёт и записи в `AUDIT_PROGRESS.md`.

Контрольные SHA-256:

| Файл | SHA-256 |
| ---- | ------- |
| `AUDIT_TASK.md` | `402AD1BEA13FD5C8B86638CBEB4CFE120E69A4E58C7D73123E745F16D58C1E63` |
| `DEVELOPMENT_TASK.md` | `8E8EA640FC7677346BE9A339B2BCA9252ECDE30ED8A46A16553E3F7D922AF1E5` |
| `DEVELOPMENT_TASK_ROUND2.md` | `269532DB620A2AB2FF98B34DE22C456252B1066BAEDE316FDCC657C52183FA71` |
| `DEVELOPMENT_TASK_ROUND3.md` | `11D5CD978CF52124113CA191CAC537530451640DE207D4AF49ED641F96BD4CAC` |
| `DEVELOPMENT_TASK_ROUND4.md` | `463D3E62492C2B83AAECBC13A7F24750C484F17CB8CC65C8B12169690C63DF28` |
| `DEVELOPMENT_TASK_ROUND5.md` | `383893AFD255A8645C32D39A3F428C561B16B851603DC4E1A589AA5292B5116E` |
| `optimizer.py` | `B1806B6C0955DDDA24ADC6EA5592C873ADEB3FE0DA8350EBCBE60114552C11E7` |
| `chart_export.py` | `59729FA126DA7C47D1629D095714F6B5458F44AE745ED1A7500A35773FCB1B7F` |

Каталог не является Git checkout, поэтому scope контролировался содержимым, task hashes, production hashes и hygiene scan, а не `git diff`.

## 3. Проверка исправлений Round 4

### CCS-R4-001 — CLOSED

Severity в Round 4: `MEDIUM`  
Категория: `PERFORMANCE / SOLVER / UI`

Проверенные места:

- `optimizer.py`, `solve_optimization()`, строки 620–629 — создаётся один `workflow_deadline`;
- `optimizer.py`, `run_solver()`, строки 636–653 — перед каждым CBC-вызовом вычисляется остаток времени, а при `remaining_seconds <= 0` `_solve()` не вызывается;
- `optimizer.py`, `interpret_solver_termination()`, строки 461–480 — внутреннее deadline-событие отображается как `no_solution`, а не как `solver_error`;
- `optimizer.py`, `deadline_fallback()`, строки 674–702 — incumbent проходит post-solve physical verification до возврата;
- ветви после Stage 1, conditioning, digitwise Stage 2 и Stage 2 перед Stage 3 используют контролируемые fallback-состояния.

Независимые boundary-сценарии:

1. Deadline истёк до первого CBC-вызова: `_solve()` вызван `0` раз, результат `no_solution`, solution отсутствует.
2. Deadline истёк до conditioning: только Stage 1 CBC-вызов, возвращён проверенный maximum-capture incumbent со статусом `feasible_not_proven_optimal`.
3. Deadline истёк посреди digitwise Stage 2: CBC получил остатки `1.0`, `0.7`, `0.4`, `0.10000000000000009`; после исчерпания новый CBC-вызов не выполнен; возвращён лучший проверенный maximum-capture incumbent.
4. Deadline истёк перед Stage 3: Stage 1 и Stage 2 доказаны, Stage 3 не запущен, возвращён точный Stage 2 optimum как `feasible_not_proven_optimal`.
5. `0`, `-1`, `NaN`, `inf`, `-inf` для явного budget отклоняются контролируемым `ValueError` до CBC.

Реальный CBC probe:

- небольшой digitwise сценарий: `15` CBC-вызовов, каждый следующий лимит меньше предыдущего, общий wall time `1.213 s` при budget `60 s`, итог `optimal`;
- `200 × 50`, `9,200` binary decisions, budget `2 s`: один CBC-вызов с переданным остатком около `0.75 s`, wall time `2.143 s`, итог `feasible_not_proven_optimal` с проверенным incumbent.

Наблюдаемый небольшой wall-clock overrun не является повторением дефекта: CBC process startup, LP serialization и teardown не прерываются OS-level hard kill и явно описаны в документации. Новые CBC-вызовы после deadline не стартуют.

### CCS-R4-002 — CLOSED

Severity в Round 4: `LOW`  
Категория: `DOCUMENTATION / MODEL`

`OPTIMIZATION_LOGIC.md:78–90` теперь корректно разделяет:

- direct GCD-reduced exact integer objective;
- normalized conditioning pass только для получения feasible upper bound;
- исключение individually costlier positive decisions;
- exact base-1000 digitwise minimization от старшего разряда к младшему;
- exact Decimal post-solve verification.

`README.md:83–85`, `OPTIMIZATION_LOGIC.md:117` и `USER_MANUAL.md:126` согласованно описывают один общий 60-секундный workflow budget. Поиск прежнего утверждения о normalized Stage 2 как окончательном monetary objective результатов не дал.

## 4. Математическая и численная проверка

### Лексикографические приоритеты

- Stage 1 максимизирует только captured CO₂.
- Stage 2 сохраняет доказанный Stage 1 capture и минимизирует exact monetary cost.
- Stage 3 сохраняет exact Stage 2 cost и применяет earlier-start tie-break.
- Если все критерии совпадают, identity предприятия не определена; это не маскируется как отдельный business priority.

### Независимые oracle-проверки

- Legacy brute-force oracle: `30/30 PASS`.
- Exact-Decimal exhaustive oracle: `40/40 PASS`.
- Path coverage exact oracle: `24` digitwise, `8` coarse-pruned integer, `8` direct integer.
- Forced digitwise case: ожидаемые capture/cost/start sum полностью совпали.
- Digitwise Stage 3 tie: точная стоимость сохранена, выбран более ранний допустимый старт.
- Round 3 microscopic counterexample: `10/10 PASS`, optimum `0.0020005 EUR`.
- Round 3 material counterexample: `10/10 PASS`, optimum `200,000,010,000 EUR`.

### Physical constraints и единицы

- Annual capacity проверяется по каждому году.
- Storage ограничивает cumulative captured CO₂.
- В старых high-scale counterexamples превышение annual capacity и storage составило `0 t`.
- Public units остаются Mt/Mt/y, внутренние CO₂ coefficients для CBC масштабируются в tonnes.
- Стоимость пересчитывается как `EUR/t × captured Mt × 1,000,000`.
- Cost matrix до single-start total `1e17 EUR` прошла без ложного `Infeasible`.
- Stage 3 cost increase относительно Stage 2: `0 EUR`.
- Минимальная поддерживаемая величина `1e-9 Mt` сохраняется как `0.001 t`, а не округляется к нулю.

## 5. Validation, UI, CLI, export и state

Повторно покрыты:

- типы `int`, `float`, numeric strings, scientific notation, blank, `None`, `NaN`, `inf`, `-inf`, bool, list/dict, fractional integer, Unicode и surrounding whitespace;
- lower/upper bounds и значения непосредственно около границ;
- capture efficiency как однозначная доля `0..1`, а не процент `0..100`;
- horizon/lifetime/minimum-duration/start-window off-by-one случаи;
- нулевые и infeasible/no-start сценарии;
- duplicate IDs, duplicate names, duplicate Excel system rows;
- CP1251 CLI с emoji/CJK именами;
- huge JSON integer с контролируемой validation error;
- spreadsheet formula injection для CSV/XLSX;
- stale Streamlit state после изменения system parameters и последующего rerun;
- пустые/однострочные/длинные/Unicode/HTML-like labels;
- полный horizon в Hub Load, включая zero-load years;
- SVG export, Unicode, long labels, `labelLimit=1000` и intended opacity behavior;
- consistency summary/plant/yearly/export для capture и cost;
- solver statuses `optimal`, feasible-unproven, no-solution, infeasible/unbounded/status doubles и solver error.

Broad `except Exception` в production просмотрены вручную. В `data_io.py` cleanup block немедленно re-raise-ит исходную ошибку; остальные broad catches находятся на UI/file boundary и превращают неожиданные внешние ошибки в видимые пользователю сообщения. `except: pass` не найден.

## 6. Зависимости и воспроизводимость

Создано новое изолированное окружение Python `3.12.14`. `requirements.txt` установлен с нуля через package index.

Проверенные direct versions:

| Dependency | Version |
| ---------- | ------- |
| Streamlit | 1.55.0 |
| Pandas | 2.3.3 |
| PuLP | 3.3.0 |
| Altair | 6.0.0 |
| openpyxl | 3.1.5 |
| XlsxWriter | 3.2.9 |
| vl-convert-python | 1.9.0 |

`pip check`: `No broken requirements found`. Все обязательные imports прошли. Compile-all production/tests/evidence — PASS. Streamlit health и root URL из clean environment вернули `200`.

Примечание: direct dependencies зафиксированы, но `requirements.txt` не является полным lockfile транзитивных wheels. На дату аудита clean install воспроизводим; будущий transitive drift остаётся обычным operational risk.

## 7. Полнота исходного AUDIT_TASK.md

| Раздел | Результат | Основание |
| ------ | --------- | --------- |
| 1. Общая проверка проекта | PASS | imports, CLI, Streamlit, errors, consistency, compile/HTTP |
| 2. Типы данных | PASS | runtime validation matrix + adversarial/tests |
| 3. Диапазоны | PASS | validation matrix и boundary regressions |
| 4. Временная логика | PASS | manual/off-by-one matrix |
| 5. MILP | PASS | brute-force + exact-Decimal oracle, post-solve invariants |
| 6. Равнозначные решения | WARNING | identity не определена и явно документирована |
| 7. Infeasible cases | PASS | no-start/status harnesses |
| 8. Нулевые сценарии | PASS | runtime ZERO matrix и UI empty state |
| 9. Очень большие сценарии | PASS с ограничением | `200×50/9,200`; maximum `100,000` decisions не решался exhaustively |
| 10. Стоимость | PASS | exact Decimal/oracles/manual consistency |
| 11. CO₂ | PASS | tiny boundary, units, residual analytics, consistency |
| 12. Hub annual capacity | PASS | boundary/year matrix и `0 t` high-scale excess |
| 13. Storage capacity | PASS | cumulative cases и `0 t` high-scale excess |
| 14. Streamlit UI | PASS | `11/11` AppTest + HTTP smoke |
| 15. Таблицы | PASS | empty/single/many/duplicates/types/rounding harnesses |
| 16. Графики | PASS | AppTest chart datasets, zero years, labels, limits, opacity |
| 17. Экспорт | PASS / Word Round 5 NOT TESTED | SVG/XLSX/CSV/JSON regressions PASS; native Word не повторялся |
| 18. NaN/None/Infinity | PASS | validation and downstream harnesses |
| 19. Floating point | PASS | 0.1/0.2/0.3/edge capacity, strict RHS, tiny scale |
| 20. Повторяемость | PASS / documented warning | objectives stable; arbitrary equal identity allowed |
| 21. Ручные сценарии A–E | PASS | runtime `MAN-A..E` |
| 22. Негативные сценарии | PASS | adversarial/UI/validation/state checks |
| 23. Solver errors/statuses | PASS | semantic status tests + real CBC timeout |
| 24. Бизнес-логика | PASS | active periods, capacity/storage, capture efficiency, captured-only cost |
| 25. Документация/названия | PASS | Stage 2/deadline docs reconciled with code |
| 26. Скрытые предположения | PASS как documentation review | assumptions listed in README/logic docs; не defects |
| 27. Безопасность ввода | PASS | HTML-like names, spreadsheet injection, no path construction from names |
| 28. Статический анализ | PASS | manual scan, no bare pass/TODO/debug/local paths |
| 29. Зависимости | PASS | clean install/imports/pip check |
| 30. Итоговый отчёт | PASS | настоящий документ |
| 31. Таблица тестирования | PASS | раздел 8 |
| 32. Финальное заключение | PASS | раздел 10 |

## 8. Таблица результатов тестирования

| Test ID | Проверка | Input | Expected | Actual | Status |
| ------- | -------- | ----- | -------- | ------ | ------ |
| R5-ENV-001 | Clean install | новый Python 3.12.14 venv + `requirements.txt` | установка без скрытых local deps | установка завершена | PASS |
| R5-ENV-002 | Dependency consistency | clean venv | no broken requirements | `No broken requirements found` | PASS |
| R5-ENV-003 | Required imports/versions | 7 direct dependencies | imports + exact direct pins | `1.55.0/2.3.3/3.3.0/6.0.0/3.1.5/3.2.9/1.9.0` | PASS |
| R5-SUITE-001 | Project suite | `python -m unittest discover -s tests` | 49/49 | `Ran 49 tests`, `OK` | PASS |
| R5-RUN-001 | Runtime harness | full validation/model/export matrix | no FAIL | `69 PASS, 1 WARNING` | PASS |
| R5-RUN-002 | Equal optimum identity | identical plants | no undocumented priority | stable observed identity; priority not claimed | WARNING |
| R5-UI-001 | Streamlit AppTest | 11 UI/state scenarios | 11 PASS | 11 PASS | PASS |
| R5-ADV-001 | Adversarial harness | CP1251, huge int, tiny scale, status, duplicates, derived field, oracle | 7 PASS | 7 PASS | PASS |
| R5-ORACLE-001 | Legacy brute-force oracle | 30 tiny models | 30 matches | 30/30 | PASS |
| R5-ORACLE-002 | Exact-Decimal oracle | 40 randomized models | exact capture/cost/start match | 40/40 | PASS |
| R5-ORACLE-003 | Monetary path coverage | wide/pruned/direct costs | all 3 paths | 24/8/8 | PASS |
| R5-COST-001 | Forced digitwise optimum | wide exact integer cost | exact oracle match | exact match | PASS |
| R5-COST-002 | Digitwise Stage 3 tie | equal exact cost, different start | same cost, earlier start | exact match | PASS |
| R5-COST-003 | Microscopic Round 3 counterexample | optimum `0.0020005 EUR` | 10 stable exact matches | 10/10 | PASS |
| R5-COST-004 | Material Round 3 counterexample | optimum `200,000,010,000 EUR` | 10 stable exact matches | 10/10 | PASS |
| R5-COST-005 | Large-cost matrix | costs through `1e17 EUR` | no false infeasible | all optimal | PASS |
| R5-CO2-001 | High-scale annual RHS | exact capacity boundary | excess `0 t` | `0 t` | PASS |
| R5-CO2-002 | High-scale storage RHS | exact cumulative boundary | excess `0 t` | `0 t` | PASS |
| R5-CO2-003 | Minimum supported capture | `1e-9 Mt` | selected, not zeroed | selected as `0.001 t` | PASS |
| R5-STAGE3-001 | Exact cost preservation | prior counterexamples | cost increase `0` | `0 EUR` | PASS |
| R5-DEAD-001 | Deadline before Stage 1 | fake monotonic jumps beyond 1 s before CBC | no CBC, no_solution | 0 calls, no_solution | PASS |
| R5-DEAD-002 | Deadline before conditioning | digitwise model; expiry after Stage 1 | return verified Stage 1 incumbent | feasible-unproven, 1 call | PASS |
| R5-DEAD-003 | Deadline during digitwise | 1 s budget, +0.3 s per CBC | stop before next CBC, preserve incumbent | 4 decreasing limits, feasible-unproven | PASS |
| R5-DEAD-004 | Deadline before Stage 3 | expiry after proven Stage 2 | return exact Stage 2 solution | feasible-unproven, 2 calls | PASS |
| R5-DEAD-005 | Invalid explicit budgets | `0`, `-1`, `NaN`, `inf`, `-inf` | clear pre-CBC error | ValueError for all | PASS |
| R5-PERF-001 | Multi-pass deadline | digitwise 2 plants × horizon 100 | one shared budget | 15 decreasing call limits, `1.213 s` | PASS |
| R5-PERF-002 | Real large timeout | 200 plants × 50 years, 9,200 decisions, 2 s | controlled status within one workflow budget | 1 CBC, `2.143 s`, feasible-unproven | PASS |
| R5-DOC-001 | Stage 2 documentation | compare code/docs | integer/digitwise truth | reconciled | PASS |
| R5-DOC-002 | Deadline documentation | README/logic/manual | one workflow budget | reconciled | PASS |
| R5-CLI-001 | CP1251 Unicode | emoji/CJK plant | no crash, output created | exit 0 | PASS |
| R5-CLI-002 | Output safety | existing destination, no force | refuse overwrite | controlled nonzero exit | PASS |
| R5-VAL-001 | Huge integer | 400-digit JSON integer | controlled validation | ValueError/CLI exit 2, no traceback | PASS |
| R5-VAL-002 | NaN/None/Infinity/type matrix | system + plant fields | reject before PuLP | clear validation errors | PASS |
| R5-TIME-001 | Inclusive years/off-by-one | horizon/lifetime/min-duration edges | manual active-year counts | exact match | PASS |
| R5-ZERO-001 | Empty/zero/no-start cases | empty plants, zero-like invalid values | no crash/stale result | controlled result/error | PASS |
| R5-STATE-001 | Stale result invalidation | optimize, change capacity | old result removed | removed | PASS |
| R5-STATE-002 | Rerun after change | modified capacity | fresh controlled result | fresh result/error, no stale warning | PASS |
| R5-EXPORT-001 | SVG generation | charts, Unicode, long labels | valid SVG or isolated error | PASS | PASS |
| R5-EXPORT-002 | CSV/XLSX formula injection | names starting `=,+,-,@` | inert text | inert | PASS |
| R5-EXPORT-003 | JSON nonfinite | NaN/Infinity | reject before destination | controlled ValueError | PASS |
| R5-CHART-001 | Full Hub Load horizon | late start | zero year retained | retained | PASS |
| R5-HTTP-001 | Streamlit server | clean venv | health/root 200 | `200 ok` / `200` | PASS |
| R5-COMPILE-001 | Compile gate | production/tests/evidence | no syntax errors | exit 0 | PASS |
| R5-HYGIENE-001 | Workspace artifacts | caches/temp/log/absolute paths | absent | absent before final cleanup | PASS |
| R5-WORD-001 | Native Word SVG insert/save/reopen | fresh Round 5 SVG | native confirmation | не повторялось; export code unchanged | NOT TESTED |
| R5-PY310-001 | Lowest documented Python | Python 3.10 runtime | full suite | отдельного 3.10 runtime не было | NOT TESTED |
| R5-MAX-001 | Absolute maximum model | 100,000 decisions | bounded controlled behavior | не решался exhaustively | NOT TESTED |

## 9. Неявные бизнес-предположения и остаточные риски

Следующие ограничения модели остаются assumptions, а не обнаруженными ошибками:

- постоянные annual emissions, capture efficiency и capture cost;
- непрерывная работа после подключения до конца допустимого периода;
- отсутствие ramp-up, shutdown/restart и partial annual operation;
- отсутствие CAPEX/OPEX split, discount rate и inflation;
- отсутствие отдельной transport cost и transport network topology;
- отсутствие hub expansion;
- annual hub throughput одновременно представляет общий annual bottleneck; отдельная storage injection-rate модель отсутствует;
- после трёх критериев identity полностью эквивалентных предприятий произвольна.

Остаточные технические риски:

- shared deadline не является hard OS kill; process overhead может дать небольшое превышение wall time;
- максимальная разрешённая модель на 100,000 decisions не была решена exhaustively; проверен реальный случай на 9,200 decisions;
- native Microsoft Word insertion свежего Round 5 SVG не повторялся. `chart_export.py` не менялся и имеет прежний SHA-256; SVG regression проходит, а более ранний независимый Word 16.0 insertion/save/reopen gate для того же production path был успешным;
- полный runtime gate на минимально заявленном Python 3.10 не выполнялся; clean gate выполнен на Python 3.12.14;
- транзитивные dependencies не зафиксированы полным lockfile.

## 10. Финальное заключение

**ACCEPTED**

- BLOCKER: `0`
- HIGH: `0`
- MEDIUM: `0`
- LOW: `0`
- INFO: `0`

Round 5 устраняет оба активных замечания Round 4. Общий deadline, status mapping и verified-incumbent fallback подтверждены как статически, так и на независимых детерминированных и реальных CBC-сценариях. Математические приоритеты, physical constraints, exact monetary ordering, UI/state, CLI, export и dependency gates остаются зелёными.

Не выполнены только явно перечисленные необязательные/недоступные расширенные gates: повторный native Word smoke, отдельный Python 3.10 run и exhaustive solve на абсолютном лимите 100,000 decisions. Они не дают основания снижать итоговый статус для текущей версии, поскольку затронутый Round 5 production scope независимо проверен, SVG path не менялся, а заявленные runtime и численные контрпримеры воспроизведены успешно.
