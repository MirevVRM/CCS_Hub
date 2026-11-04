# CCS Hub Optimization Tool — независимый повторный аудит, Round 4

Дата: 2026-09-18  
Проверяемый статус разработки: `READY FOR RE-AUDIT — ROUND 4`  
Итоговый статус аудита: **ACCEPTED WITH MAJOR REMARKS**

## 1. Краткий итог

Оба дефекта Round 3 независимо закрыты.

- Mixed-scale monetary objective теперь сохраняет точный порядок решений. Оба прежних контрпримера прошли 10/10; материальный optimum равен `200,000,010,000 EUR`.
- Timing-dependent unit test исправлен: чистый project suite дал `48/48 PASS`.
- Дополнительный независимый exact-`Decimal` oracle сравнил production solver с полным перебором на 40 mixed-scale моделях: `40/40 PASS`. Из них 24 действительно прошли через base-1000 digitwise path. Отдельно подтверждено, что Stage 3 на digitwise path сохраняет стоимость и выбирает минимальную сумму годов старта.

Новых ошибок математической оптимальности, physical capacity/storage, типов, stale state, exports или solver-status mapping не обнаружено. Однако новая точная денежная схема создаёт подтверждённый риск масштабирования: один логический запуск оптимизации может последовательно вызвать CBC много раз, причём каждому вызову заново выдаётся полный 60-секундный лимит. На допустимом малом сценарии зафиксировано 15 CBC invocations, то есть суммарный настроенный ceiling `900 s`; на реальном `200×50`, 9,200 decisions, digitwise-путь сделал 10 вызовов и занял `16.26 s` при лимите `2 s` на каждый. Глобального deadline нет. Это не нарушило корректность проверенных результатов, но может существенно задержать Streamlit на больших mixed-precision данных.

Также `OPTIMIZATION_LOGIC.md` содержит оставшийся абзац старой формулировки Stage 2 и противоречит соседнему актуальному описанию integer/digitwise алгоритма.

## 2. Severity counts

| Severity | Количество |
| --- | ---: |
| BLOCKER | 0 |
| HIGH | 0 |
| MEDIUM | 1 |
| LOW | 1 |
| INFO | 0 |

## 3. Статус дефектов Round 3

| ID | Статус Round 4 | Независимое доказательство |
| --- | --- | --- |
| `CCS-R3-001` | CLOSED | Microscopic и material контрпримеры прошли 10/10. Material schedule: `[(1,1),(3,2)]`, Stage 2/final = `200,000,010,000 EUR`. Дополнительно: forced digitwise exact case, digitwise Stage 3 tie и 40-model Decimal oracle — PASS. |
| `CCS-R3-002` | CLOSED | Clean suite: `Ran 48 tests`, `OK`. Real-CBC test принимает согласованные `optimal`, feasible-unproven и no-solution outcomes. |

Прежние `CCS-R2-001..003` также повторно зелёные: annual/storage excess `0 t`, большие homogeneous costs до `1e17 EUR` решаются, Stage 3 cost increase = `0 EUR`.

## 4. Новые подтверждённые замечания

### CCS-R4-001

**Severity:** MEDIUM  
**Категория:** PERFORMANCE / SOLVER / UI  
**Файл и место:** `optimizer.py`, `solve_optimization()` и вложенный `run_solver()` строки 600–618; coarse pass строки 674–777; digitwise Stage 2 loop строки 779–820; Stage 3 строки 900–939; `app.py`, синхронный вызов строки 405–410; `README.md` строка 83.

**Описание**  
`solver_time_limit_seconds` применяется отдельно к каждому CBC invocation. Новый digitwise алгоритм запускает Stage 2 один раз на каждый base-1000 digit, дополнительно к Stage 1, conditioning pass и Stage 3. Общего deadline/remaining-time budget нет. Поэтому 60-секундный limit не ограничивает длительность одного пользовательского запуска даже приблизительно; число последовательных MILP solves зависит от десятичной структуры допустимых float inputs.

**Как воспроизвести**

Запустить:

```powershell
python audit_evidence\round4_performance_probe.py
```

Probe 1 использует horizon `100`, два предприятия с допустимыми high-precision flow/efficiency/cost и default `60 s`. Probe 2 использует `200 plants × 50 years`, `9,200` decisions, близкие float-tail costs и `2 s`.

**Фактическое поведение**

- малый сценарий: `15` последовательных CBC calls, каждому передано `60 s`; aggregate configured ceiling = `900 s`; фактическое время на этом простом экземпляре `1.21 s`;
- `200×50`: `10` CBC calls, каждому передано `2 s`; aggregate ceiling = `20 s`; фактическое wall time `16.26 s`, status корректно `optimal`;
- для сравнения homogeneous `200×50` status smoke использует прямой integer path и не проверяет эту многопроходную нагрузку;
- Streamlit вызывает optimizer синхронно. Status сообщения отображаются, но cancel/global timeout отсутствуют.

