# Полный технический и логический аудит CCS Hub Optimization Tool

Дата аудита: 2026-09-18  
Рабочая папка: `E:\PyCharmProjects\case_one`  
Режим: adversarial/read-only audit; production-код не изменялся.

## 1. Итог в одном абзаце

**Финальный статус: `REJECTED — critical issues`.**

Базовые расчёты MILP, годовые ограничения hub capacity, суммарное storage constraint, единицы стоимости и основные off-by-one сценарии работают на малых эталонах. Однако проект нельзя считать готовым к надёжному использованию: в текущем Windows-окружении валидная оптимизация ломается на Unicode-логировании в CP1251; валидация пропускает `NaN`, `inf`, bool и дробные integer-поля; Stage 2 воспроизводимо уменьшает Stage 1 optimum и может выбрать более дорогой график из-за смешения стоимости с tie-breaker; residual CO₂ до подключения исчезает из результатов; Streamlit показывает stale results после изменения параметров; Excel/CSV export допускает formula injection.

### Severity summary

| Severity | Количество |
|---|---:|
| BLOCKER | 1 |
| HIGH | 8 |
| MEDIUM | 6 |
| LOW | 5 |
| INFO | 3 |

## 2. Методика и окружение

- Прочитаны все 1,674 строки production Python-кода и четыре документа.
- Выполнены compile/import/static searches, проверки broad exceptions, imports, dead/duplicated code.
- Из-за сломанного локального `venv/` точные версии из `requirements.txt` установлены в изолированный audit runtime на Python 3.12; `pip check` сообщил `No broken requirements found`.
- Проверены PuLP/CBC на ручных, граничных, эквивалентных, floating-point и искусственно ошибочных статусах.
- Streamlit проверен тремя уровнями: AppTest, реальный HTTP server (`/_stcore/health` = 200 `ok`) и нативная браузерная отрисовка.
- XLSX/CSV ZIP/JSON/SVG проверены фактической генерацией и повторным чтением.
- Smoke performance: 50×25 и 200×50; последний кейс дал 9,200 binary variables, build 0.033 s, solve 3.157 s на audit host.

Ограничение доказательств: это не сертифицированный worst-case MILP benchmark и не тест на всех ОС/версиях CBC.

## 3. Подтверждённые проблемы

### CCS-AUDIT-001

**Severity:** BLOCKER  
**Категория:** RUNTIME / UI / CLI  
**Файл и место:** `optimizer.py`, `build_and_solve_optimizations()`, строки 75–79, 131–140, 195–207; `app.py`, строки 291–361.

**Описание:** Unicode emoji всегда печатаются в stdout до передачи сообщения UI callback. При stdout encoding CP1251 валидный расчёт не начинается.

**Как воспроизвести:** запустить валидный case без `PYTHONUTF8=1` в проверенном Windows/PowerShell окружении или AppTest с тем же encoding.

**Фактическое поведение:** CLI падает с `UnicodeEncodeError: 'charmap' codec can't encode characters`; Streamlit показывает `An error occurred during formulation/optimization...` для корректных данных.

**Ожидаемое поведение:** encoding терминала не влияет на математический расчёт; логирование не может прервать solve.

**Причина:** `print(msg)` выполняется без безопасного logger/encoding fallback, а строки содержат `⚙️`, `✅`, `❌`.

**Предлагаемое исправление:** отделить вычисление от presentation-логов; использовать `logging` без emoji либо безопасную запись с `errors="replace"`; callback вызывать независимо от console sink; добавить subprocess-тест с `PYTHONIOENCODING=cp1251`.

### CCS-AUDIT-002

**Severity:** HIGH  
**Категория:** VALIDATION / TYPES / NaN  
**Файл и место:** `models.py`, строки 4–20; `data_io.py`, `validate_input_data()`, строки 38–69.

**Описание:** type hints dataclass не исполняются, а validator проверяет преимущественно `<= 0`. Он принимает bool, многие дробные integer-поля, `NaN`/`inf` в plant/system fields и вообще не проверяет `start_year`, `id`, `name`, finiteness и точный тип.

**Как воспроизвести:** `planning_horizon_y=1.5`, `start_year="2025"`, `capture_cost_euro_per_t=NaN`, `co2_flow_mtpy=inf`, `id=True`.

**Фактическое поведение:** horizon падает только в `range()`; string start year — в result generation; NaN cost доходит до Stage 2 и вызывает `PulpError`; NaN/inf flow/lifetime могут молча дать empty solution; bool трактуется как `1`.

**Ожидаемое поведение:** единый понятный validation error до `prepare_model_data()`.

**Причина:** отсутствует строгая входная схема и `math.isfinite`; Python bool является subclass `int`.

