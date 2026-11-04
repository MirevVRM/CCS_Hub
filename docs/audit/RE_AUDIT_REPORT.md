# CCS Hub Optimization Tool — Independent Re-Audit Report

Дата повторного аудита: 2026-09-18  
Рабочая папка: `E:\PyCharmProjects\case_one`  
Статус проверяемой версии: developer-declared `READY FOR RE-AUDIT`  
Итог независимого аудита: **REJECTED — critical issues**

## 1. Итог

Заявленные разработчиком базовые результаты воспроизведены: project suite `24/24`, runtime harness `69 PASS / 0 FAIL / 1 WARNING`, UI AppTest `11/11`, чистая установка точных зависимостей, `pip check`, compile-all, HTTP-запуск Streamlit и вставка application-generated SVG в Word 16.0 прошли.

Однако независимые adversarial-сценарии выявили 7 текущих дефектов, включая 3 HIGH:

- CLI снова падает в CP1251 при допустимом Unicode-имени вне кодовой страницы;
- значения, разрешённые самим validator/UI на нижней границе, дают математически неверный нулевой optimum;
- time-limited CBC incumbent ошибочно объявляется полностью `optimal`, потому что `LpSolution` игнорируется.

Поэтому утверждение «все BLOCKER/HIGH/MEDIUM обработаны» не подтверждено, а проект нельзя принять как готовый к использованию без нового исправления и повторной проверки.

### Severity counts текущей версии

| Severity | Количество |
|---|---:|
| BLOCKER | 0 |
| HIGH | 3 |
| MEDIUM | 4 |
| LOW | 0 |
| INFO | 0 |

## 2. Независимые доказательства

- `DEVELOPMENT_TASK.md` SHA-256: `8E8EA640FC7677346BE9A339B2BCA9252ECDE30ED8A46A16553E3F7D922AF1E5` — совпадает с заявленным.
- `AUDIT_TASK.md` SHA-256 после аудита: `402AD1BEA13FD5C8B86638CBEB4CFE120E69A4E58C7D73123E745F16D58C1E63`; файл не изменялся.
- Проект не является Git-репозиторием; commit/diff provenance проверить невозможно.
- Новое окружение создано вне проекта на Python 3.12.14; установлены ровно pins из `requirements.txt`; `pip check`: `No broken requirements found`.
- Фактические версии: Streamlit 1.55.0, pandas 2.3.3, PuLP 3.3.0, Altair 6.0.0, openpyxl 3.1.5, XlsxWriter 3.2.9, vl-convert-python 1.9.0.
- Независимый adversarial harness: `audit_evidence/reaudit_adversarial.py`.
- Brute-force oracle: 30 случайных малых моделей совпали с MILP по captured CO₂, monetary cost и aggregate earlier-start objective.
- Ручной cost oracle: `2 Mt/y × 0.75 × 2 y = 3 Mt`; `3,000,000 t × €40/t = €120,000,000`; summary, yearly и plant-year totals совпали.
- Streamlit: `/_stcore/health = 200 ok`, root `200`; реальная страница загрузилась в отдельной browser surface.
- Word: Microsoft Word 16.0.20326.20144; SVG 6,236 bytes вставлен, DOCX сохранён/переоткрыт, `InlineShapes=1`; OOXML содержит drawing и SVG media; временные файлы удалены.

## 3. Статус исходных findings