**Ожидаемое поведение**  
У пользовательской оптимизации должен быть документированный общий time budget либо интерфейс должен явно сообщать, что лимит применяется к каждому из потенциально многих sub-solves. При исчерпании общего бюджета должен возвращаться согласованный feasible-unproven/no-solution outcome. Ограничение `100,000` decisions должно быть подтверждено хотя бы digitwise performance smoke, а не только direct-integer моделью.

**Причина**  
`run_solver()` каждый раз передаёт одно и то же значение в `_solve()`, а цикл по digits не учитывает уже потраченное время. Количество моделей и terms растёт с количеством cost digits; при максимальном числе decisions это увеличивает и CPU, и сериализацию LP, и память.

**Предлагаемое исправление**  
В начале `solve_optimization()` создать monotonic deadline и перед каждым CBC вызовом передавать только remaining time. При нулевом остатке завершать контролируемым неполным статусом. Добавить digitwise benchmark хотя бы для `200×50` и один near-limit build/timeout test; в Streamlit показать общий elapsed/budget и возможность отмены. Если per-call semantics намеренны, переименовать параметр и явно документировать верхнюю оценку количества вызовов.

### CCS-R4-002

**Severity:** LOW  
**Категория:** DOCUMENTATION / MODEL  
**Файл и место:** `OPTIMIZATION_LOGIC.md`, Stage 2, строка 86; актуальное описание находится в строках 31–34 и 100.

**Описание**  
Документ одновременно описывает две разные production-постановки. В начале правильно указаны Decimal, GCD-reduced integers, conditioning-only normalized pass и digitwise minimization. Но раздел Stage 2 по-прежнему утверждает, что CBC минимизирует `C / S_cost` как окончательную monetary objective.

**Как воспроизвести**  
Сравнить `OPTIMIZATION_LOGIC.md:31–34` с `OPTIMIZATION_LOGIC.md:78–86` и кодом `optimizer.py:674–820`.

**Фактическое поведение**  
`C / S_cost` используется только как conditioning pass при wide objective; доказательство optimum выполняется integer/digitwise постановкой. Документация на строке 86 описывает старый Round 3 алгоритм и может привести к неверной интерпретации численных гарантий.

**Ожидаемое поведение**  
Stage 2 section должен последовательно описывать текущую direct-integer/digitwise схему и роль normalized pass только как источника feasible upper bound.

**Причина**  
При обновлении документа добавлены новые вводные параграфы, но старый абзац Stage 2 не удалён.

**Предлагаемое исправление**  
Заменить строку 86 кратким описанием двух production branches и сослаться на exact integer construction. Явно указать, что normalized solution никогда не считается доказательством minimum cost.

## 5. Независимые результаты тестирования

| Test ID | Проверка | Input | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- |
| R4-ENV-001 | Clean install | Python 3.12.14 + exact requirements | Install | Installed | PASS |
| R4-ENV-002 | Dependency consistency | `pip check` | No broken requirements | No broken requirements | PASS |
| R4-SUITE-001 | Project suite | unittest discovery | 48 pass | `Ran 48`, `OK` | PASS |
| R4-RUNTIME-001 | Runtime harness | Полная матрица | 69 PASS, 1 tie warning | 69 PASS, 1 WARNING | PASS |
| R4-UI-001 | UI AppTest | 11 сценариев | 11 pass | 11 pass | PASS |
| R4-ADV-001 | Adversarial harness | 7 regressions | 7 pass | 7 pass | PASS |
| R4-ORACLE-LEGACY | Existing brute-force oracle | 30 small models | Exact objectives | 30/30 | PASS |
| R4-R3-MICRO | Round 3 microscopic counterexample | 10 repetitions | `0.0020005 EUR` | 10/10 exact | PASS |
| R4-R3-MATERIAL | Round 3 material counterexample | 10 repetitions | `200,000,010,000 EUR` | 10/10 exact | PASS |
| R4-EXACT-001 | Forced digitwise exact cost | Float gap `2e-16` | Exact Decimal optimum | Exact match | PASS |
| R4-EXACT-002 | Digitwise Stage 3 tie | Equal exact cost, different start sum | Earlier schedule, no cost increase | Plant 3/year 1 | PASS |
| R4-EXACT-003 | Independent exact oracle | 40 random mixed-scale models | Exact capture/cost/start triple | 40/40 match | PASS |
| R4-EXACT-004 | Path coverage | Same 40 models | Exercise all cost paths | 24 digitwise, 8 pruned-integer, 8 direct | PASS |
| R4-CAP-001 | Strict annual capacity | Round 2 large limit | Excess 0 t | Excess 0 t | PASS |
| R4-STOR-001 | Strict cumulative storage | Round 2 large limit | Excess 0 t | Excess 0 t | PASS |
| R4-COST-001 | Homogeneous large costs | Up to `1e17 EUR` per decision | Feasible optimum | Optimal | PASS |
| R4-TIMEOUT-001 | Real CBC status contract | `200×50`, 0.8 s per call | Consistent status | Proven optimal on this host | PASS |
| R4-PERF-001 | Digitwise call count | 2 plants, 12 cost digits | Bounded total workflow | 15 calls × 60 s ceiling | WARNING |
| R4-PERF-002 | Digitwise large smoke | `200×50`, 9,200 decisions, 2 s/call | Responsive bounded run | 10 calls, 16.26 s wall | WARNING |
| R4-SERVER-001 | Streamlit HTTP smoke | Headless port 8768 | Health/root 200 | `200 ok`, root 200 | PASS |
| R4-COMPILE-001 | Compile gate | Production/tests/evidence | Success | Success | PASS |
| R4-DOC-001 | Stage 2 documentation | Current optimizer vs logic doc | One formulation | Old and new formulations coexist | FAIL |
| R4-WORD-001 | Native Word insertion | Fresh Round 4 SVG | Insert/reopen | Не выполнялось | NOT TESTED |