**Предлагаемое исправление:** один канонический parser/schema (Pydantic или явные validators): exact integer without bool/fraction, finite real, string normalization, field-specific range. Вызывать его одинаково из JSON/XLSX/CSV/UI/CLI.

### CCS-AUDIT-003

**Severity:** HIGH  
**Категория:** MODEL / SOLVER / CO2  
**Файл и место:** `optimizer.py`, строки 6–7 и 192–193.

**Описание:** Stage 2 фиксирует не Stage 1 optimum, а `Q >= Qmax - 1e-5`. Это допускает потерю 10 t CO₂ и нарушает строгую lexicographic цель.

**Как воспроизвести:** horizon 1; capacity 1.0000099 Mt; plant 1 = 1.0000099 Mt, 100 €/t; plant 2 = 1.0 Mt, 1 €/t.

**Фактическое поведение:** Stage 1 выбирает 1.0000099 Mt, Stage 2 выбирает 1.0 Mt; потеря 9.900000000007125 t.

**Ожидаемое поведение:** Stage 2 сохраняет фактический optimum Stage 1 в согласованной численной точности/масштабе.

**Причина:** абсолютный business-significant EPSILON в Mt.

**Предлагаемое исправление:** масштабировать CO₂ в integer tonnes и фиксировать exact integer optimum; либо применять documented relative/absolute tolerance меньше минимального бизнес-кванта и пост-проверять Stage 2 против Stage 1.

### CCS-AUDIT-004

**Severity:** HIGH  
**Категория:** MODEL / COST  
**Файл и место:** `optimizer.py`, строки 164–171, 203–204.

**Описание:** tie-breaker включён прямо в денежную objective (`total_cost + sum(start_year_index)`), а не как третий lexicographic stage. Он способен победить реальную разницу стоимости.

**Как воспроизвести:** horizon 2, annual capacity 1; три plants с одинаковым flow 1, lives 1/1/2 и costs `1e-7`, `2e-7`, `3e-7` €/t.

**Фактическое поведение:** модель выбирает long plant с year 1 и true cost €0.60. Истинный minimum-cost maximum-capture график — short cheap year 1 + long year 2, €0.40.

**Ожидаемое поведение:** сначала минимизируется только monetary cost; предпочтение раннего старта применяется лишь среди решений с одинаковой стоимостью.

**Причина:** несопоставимые размерности объединены коэффициентом `1.0` без bound/lexicographic guarantee.

**Предлагаемое исправление:** отдельный Stage 3 после фиксации Q и cost; либо корректно доказанный epsilon-weight с известными bounds, но отдельный stage надёжнее.

### CCS-AUDIT-005

**Severity:** HIGH  
**Категория:** CO2 / BUSINESS LOGIC / RESULTS  
**Файл и место:** `optimizer.py`, строки 233–266; `app.py`, строки 327–343; `main.py`, строки 65–77.

**Описание:** для выбранного, но поздно подключённого предприятия generated/residual CO₂ до подключения записывается как 0. `cumulative_residual_co2_mt` также считает только capture-residual активного периода. Для unselected plant residual, напротив, считается по всему horizon/lifetime.

**Как воспроизвести:** flow 1 Mt/y, efficiency 0.5, life/horizon 3, storage 1 Mt; storage вынуждает старт в 2026 на 2 года.

**Фактическое поведение:** 2025 export показывает generated=0 и residual=0; cumulative residual=1 Mt.

**Ожидаемое поведение:** до подключения plant генерирует 1 Mt/y и выбрасывает 1 Mt/y; horizon residual = 2 Mt (1 до подключения + 0.5×2 после).

**Причина:** flat analytics использует `is_active` как условие существования/эмиссии plant, а DTO выбранного plant не добавляет unabated pre-connection interval.

**Предлагаемое исправление:** раздельно моделировать `plant_operating`, `capture_active`, `generated`, `captured`, `residual`; определить и документировать scope всех cumulative metrics.

### CCS-AUDIT-006

**Severity:** HIGH  
**Категория:** EXPORT / SECURITY  
**Файл и место:** `data_io.py`, `save_results_to_excel()` и `save_results_to_csv_zip()`, строки 168–194.

**Описание:** plant names, начинающиеся с `=`, `+`, `-`, `@`, экспортируются без neutralization. XlsxWriter превращает `=...` в реальную Excel formula; CSV сохраняет опасный prefix.

**Как воспроизвести:** name `=HYPERLINK("file:///C:/Windows/win.ini","click")`; экспортировать XLSX/CSV ZIP.

**Фактическое поведение:** XLSX cell `data_type='f'`; CSV parsed field начинается с `=`.

**Ожидаемое поведение:** пользовательские labels остаются plain text.