| Исходный ID | Re-audit status | Комментарий |
|---|---|---|
| CCS-AUDIT-001 | REOPENED | ASCII technical logs исправлены, но Unicode plant name снова вызывает CP1251 crash (`CCS-REAUDIT-001`). |
| CCS-AUDIT-002 | REOPENED | Обычная type matrix исправлена; huge integer и допустимая tiny boundary остаются дефектными (`004`, `002`). |
| CCS-AUDIT-003 | VERIFIED | Сценарий потери 9.9 t и дополнительные масштабы сохраняют Stage 1 optimum. |
| CCS-AUDIT-004 | VERIFIED | Monetary cost отделён от Stage 3; старый €0.40/€0.60 сценарий проходит. |
| CCS-AUDIT-005 | VERIFIED | Generated/residual до подключения присутствуют в analytics. |
| CCS-AUDIT-006 | VERIFIED | XLSX strings inert; CSV опасные prefixes нейтрализуются. |
| CCS-AUDIT-007 | VERIFIED | Fingerprint инвалидирует stale result при изменении effective state. |
| CCS-AUDIT-008 | VERIFIED | Partial state/JSON дают контролируемую ошибку. |
| CCS-AUDIT-009 | VERIFIED | Bundled `venv` отсутствует; clean recreation успешна. |
| CCS-AUDIT-010 | PARTIAL | Fractional integer и blank name исправлены; conflicting duplicate SystemParameters не выявляются (`005`). |
| CCS-AUDIT-011 | REOPENED | Default/overwrite codes исправлены, но Unicode/huge input снова дают raw exit 1 (`001`, `004`). |
| CCS-AUDIT-012 | REOPENED | Nominal statuses обрабатываются, но CBC time-limit solution status игнорируется (`003`). |
| CCS-AUDIT-013 | VERIFIED | Имена trim/validate; duplicate names разделены ID. |
| CCS-AUDIT-014 | REOPENED | Bounds/guardrails добавлены, но нижняя bound численно небезопасна, а 9,200-variable Stage 3 уже достигает timeout (`002`, `003`). |
| CCS-AUDIT-015 | VERIFIED | Основная документация синхронизирована с 3-stage моделью и inclusive years. |
| CCS-AUDIT-016 | VERIFIED | Общий analytics path и automated suite присутствуют. |
| CCS-AUDIT-017 | REOPENED | Обычный float noise исправлен; при минимальной capacity положительный остаток ошибочно clamp-ится в ноль (`002`). |
| CCS-AUDIT-018 | VERIFIED | Presolve message содержит фактическую storage reason. |
| CCS-AUDIT-019 | VERIFIED | JSON NaN/Infinity отклоняются, `allow_nan=False`. |
| CCS-AUDIT-020 | PARTIAL | SVG/long labels улучшены; Hub Load chart исключает zero-load years (`007`). |
| CCS-AUDIT-021 | VERIFIED / NOT A BUG | Assumptions документированы. |
| CCS-AUDIT-022 | VERIFIED / NOT A BUG | All-zero vector делает физическую модель feasible; synthetic status paths отдельно проверены. |
| CCS-AUDIT-023 | VERIFIED / N/A | Explicit end year и plant start windows отсутствуют; inclusive horizon корректен. |

## 4. Текущие дефекты

### CCS-REAUDIT-001

**Severity:** HIGH  
**Категория:** CLI / TYPES / ERROR HANDLING  
**Файл и место:** `data_io.py`, `print_results()`, строки 42–55; `main.py`, строки 115–116.

**Описание**  
Исправление CP1251 защищает технические сообщения solver, но итоговый CLI безусловно печатает исходное имя предприятия. Валидное Unicode-имя с символом вне CP1251 ломает процесс уже после записи результата.

**Как воспроизвести**

1. JSON: horizon 1, один plant, `name = "Plant 😀 漢字"`, flow/cost/life = `1`.
2. Запустить `main.py` с `PYTHONIOENCODING=cp1251`, `PYTHONUTF8=0`.

**Фактическое поведение**  
Optimization и JSON export выполняются, затем `print_results()` вызывает `UnicodeEncodeError`; exit code `1`. Получается особенно опасный partial-success: файл существует, но CLI сообщает crash.

**Ожидаемое поведение**  
Валидный Unicode input не должен зависеть от console code page; exit `0`, либо контролируемая диагностика без traceback.

**Причина**  
Строка с user data печатается напрямую в stdout; `sys.stdout` не переведён в `errors="backslashreplace"` и нет ASCII-safe formatter.

**Предлагаемое исправление**  
В CLI entry point безопасно переconfigure stdout/stderr с `errors="backslashreplace"` (при наличии `reconfigure`) либо экранировать только console representation. JSON/XLSX/CSV должны сохранять исходный Unicode. Добавить CP1251 regression с emoji/CJK plant name и Unicode path, проверяя exit code и уже созданный output.