## 6. UI, exports, зависимости и безопасность

- AppTest подтвердил empty state, Unicode/HTML-like names, stale-result invalidation, malformed session state, duplicate names, no-start errors и charts: `11/11 PASS`.
- Streamlit server независимо запущен из clean environment: health `200 ok`, root `200`; процесс после smoke остановлен.
- `requirements.txt` устанавливается с нуля; версии: Streamlit `1.55.0`, Pandas `2.3.3`, PuLP `3.3.0`, Altair `6.0.0`, openpyxl `3.1.5`, XlsxWriter `3.2.9`, vl-convert-python `1.9.0`; `pip check` — PASS.
- CP1251 CLI, RFC JSON, spreadsheet injection protection, SVG regression и export consistency остаются зелёными.
- `chart_export.py` не менялся, SHA-256 `59729FA126DA7C47D1629D095714F6B5458F44AE745ED1A7500A35773FCB1B7F`. Native Word Round 4 не выполнялся; это остаётся отдельным gate, хотя прежний Word smoke и текущие SVG tests были успешны.

## 7. Baseline и неизменность заданий

- `AUDIT_TASK.md`: `402AD1BEA13FD5C8B86638CBEB4CFE120E69A4E58C7D73123E745F16D58C1E63`;
- `DEVELOPMENT_TASK.md`: `8E8EA640FC7677346BE9A339B2BCA9252ECDE30ED8A46A16553E3F7D922AF1E5`;
- `DEVELOPMENT_TASK_ROUND2.md`: `269532DB620A2AB2FF98B34DE22C456252B1066BAEDE316FDCC657C52183FA71`;
- `DEVELOPMENT_TASK_ROUND3.md`: `11D5CD978CF52124113CA191CAC537530451640DE207D4AF49ED641F96BD4CAC`;
- `DEVELOPMENT_TASK_ROUND4.md`: `463D3E62492C2B83AAECBC13A7F24750C484F17CB8CC65C8B12169690C63DF28`.

Production-код в ходе независимого аудита не изменялся. Добавлены только audit evidence `round4_independent_checks.py`, `round4_performance_probe.py`, настоящий отчёт и запись progress.

## 8. Непроверенные части и остаточные риски

- `NOT TESTED`: повторная нативная вставка свежего SVG в Microsoft Word в Round 4.
- Не выполнен полный solve benchmark при максимально разрешённых `100,000` binary decisions; именно digitwise branch теперь является наиболее рискованным для CPU/RAM/latency.
- Exact ordering проверен на 40 дополнительных малых моделях и targeted carry/tie cases, но не является формальным доказательством корректности для всех возможных inputs.
- Arbitrary plant identity при полном равенстве всех трёх objectives остаётся документированным поведением.
- Output costs остаются binary64 floats для UI/export; выбор решения делается по exact Decimal. На суб-ULP денежных различиях schedule корректен, но отображаемые float totals могут визуально совпасть.

## 9. Финальное заключение

**ACCEPTED WITH MAJOR REMARKS**

Основание: два дефекта Round 3 закрыты, а основная математическая корректность подтверждена более сильным независимым exact-Decimal oracle. BLOCKER/HIGH нет. Проект можно считать функционально принятым по correctness, но `CCS-R4-001` требует отдельной работы до заявления предсказуемого production performance на верхних bounds: новый алгоритм способен многократно применять 60-секундный CBC limit в одном синхронном Streamlit run. Документационное противоречие `CCS-R4-002` следует устранить вместе с уточнением time-budget semantics.