**Причина:** default XlsxWriter option `strings_to_formulas=True`, CSV не санитизируется для spreadsheet consumers.

**Предлагаемое исправление:** создать workbook с `strings_to_formulas=False`, neutralize formula prefixes для CSV (например, leading apostrophe с явной политикой), добавить regression tests для всех четырёх prefixes.

### CCS-AUDIT-007

**Severity:** HIGH  
**Категория:** UI / STATE / CONSISTENCY  
**Файл и место:** `app.py`, строки 204–221, 363–375, 544–575 и 620–627.

**Описание:** изменение system number inputs не инвалидирует `st.session_state.run_results`.

**Как воспроизвести:** решить case с capacity 10 и capture 5.4 Mt; затем изменить capacity на 1, не нажимая Run.

**Фактическое поведение:** old metric `5.400 Mt` и старые tables остаются; limit lines строятся уже из нового `sys_params`, поэтому график совмещает old Used и new Limit.

**Ожидаемое поведение:** любое изменение effective input немедленно помечает результат stale/очищает его; export недоступен до rerun.

**Причина:** results очищаются только на Run/New/Load, но не через `on_change` или scenario hash.

**Предлагаемое исправление:** хранить immutable input fingerprint вместе с result и отображать его только при совпадении; callbacks всех input widgets очищают result.

### CCS-AUDIT-008

**Severity:** HIGH  
**Категория:** UI / INPUT / ERROR HANDLING  
**Файл и место:** `app.py`, строки 139–164, 204–221, 255–257.

**Описание:** JSON state присваивается session state до schema validation. Partial dictionary затем индексируется вне load `try`; `SystemParameters(**...)` также расположен до optimization `try`.

**Как воспроизвести:** JSON с `{"system_parameters":{"planning_horizon_y":3},"plants":[]}`.

**Фактическое поведение:** следующая отрисовка страницы падает с uncaught `KeyError: 'start_year'`; state уже частично заменён.

**Ожидаемое поведение:** файл полностью валидируется во временных объектах и либо атомарно применяется, либо state не меняется.

**Причина:** нет transactional load/schema completeness check.

**Предлагаемое исправление:** parse → canonical validate → build full DataFrame/SystemParameters → commit state. Весь conversion должен быть внутри controlled error boundary.

### CCS-AUDIT-009

**Severity:** HIGH  
**Категория:** DEPENDENCIES / PORTABILITY / STRUCTURE  
**Файл и место:** `venv/pyvenv.cfg`, строки 1–7; `README.md`, строки 34–41.

**Описание:** project содержит 449.4 MB `venv/` с абсолютной ссылкой на отсутствующий user-local WindowsApps Python.

**Как воспроизвести:** `venv\Scripts\python.exe --version`.

**Фактическое поведение:** `No Python at ...Python.3.11...python.exe`; README-команда activate/run не даёт рабочий runtime без пересоздания.

**Ожидаемое поведение:** environment воспроизводится из manifest, а не поставляется как непереносимый binary tree.

**Причина:** локальный virtualenv включён в проект; `.gitignore` отсутствует.

**Предлагаемое исправление:** удалить `venv/`, `__pycache__/`, добавить `.gitignore`, описать recreate workflow и поддерживаемый Python; при необходимости дать lock/hash file.

### CCS-AUDIT-010

**Severity:** MEDIUM  
**Категория:** TYPES / IMPORT  
**Файл и место:** `data_io.py`, строки 121–142 и 150–162.

**Описание:** Excel/CSV loader использует `int(value)`, который молча truncates fractions; blank name через `str(NaN)` становится строкой `"nan"`.

**Как воспроизвести:** horizon/id/lifetime = 1.9, blank name.

**Фактическое поведение:** все integer fields становятся 1, name становится `"nan"`, scenario принимается.

**Ожидаемое поведение:** 1.9 в integer field и blank name отклоняются с row/column-specific error.

**Причина:** coercion выполняется до проверки exactness/missingness.

**Предлагаемое исправление:** сначала проверять `pd.isna`, integer exactness и bool; сообщать sheet/row/column/value.

### CCS-AUDIT-011

**Severity:** MEDIUM  
**Категория:** CLI / FILES  
**Файл и место:** `main.py`, строки 7–29 и 49–52; `README.md`, строки 47–52.

**Описание:** default `test_scenario.json` и документированный `example_scenario.xlsx` ищутся в root, но файлы лежат в `cases/`; все ошибки завершаются process exit code 0; valid run без предупреждения перезаписывает `results.json` в cwd.

**Как воспроизвести:** `python main.py`; затем invalid case; проверить `$LASTEXITCODE`.

**Фактическое поведение:** file-not-found/validation failure, exit=0; automation считает run успешным.