### CCS-REAUDIT-002

**Severity:** HIGH  
**Категория:** MODEL / RANGE / FLOATING POINT / CO2  
**Файл и место:** `validation.py`, строки 15, 135–158, 168–179; `optimizer.py`, строки 24–29, 89–126, 315–324, 490–511.

**Описание**  
Validator и UI разрешают `1e-9`, но этот масштаб ниже надёжного масштаба CBC objective. Положительный capture исчезает, а presentation clamp превращает полностью свободные capacity/storage в ноль.

**Как воспроизвести**

- horizon `1`, minimum duration `1`;
- plant flow `1e-9 Mt/y`, efficiency `1`, life `1`, cost `1`;
- hub capacity `1e-9 Mt/y`, storage `1e-9 Mt`.

Единственное математически оптимальное решение: выбрать plant, capture `1e-9 Mt`.

**Фактическое поведение**  
CBC/status: `Optimal`; decision `0`; captured `0`. Затем `free_capacity_mtpy=0` и `storage_remaining_mt=0`, хотя ничего не использовано. Дополнительный sweep показал, что `1e-8` также теряется, а `1e-7` выбирается.

**Ожидаемое поведение**  
Каждое значение внутри заявленного supported range должно либо оптимизироваться корректно, либо быть отклонено до PuLP понятной ошибкой.

**Причина**  
Независимые lower bounds не гарантируют минимальный derived coefficient; CBC удаляет/игнорирует очень малый objective coefficient. Одновременно абсолютная tolerance `1e-9 Mt` применяется как presentation clamp к положительному неиспользованному остатку.

**Предлагаемое исправление**  
Либо повысить documented minimum до независимо подтверждённого численно устойчивого масштаба, либо масштабировать MILP (например, согласованные tonnes/kt units). Валидировать минимальный derived capture/cost coefficient. Clamp применять только к малому отрицательному solver noise или к разности, возникшей около реально насыщенного limit, но не к положительному полностью свободному ресурсу. Добавить boundary tests ровно на всех min values и одну ступень выше/ниже.

### CCS-REAUDIT-003

**Severity:** HIGH  
**Категория:** SOLVER / MODEL / PERFORMANCE  
**Файл и место:** `optimizer.py`, `_solve()` строки 219–230; `solve_optimization()` строки 301–315, 326–339, 368–385.

**Описание**  
Код возвращает и проверяет только `LpStatus`. В PuLP 3.3 CBC line `Stopped on time - objective value ...` специально преобразуется в `LpStatusOptimal`, но `problem.sol_status` остаётся только `LpSolutionIntegerFeasible` (`Solution Found`). Этот второй статус игнорируется.

**Как воспроизвести**

1. Контракт dependency: передать `PULP_CBC_CMD.get_status()` строку `Stopped on time - objective value 1`.
2. Контролируемый Stage 1: integer-feasible нулевой incumbent для модели с реальным optimum `1 Mt`.
3. Реальная модель: 200 plants × 50 years, 9,200 binary decisions.

**Фактическое поведение**

- dependency возвращает `LpStatus=Optimal`, `LpSolution=Solution Found`;
- synthetic suboptimal incumbent проходит весь pipeline как `OptimizationStatus.OPTIMAL`, final capture `0`;
- в реальном 200×50 run Stage 3 длился `60.474 s`, имел `LpStatus=Optimal` и `LpSolution=Solution Found`, но diagnostics записали `stage3_status="optimal"` и общий outcome `optimal`.

**Ожидаемое поведение**  
`Optimal` допустим только при доказанном `LpSolutionOptimal`. Time-limit incumbent должен иметь отдельный статус; Stage 1/2 нельзя использовать как lexicographic optimum без доказательства. Для Stage 3 допустим документированный fallback к доказанному Stage 2, но не ложное утверждение, что earlier-start objective оптимален.