**Ожидаемое поведение:** правильный default/path или required positional arg, non-zero exit on error, explicit/atomic output path.

**Причина:** `return` вместо `sys.exit(nonzero)`, hardcoded relative filenames.

**Предлагаемое исправление:** `argparse`, required input или `cases/test_scenario.json`, `--output`, atomic write и exit codes 2/3/4.

### CCS-AUDIT-012

**Severity:** MEDIUM  
**Категория:** SOLVER / ERROR HANDLING  
**Файл и место:** `optimizer.py`, строки 131–137 и 195–201; `main.py`, строки 38–44.

**Описание:** non-optimal statuses возвращают одинаковый `None` и описываются как possible infeasibility; `PulpSolverError` не ловится API/CLI.

**Как воспроизвести:** synthetic statuses Infeasible/Unbounded/Not Solved/Undefined и synthetic solver exception.

**Фактическое поведение:** статусы не различаются; exception выходит наружу; CLI traceback.

**Ожидаемое поведение:** typed result/status с отдельными user messages; solver failure контролируется.

**Причина:** API использует `Optional[dict]`, теряя status/error metadata.

**Предлагаемое исправление:** `OptimizationOutcome(status, solution, diagnostics)`; catch только solver-specific exceptions; frontend mapping по status.

### CCS-AUDIT-013

**Severity:** MEDIUM  
**Категория:** UI / VALIDATION / TABLES  
**Файл и место:** `data_io.py`, строки 38–69; `app.py`, строки 261–270, 385–388, 662–675.

**Описание:** whitespace/None/list-like names не валидируются; duplicate names разрешены, но chart/filter ключуются только по name. Имя `All Plants` конфликтует с sentinel.

**Как воспроизвести:** два IDs с name `Same`; либо name `"   "`/`"All Plants"`.

**Фактическое поведение:** whitespace accepted; analytics filter содержит один `Same`, растения визуально неразличимы; `All Plants` нельзя выбрать как конкретный plant.

**Ожидаемое поведение:** non-empty normalized name; UI identity по `(id, name)`; reserved label не конфликтует.

**Причина:** business key и display label смешаны.

**Предлагаемое исправление:** validate/strip name; option objects/labels `[{id}] name`; charts group/color по plant_id с display label.

### CCS-AUDIT-014

**Severity:** MEDIUM  
**Категория:** RANGE / PERFORMANCE / OVERFLOW  
**Файл и место:** `app.py`, строки 204–221; `data_io.py`, строки 38–61; `optimizer.py`, строки 60–62, 132 и 196.

**Описание:** number inputs не имеют business min/max; validator не задаёт maxima; solver не имеет time limit/cancel. Формально finite values `1e200` проходят, а derived cost становится `inf`.

**Как воспроизвести:** flow=cost=`1e200`, life=2; либо огромный horizon/portfolio.

**Фактическое поведение:** validation accepted, prepared cost=`inf`; PuLP/solver падает либо UI может зависнуть на тяжёлом MILP.

**Ожидаемое поведение:** documented bounds, overflow-safe derived checks, solver time limit и понятный `Not Solved/timeout`.

**Причина:** только lower-bound validation; произведения не проверяются после вычисления.

**Предлагаемое исправление:** бизнес maxima, `math.isfinite` для derived values, variable/constraint estimate перед solve, configurable `timeLimit`/gap и cancellation UX.

### CCS-AUDIT-015

**Severity:** MEDIUM  
**Категория:** DOCUMENTATION  
**Файл и место:** `README.md`, строки 57 и 71–74; `OPTIMIZATION_LOGIC.md`, строки 55–56 и 96–110; `USER_MANUAL.md`, строки 81, 100–121.

**Описание:** документация противоречит текущему коду/runtime.

**Как воспроизвести:** сопоставить документы с `optimizer.py:164–171`, `app.py:227–245`, metadata зависимостей и empty-start frontend.

**Фактическое поведение:** docs говорят «нет tie-breaker», но он есть; manual обещает add/edit plants, но table read-only; Python 3.9+ заявлен, Streamlit 1.55 требует >=3.10; empty allowed starts якобы даёт zero metrics, но UI/CLI останавливаются; 25 лет с 2025 фактически заканчиваются 2049, не 2050.

**Ожидаемое поведение:** документация точно описывает shipped behavior и units (`capture_efficiency` как fraction 0–1, не неопределённый percentage).

**Причина:** изменения кода не синхронизированы с docs.

**Предлагаемое исправление:** executable documentation tests/contract table; обновлять docs в том же change set.

### CCS-AUDIT-016

**Severity:** LOW  
**Категория:** STRUCTURE / MAINTAINABILITY  
**Файл и место:** `app.py`, строки 5–6 и 43–58; `app.py`, строки 314–349; `main.py`, строки 53–82.

**Описание:** `os`, `glob`, `save_results()` и несколько imports мёртвые; post-processing результатов дублируется в UI/CLI; automated tests отсутствуют; bytecode нескольких Python версий лежит рядом с исходниками.

**Как воспроизвести:** AST/import search и поиск вызовов `save_results()`.

**Фактическое поведение:** одно и то же yearly/flat преобразование поддерживается в двух местах, создавая риск расхождения.

**Ожидаемое поведение:** один tested results builder и чистая package structure.

**Причина:** MVP вырос без выделения service layer/test suite.

**Предлагаемое исправление:** вынести analytics builder; удалить dead code/imports; добавить pytest suite и package metadata.

### CCS-AUDIT-017

**Severity:** LOW  
**Категория:** FLOATING POINT / CAPACITY  
**Файл и место:** `optimizer.py`, строки 116–129 и 181–190; `generate_results()`, строки 271–286.

**Описание:** CBC feasibility tolerance может вернуть формально Optimal с tiny превышением displayed limit.

**Как воспроизвести:** два flows 8.4 и 8.4000000001 при capacity 16.8.

**Фактическое поведение:** yearly load = 16.8000000001, excess ≈ `1e-10`, free capacity отрицательна.

**Ожидаемое поведение:** UI не показывает отрицательный остаток/нарушение без tolerance annotation.

**Причина:** solver tolerance и отсутствие post-solve invariant check/clamp.

**Предлагаемое исправление:** единая tolerance policy; assert constraints после solve; clamp только display-level noise, но не скрывать material violation.

### CCS-AUDIT-018

**Severity:** LOW  
**Категория:** UI / ERROR MESSAGE  
**Файл и место:** `app.py`, строки 287–289.

**Описание:** сообщение empty `allowed_starts` перечисляет только minimum time/hub capacity, хотя presolve также фильтрует по storage.

**Как воспроизвести:** annual cap 100, storage 1, plant capture 10×2, min duration 2.

**Фактическое поведение:** UI утверждает, что все plants fail minimum time or hub capacity.

**Ожидаемое поведение:** точная причина по каждому plant, включая storage.

**Причина:** hardcoded message не использует presolve diagnostics.

**Предлагаемое исправление:** вернуть structured filter reasons из `prepare_model_data()`.

### CCS-AUDIT-019

**Severity:** LOW  
**Категория:** EXPORT / JSON  
**Файл и место:** `app.py`, строки 169–174 и 511–520; `data_io.py`, строки 104–114.

**Описание:** `json.dumps` используется с default `allow_nan=True`. Из-за слабой validation scenario/results могут содержать bare `NaN`/`Infinity`, не являющиеся strict JSON.

**Как воспроизвести:** загрузить CSV/JSON с NaN и скачать scenario JSON.

**Фактическое поведение:** Python создаёт non-standard token; строгие consumers отклоняют файл.

**Ожидаемое поведение:** только RFC-compliant JSON или явный controlled export error.

**Причина:** non-finite values не очищаются, `allow_nan=False` не задан.

**Предлагаемое исправление:** finite validation + `allow_nan=False`; export validation до создания download button.

### CCS-AUDIT-020

**Severity:** LOW  
**Категория:** UI / GRAPHICS  
**Файл и место:** `app.py`, строки 385–388, 437–440, 475–478, 549–647.

**Описание:** palette содержит только 30 цветов, export chart height capped 450 px, UI chart height capped 350 px. При большом portfolio labels/цвета становятся неразличимыми. На нативном узком viewport tabs визуально обрезаются и требуют горизонтальной прокрутки.

**Как воспроизвести:** >30 selected plants/длинные names; viewport около 864 px.

**Фактическое поведение:** цвета повторяются, высота перестаёт расти; часть tab labels не видна одновременно.

**Ожидаемое поведение:** масштабируемая visual encoding/pagination и явный responsive UX.

**Причина:** fixed palette и hard cap.

**Предлагаемое исправление:** идентификаторы/фасеты, pagination/top-N, dynamic export height с разумным maximum и alternative table.

### CCS-AUDIT-021

**Severity:** INFO  
**Категория:** MODEL / BUSINESS ASSUMPTIONS  
**Файл и место:** `optimizer.py`, строки 24–62 и 116–129; `FUTURE_IMPROVEMENTS.md`.

**Описание:** модель неявно/частично явно предполагает constant annual emissions, efficiency и cost; мгновенный full-rate start; непрерывную работу до life/horizon; отсутствие shutdown/ramp-up; один scalar hub limit; storage только total volume; отсутствие transport/injection-specific cost, CAPEX/OPEX split, discounting, inflation, carbon price, hub expansion и outages.