**Причина**  
`_solve()` отбрасывает `problem.sol_status`; downstream сравнивает только строку `pulp.LpStatus[status_code]`.

**Предлагаемое исправление**  
Возвращать оба статуса и требовать `LpSolutionOptimal`. Ввести `time_limit_with_incumbent`/`integer_feasible`. Stage 1/2 при таком статусе завершать как `not_solved`; Stage 3 откатывать к Stage 2 и явно указывать `tie_break_not_proven`. Тестировать реальную CBC solution-file semantics, а не только monkeypatch `LpStatus`.

### CCS-REAUDIT-004

**Severity:** MEDIUM  
**Категория:** TYPES / VALIDATION / CLI  
**Файл и место:** `validation.py`, `require_integer()` строки 56–74 и `require_real()` строки 77–94; `main.py`, строки 57–67.

**Описание**  
JSON integer с 400 цифрами является корректным Python integer после `json.loads`, но `float(value)` выбрасывает `OverflowError` раньше range validation.

**Как воспроизвести**  
Передать `planning_horizon_y = 10**400` в JSON и запустить CLI.

**Фактическое поведение**  
Direct parser: `OverflowError: int too large to convert to float`; CLI: traceback, exit `1`.

**Ожидаемое поведение**  
Понятный `ValueError` (`must be <= 100`) и документированный CLI exit `2` или `3`, без traceback.

**Причина**  
Безусловное преобразование arbitrary-precision integer в IEEE double. CLI input boundary не перехватывает `OverflowError`.

**Предлагаемое исправление**  
Для `numbers.Integral` проверять bounds до float conversion. Для других `Real` оборачивать conversion overflow и переводить в `ValueError`. На CLI boundary иметь безопасный catch для numeric conversion errors. Добавить huge-int JSON tests для каждого integer field.

### CCS-REAUDIT-005

**Severity:** MEDIUM  
**Категория:** VALIDATION / IMPORT  
**Файл и место:** `data_io.py`, `load_scenario_from_excel()`, строки 160–178, особенно строка 166.

**Описание**  
Конфликтующие строки `SystemParameters` превращаются в `dict`, поэтому последнее значение молча побеждает.

**Как воспроизвести**  
В sheet `SystemParameters` дважды указать `annual_hub_capacity_mtpy`: сначала `10`, затем `1`.

**Фактическое поведение**  
Workbook принят, effective capacity = `1` без предупреждения.

**Ожидаемое поведение**  
Duplicate parameter keys, особенно с разными значениями, должны быть отклонены с sheet/row context.

**Причина**  
`dict(zip(...))` уничтожает информацию о повторе до validation.

**Предлагаемое исправление**  
До построения mapping проверить blank/duplicate keys, exact required key set и заголовки `Parameter`/`Value`; сообщать номера конфликтующих строк.

### CCS-REAUDIT-006

**Severity:** MEDIUM  
**Категория:** VALIDATION / UI / CO2 / STALE STATE  
**Файл и место:** `validation.py`, строки 186–202 и 247–257; `app.py`, строка 340; `optimizer.py`, `prepare_model_data()` строки 89–126.

**Описание**  
`max_co2_mt` одновременно назван `[Auto]`, принимается как input, отображается и входит в fingerprint, но не участвует в математической модели. При противоречии печатается только console warning.

**Как воспроизвести**  
Plant: flow `10 Mt/y`, life `10`, `max_co2_mt=1`; horizon/capacity/storage допускают 10 лет.

**Фактическое поведение**  
Input принят и UI показывает `Max Gen. CO₂ = 1 Mt`; модель capture считает из `10 × 10` и возвращает `100 Mt` при efficiency 1. Изменение только `max_co2_mt` инвалидирует stale state, хотя solution не меняется.

**Ожидаемое поведение**  
Derived `[Auto]` field должен всегда равняться `flow × life`, либо противоречивый supplied value должен блокировать расчёт понятной ошибкой.

**Причина**  
Validator сохраняет supplied field и лишь печатает warning; optimizer использует отдельный повторный расчёт.