**Как воспроизвести:** проследить derived scalar values и deterministic `l_pt`.

**Фактическое поведение:** эти параметры не являются year-dependent decision/input.

**Ожидаемое поведение:** не обязательно менять модель, но assumptions должны быть видны рядом с результатом и в документации.

**Предлагаемое исправление:** model-scope/assumptions panel и versioned formulation statement.

### CCS-AUDIT-022

**Severity:** INFO  
**Категория:** SOLVER / INFEASIBILITY  
**Файл и место:** `optimizer.py`, строки 81–83, 106–129 и 173–193.

**Описание:** для валидной модели все plants optional (`<=1`), ограничения upper-bound, поэтому all-zero vector всегда feasible. Реальный `Infeasible` практически недостижим; zero hub/storage дополнительно отклоняются validator-ом.

**Как воспроизвести:** любые строгие, но валидные constraints приводят к empty/no-selection, не к infeasible MILP.

**Фактическое поведение:** frontend language смешивает «нет допустимых подключений» с infeasibility.

**Ожидаемое поведение:** различать empty feasible optimum, no allowed starts и solver failure.

**Предлагаемое исправление:** уточнить terminology/status contract; если бизнес требует хотя бы одно подключение/target, добавить соответствующее constraint явно.

### CCS-AUDIT-023

**Severity:** INFO  
**Категория:** TIME / SCOPE  
**Файл и место:** `models.py`, строки 4–20.

**Описание:** explicit `end_year`, plant `earliest_start` и `latest_start` отсутствуют. End year вычисляется как `start_year + horizon - 1`; start window определяется только lifetime/min duration/horizon.

**Как воспроизвести:** проверить dataclasses/UI/template.

**Фактическое поведение:** тесты `earliest > latest` и пользовательские start windows неприменимы к текущей модели.

**Ожидаемое поведение:** либо явно обозначить `NOT APPLICABLE`, либо добавить поля как новую бизнес-функцию.

**Предлагаемое исправление:** документировать scope; не добавлять ограничения без отдельного business decision.

## 4. Что прошло

- Python syntax/compile всех production-модулей.
- Точные dependency pins совместимы между собой в Python 3.12 audit runtime (`pip check` PASS).
- Capture efficiency однозначно принимается как fraction `(0, 1]`: 0.9 и 1 проходят; 0, 90, 100, negative и >1 отклоняются. UI label/docs всё ещё требуют явного пояснения.
- Ручные MAN-A…MAN-E дали ожидаемые selection/start/duration/capture/cost.
- Single start per plant, annual capacity по каждому году и total storage constraint работают на проверенных малых cases.
- Horizon=1 и lifetime/min-duration boundary не показали off-by-one дефектов.
- Mt→t множитель `1e6`, total cost и weighted average cost совпали с ручным пересчётом.
- Summary, plant totals и yearly captured totals совпали в проверенном case.
- 10 идентичных tie runs дали одинаковый результат в текущем CBC; это не является cross-platform tie-break guarantee.
- HTML-like/Unicode/quotes/newlines/300-char name не вызвали XSS/crash в AppTest; `unsafe_allow_html` не используется.
- XLSX содержит 5 sheets; CSV ZIP содержит 5 files; JSON сохраняет Unicode/quotes.
- SVG export дал корректный XML для empty, one-point, 1,000-point, Unicode/long label, huge и negative datasets. `labelLimit=1000` установлен; export marks используют opacity 1.0.
- `vl-convert` error изолирован `try/except` в download renderer и не должен ронять всё приложение.

## 5. Матрица результатов тестирования

| Test ID | Проверка | Input | Expected | Actual | Status |
|---|---|---|---|---|---|
| STRUCT-001 | Python compile | 6 production modules | no syntax error | exit 0 | PASS |
| DEP-001 | Bundled venv | `venv\\Scripts\\python.exe --version` | runnable | missing absolute interpreter | FAIL |
| DEP-002 | Pinned dependencies | exact requirements, Python 3.12 | compatible | `pip check` clean | PASS |
| DEP-003 | Claimed Python 3.9 | Streamlit 1.55 metadata | supports 3.9 | requires >=3.10 | FAIL |
| CLI-001 | Default CLI | no args | example run/help | missing `test_scenario.json`, exit 0 | FAIL |
| CLI-002 | Valid JSON CLI | `cases/test_scenario.json` | solve/export | 139.086 Mt, export created | PASS |
| CLI-003 | Invalid CLI exit | negative capacity case | non-zero | exit 0 | FAIL |
| CLI-004 | CP1251 stdout | valid case | solve | UnicodeEncodeError | FAIL |
| WEB-001 | Streamlit server | headless port 8765 | HTTP healthy | health/root 200 | PASS |
| NATIVE-001 | Native render | local Streamlit | all main controls/tabs | rendered; empty-case error visible | PASS |
| UI-001 | Initial AppTest | defaults | no exception | no exception | PASS |
| UI-002 | Widget bounds | six numeric fields | business min/max | platform-wide extremes | FAIL |
| UI-003 | 0 plants | Run | clear controlled message | clear error, no crash | PASS |
| UI-004 | Unusual name | Unicode/HTML/quotes/newline/300 chars | safe run | 5.4 Mt, 4 charts, no error | PASS |
| UI-005 | State invalidation | change capacity after solve | clear old result | old metric/result remain | FAIL |
| UI-006 | Explicit rerun | reduced capacity | controlled result | controlled no-start error | PASS |
| UI-007 | Partial JSON-like state | only horizon key | validation error | page KeyError | FAIL |
| UI-008 | Duplicate names | two `Same` IDs | distinguishable | one filter option | FAIL |
| UI-009 | Whitespace name | `"   "` | reject | accepted | FAIL |
| UI-010 | Storage-filter message | only storage blocks | mentions storage | mentions min/hub only | FAIL |
| UI-011 | Negative horizon | -1 | clear validation | clear validation | PASS |
| MAN-A | One plant | 2 Mt/y, η=.9, 3 y | 5.4 Mt, €270m | exact | PASS |
| MAN-B | Capacity competition | flows 4/5, cap 5 | select flow 5 | selected plant 2 | PASS |
| MAN-C | Equal capture/different cost | 50 vs 20 €/t | cheaper plant | cheaper plant | PASS |
| MAN-D | Small storage | 4 Mt/y×2, G=6 | start year 2, 4 Mt | exact | PASS |
| MAN-E | Life below minimum | life 1, min 2 | no starts | no starts | PASS |
| TIME-001 | One-year horizon | T=1, life=1, min=1 | one active year | exact | PASS |
| TIME-002 | Life ends mid-horizon | T=5, life=3, min=2 | starts 1/2, durations 3/2 | exact | PASS |
| TIME-003 | Life equals minimum | life=min=2 | only start 1 | exact | PASS |
| TIME-004 | Horizon 0 | T=0 | reject | validation error | PASS |
| TIME-005 | Explicit end/start windows | end/earliest/latest fields | test | fields absent | NOT TESTED |
| EFF-001 | Efficiency semantics | 0,1,.9,90,100,-.1,>1 | accept 1/.9 only | exact | PASS |
| CAP-001 | One below cap | 4 vs 5 | load 4 | 4 | PASS |
| CAP-002 | One equal cap | 5 vs 5 | load 5 | 5 | PASS |
| CAP-003 | One above cap | 5.0000001 vs 5 | filtered | filtered | PASS |
| CAP-004 | Two exact sum | 2+3 vs 5 | load 5 | 5 | PASS |
| CAP-005 | Two exceed | 3+3 vs 5 | select one | load 3 | PASS |
| STOR-001 | Exact total storage | 5×2, G=10 | 10 | 10 | PASS |
| STOR-002 | Slightly smaller storage | G=9.9999999 | late 1-year, 5 | 5 | PASS |
| STOR-003 | Small storage | G=5 | 5 | 5 | PASS |
| STAGE2-001 | Preserve Stage 1 | delta 9.9 t | no loss | loses 9.9 t | FAIL |
| STAGE2-002 | True cost minimum | €0.40 vs €0.60 schedules | €0.40 | €0.60 | FAIL |
| TIE-001 | Repeatability | equal plants ×10 | stable per environment | 10/10 same | PASS |
| TIE-002 | Tie priority | equal capture/cost/time | no claimed plant priority | arbitrary plant 1 | WARNING |
| TYPE-SYS-ALL | System type matrix | str/None/NaN/inf/bool/list/dict/etc. | early controlled coercion/error | many invalid values accepted | FAIL |
| TYPE-PLANT-ALL | Plant type matrix | same matrix | early controlled coercion/error | many invalid values accepted | FAIL |
| TYPE-DOWNSTREAM-001 | Fractional horizon | 1.5 | validation error | deep `range()` TypeError | FAIL |
| TYPE-DOWNSTREAM-002 | String start year | `"2025"` | validation error/coercion | result TypeError | FAIL |
| FINITE-001 | NaN cost | NaN | reject before PuLP | PuLP error Stage 2 | FAIL |
| FINITE-002 | inf cost | inf | reject before PuLP | PuLP error Stage 2 | FAIL |
| FINITE-003 | NaN/inf flow/life | non-finite | reject | accepted then empty/silent | FAIL |
| EXTREME-001 | Finite overflow | 1e200×1e200×1e6 | reject | derived `inf` | FAIL |
| LOAD-001 | Excel fractional ints | 1.9 and blank | reject | truncates to 1, name `nan` | FAIL |
| LOAD-002 | CSV fractional ints | 1.9 and blank | reject | truncates to 1, name `nan` | FAIL |
| ZERO-001 | 0 flow/cost/cap/storage/η | zero values | controlled result/error | clear validation errors | PASS |
| FLOAT-001 | Just above cap | 16.8000000001 vs 16.8 | reject | rejected | PASS |
| FLOAT-002 | Just below cap | 16.7999999999 vs 16.8 | accept | accepted | PASS |
| FLOAT-003 | 0.1+0.2 | capacity comparison | controlled | accepted | PASS |
| FLOAT-004 | 0.333333333 | exact boundary | accept | accepted | PASS |
| FLOAT-005 | Combined tiny excess | 8.4+8.4000000001 | no displayed excess | excess ~1e-10 | WARNING |
| CO2-001 | Pre-connection residual | late start | year 1 residual=1 | residual=0 | FAIL |
| COST-001 | Units/average | 5.4 Mt×50 €/t | €270m, 50 €/t | exact | PASS |
| CONSIST-001 | Summary/plant/year totals | solved case | equal | all 4.0 Mt | PASS |
| SOLVER-001 | Infeasible status | synthetic | controlled non-result | `None` | PASS |
| SOLVER-002 | Unbounded/Not Solved/Undefined | synthetic | controlled non-result | `None`, vague message | WARNING |
| SOLVER-003 | Solver exception | synthetic PulpSolverError | controlled outcome | exception escapes API | FAIL |
| EXPORT-001 | XLSX formula safety | name starts `=` | string cell | formula cell | FAIL |
| EXPORT-002 | ZIP completeness | normal result | 5 CSV files | 5 | PASS |
| EXPORT-003 | CSV formula safety | name starts `=` | neutralized | dangerous prefix remains | FAIL |
| EXPORT-004 | JSON Unicode/quotes | dangerous/quoted name | preserved | preserved | PASS |
| SVG-001 | SVG edge cases | empty/1/1000/Unicode/huge/negative | valid SVG | valid XML all cases | PASS |
| SVG-002 | Word insertion | generated SVG | insert/open in Word | Word unavailable | NOT TESTED |
| PERF-001 | 50×25 | 1,050 binaries | completes | solve ~0.30 s | PASS |
| PERF-002 | 200×50 | 9,200 binaries | smoke completes | solve 3.157 s | PASS |