**Предлагаемое исправление**  
Выбрать один контракт: удалить поле из input и вычислять централизованно либо строго проверять equality в документированной tolerance. Нормализовать до fingerprint и UI. Не оставлять предупреждение только в backend console.

### CCS-REAUDIT-007

**Severity:** MEDIUM  
**Категория:** UI / CHART / TIME  
**Файл и место:** `app.py`, Hub Load chart, строки 629–650.

**Описание**  
Stacked Hub Load chart строится из `active_only_df`, поэтому calendar years с нулевой загрузкой полностью исчезают с оси.

**Как воспроизвести**  
Horizon 2025–2026; plant `4 Mt/y`, storage `4 Mt`, life 2, поэтому optimum стартует в 2026 на один год.

**Фактическое поведение**  
Yearly table содержит 2025 load `0` и 2026 load `4`; dataset графика содержит только `2026`. Пользователь не видит нулевой первый год на временной оси.

**Ожидаемое поведение**  
График годовой загрузки должен покрывать каждый год model horizon, включая нули, и совпадать с yearly table.

**Причина**  
Перед построением графика строки фильтруются по `active_in_year == True`, а explicit full-year x-domain/scaffold отсутствует.

**Предлагаемое исправление**  
Строить full horizon scaffold и нулевые aggregate rows; использовать его для x-domain/axis, а plant contributions — отдельным layer. Добавить AppTest/Altair-dataset assertion для late-start и empty years.

## 5. Таблица результатов тестирования

| Test ID | Проверка | Input | Expected | Actual | Status |
|---|---|---|---|---|---|
| ENV-001 | Clean dependency install | Python 3.12 + exact requirements | Install + `pip check` | Успешно, broken packages отсутствуют | PASS |
| HASH-001 | Immutable development task | `DEVELOPMENT_TASK.md` | Заявленный SHA-256 | Полное совпадение | PASS |
| STRUCT-001 | Project hygiene | top-level recursive scan | Нет venv/cache/pyc | Не найдено до тестов; tests направлены без local bytecode | PASS |
| STATIC-001 | Imports/compile | все `.py` | Без syntax/import errors | compile-all PASS | PASS |
| SUITE-001 | Project suite | `unittest discover -s tests -v` | 24/24 | 24 passed, 0 failed/skipped | PASS |
| RUNTIME-001 | Developer runtime harness | `runtime_checks.py` | 69 PASS, 1 WARNING | Совпало | PASS |
| UI-001 | Developer AppTest harness | `ui_checks.py` | 11 PASS | Совпало | PASS |
| MAN-A..E | Ручные сценарии | 5 эталонных случаев | Ручные outcomes | Все совпали | PASS |
| BF-030 | Независимый brute force | 30 seeded tiny random MILP | Exact lexicographic objectives | Расхождений 0 | PASS |
| COST-001 | Mt→t и EUR/t | 2 Mt/y, η=.75, 2y, €40/t | 3 Mt, €120m, €40/t | Полное совпадение во всех tables | PASS |
| TIME-001 | Inclusive horizon | 1/2/3-year cases | Без off-by-one | Совпало | PASS |
| CAP-001 | Annual capacity | below/equal/above/exact sum/excess | Per-year limit | Совпало | PASS |
| STOR-001 | Cumulative storage | large/equal/small/mid-horizon | Final/prefix не превышают | Совпало | PASS |
| STAGE2-001 | Capture preservation | прежний 9.9 t gap + scales | 0 loss | 0 loss | PASS |
| STAGE3-001 | Cost before start | €0.40 vs €0.60 schedules | €0.40 | €0.40 | PASS |
| TIE-001 | Exact equivalent identity | повторные runs | Objectives стабильны; identity unspecified | Objectives стабильны, ID priority отсутствует | WARNING |
| TYPES-001 | int/float/string/None/NaN/inf/bool/list/dict | все основные fields | Accept or clear validation | Обычная matrix controlled | PASS |
| ZERO-001 | zero plants/values | empty portfolio и zero fields | No crash | Empty controlled; zero numeric rejected clearly | PASS |
| JSON-001 | Non-finite output | NaN/Infinity | Reject before file publish | Reject, destination absent | PASS |
| EXPORT-001 | XLSX/CSV formula injection | `=`, `+`, `-`, `@`, whitespace/control | Inert cells | PASS | PASS |
| EXPORT-002 | SVG edge cases | empty/1/>30/Unicode/negative/huge | Well-formed SVG | PASS | PASS |
| WORD-001 | Native Word SVG insertion | application SVG | Insert/save/reopen shape 1 | Word 16.0, shape 1, OOXML valid | PASS |
| SERVER-001 | Real Streamlit server | localhost | health/root 200 | `200 ok`, root 200 | PASS |
| BROWSER-001 | Реальная browser load | localhost UI | Основная страница/controls visible | Видимы title/tabs/widgets | PASS |
| BROWSER-002 | Native browser solve/change/rerun | IAB interaction | End-to-end | Tool tab-binding defect не позволил actions; AppTest покрытие PASS | NOT TESTED |
| PERF-001 | Moderate large model | 200 plants × 50 years, 9,200 binaries | Controlled interactive solve/status | 63.3–66.4 s; Stage 3 hit 60 s | WARNING |
| READV-001 | CP1251 + Unicode plant | emoji/CJK name | exit 0/no traceback | exit 1, output exists, `UnicodeEncodeError` | FAIL |
| READV-002 | Supported tiny boundary | capture/cap/storage `1e-9` | select, capture `1e-9` | selected 0, capture 0, free/storage 0 | FAIL |
| READV-003 | CBC time-limit status | integer-feasible incumbent | Not proven optimal | Reported `optimal`; real Stage 3 reproduced | FAIL |
| READV-004 | Arbitrary-size JSON integer | `10**400` horizon | Clear range error | `OverflowError`, traceback, exit 1 | FAIL |
| READV-005 | Duplicate system rows | capacity 10 then 1 | Reject conflict | Accepted last value 1 | FAIL |
| READV-006 | Contradictory derived CO₂ | max 1 vs flow×life 100 | Reject/normalize | UI/input 1, model 100 | FAIL |
| READV-007 | Zero-load chart years | late start in year 2 | Both years shown | Dataset contains only year 2 | FAIL |