## 6. Неприменимые и непроверенные части

- **NOT APPLICABLE:** explicit `end_year`, plant `earliest_start`/`latest_start` — таких полей и ограничений в проекте нет.
- **NOT TESTED:** реальная вставка SVG в Microsoft Word — Word UI/COM не были доступны. Сам SVG был создан и XML-валидирован, но это не заменяет Office gate.
- **NOT TESTED:** cross-platform Linux/macOS native UI и другие CBC builds.
- **NOT TESTED:** worst-case MILP benchmark, длительная soak/concurrency нагрузка и browser memory profile.
- **NOT TESTED:** реальная потеря `vl-convert-python` из установленного production environment; обработчик ошибки проверен статически, а нормальный exporter — runtime.

## 7. Остаточные риски

- Даже после исправления найденных дефектов решение остаётся чувствительным к solver/version при равнозначных plant-level optima, если не введён детерминированный третичный критерий.
- Простая total-storage постановка корректна при неотрицательных потоках, но не моделирует injection-rate/storage-site dynamics.
- Отсутствие time limit/cancel остаётся operational risk на реальных portfolios с конфликтующими constraints.
- Rule-based explanations эвристические и не являются доказательством причинности solver decision.
- `max_co2_mt` хранится/показывается и лишь предупреждается через `print`, но фактически не ограничивает модель; это требует явной документации или удаления redundant field.

## 8. Решение о пригодности

**`REJECTED — critical issues`**

Минимальные release gates перед повторной приёмкой:

1. устранить CP1251/Unicode blocker;
2. ввести единую строгую finite/type/range validation для всех ingress paths;
3. сделать Stage 2 действительно lexicographic и вынести tie-breaker в отдельный stage;
4. исправить pre-connection residual/generated accounting;
5. инвалидировать stale Streamlit results по input fingerprint;
6. закрыть XLSX/CSV formula injection;
7. удалить непереносимый `venv/` и синхронизировать документацию;
8. добавить автоматические regression tests из `audit_evidence/` как поддерживаемый test suite.