## 6. Performance and scaling

Модель 200×50 создала 9,200 binary decisions. Stage 1 занял 1.640 s, Stage 2 — 1.214 s, Stage 3 — 60.474 s и завершился только integer-feasible status, ошибочно названным optimal. Полный run занял около 63–66 s. Guardrail допускает 100,000 decisions и 60 секунд на каждую из трёх стадий, поэтому worst-case UI может блокироваться примерно до 180 секунд, а status defect становится практическим, не теоретическим.

Это smoke, а не certified benchmark; память и worst-case portfolios на 100,000 variables не тестировались.

## 7. Оставшиеся допущения и риски

Не являются новыми дефектами, но остаются модельными ограничениями: constant flow/efficiency/cost, немедленный full-rate start, отсутствие ramp-up/outages/restart, transport cost, CAPEX/OPEX split, discounting, inflation, carbon price, hub expansion и отдельной injection-rate dynamics.

Exact-equivalent plant identity намеренно не упорядочена после трёх objectives. Это допустимо только пока UI/документация не обещают дополнительный plant-ID priority.

Не проверены:

- полный native browser solve/change/rerun из-за сбоя tab binding доступного IAB; тот же workflow прошёл Streamlit AppTest;
- другие версии Office/Windows и визуальная fidelity SVG в них;
- macOS/Linux console, filesystem и browser behavior;
- worst-case 100,000-decision memory/time behavior.

## 8. Финальное заключение

**REJECTED — critical issues**

Причина отказа — не косметические замечания, а воспроизведённые ошибки в трёх release-critical контрактах: корректность математического optimum на разрешённых значениях, доказанность solver status при timeout и отсутствие падения CLI на валидном Unicode input. После исправления обязательны новые regressions именно на приведённые inputs и ещё один независимый re-audit.
