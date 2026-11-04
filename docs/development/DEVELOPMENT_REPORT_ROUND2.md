# CCS Hub Optimization Tool — development report, round 2

Дата завершения: 2026-09-18.

Итоговый статус разработки: **READY FOR RE-AUDIT — ROUND 2**.

Это статус разработчика, а не независимый `ACCEPTED`.

## Audit findings

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| -------- | -------- | ---------- | ---------- | --- | --------------- | ------ |
| CCS-REAUDIT-001 | HIGH | Да: CP1251 CLI, `Plant 😀 漢字`, exit `1`, result уже записан, затем `UnicodeEncodeError`. | CLI печатал оригинальный пользовательский Unicode прямо в stdout/stderr без fallback для ограниченной кодовой страницы. | В CLI entrypoint stdout/stderr переводятся в `backslashreplace` только на output boundary. Внутренние данные и UTF-8/JSON сохраняют исходный Unicode. | CP1251 и UTF-8 subprocess; кириллица, CJK, японский, арабский, emoji, mixed и combining names; exit `0`, JSON round-trip исходных имён. | FIXED |
| CCS-REAUDIT-002 | HIGH | Да: допустимый `1e-9 Mt` давал decision `0`, capture `0`, а положительный остаток capacity/storage clamp-ился в `0`. | CBC получал CO₂ objective/constraints в Mt, поэтому минимальный coefficient был численно пренебрежим; presentation clamp применялся и к положительному остатку. | CO₂ coefficients/limits внутри MILP масштабируются в tonnes (`×1e6`), внешние Mt не меняются. Определены minimum derived capture/cost, CBC/constraint/objective tolerances; положительный остаток не clamp-ится. | Значения ниже/exact/выше minimum, `1e-9`, `1e-8`, `1e-6`, `1`; objective/load/free/storage; два конкурирующих минимальных plants; derived-underflow rejection; прежний float-boundary case. | FIXED |
| CCS-REAUDIT-003 | HIGH | Да: CBC `Stopped on time` → `LpStatus=Optimal`, `LpSolution=Solution Found`; прежний pipeline сообщал `optimal`. | `_solve()` и consumers использовали только общий PuLP status и отбрасывали solution status/доказанность. | Единый `interpret_solver_termination()` сопоставляет оба статуса с `OPTIMAL`, `FEASIBLE_NOT_PROVEN_OPTIMAL`, `INFEASIBLE`, `UNBOUNDED`, `NO_SOLUTION`, `SOLVER_ERROR`. Stage 1/2 останавливаются; Stage 3 возвращает доказанный Stage 2 с непроверенным tie-break. UI, CLI и Summary используют один semantic status. | CBC solution-file contract; реальный compact timeout; реальный `200×50`, 9,200 decisions; Stage 3 fallback; UI/CLI/JSON summary consumer tests. | FIXED |
| CCS-REAUDIT-004 | MEDIUM | Да: `10**400` вызывал raw `OverflowError`, CLI traceback и exit `1`. | Integer validator выполнял `float(value)` до exact bound check; real conversion не оборачивал overflow. | Integral values проверяются как arbitrary-precision integers до float conversion; опасные real conversions дают контролируемый `ValueError`. | JSON `±10**100`, `±10**1000`, `±1e309`; direct parser и CLI error-path без traceback. | FIXED |
| CCS-REAUDIT-005 | MEDIUM | Да: две строки annual capacity `10` и `1` принимались как last-wins `1`. | `dict(zip(...))` терял дубликаты до валидации. | Loader требует exact `Parameter`/`Value` headers, непустые уникальные keys и exact required key set до создания mapping. Все duplicates отклоняются с row/value context. | Unique; duplicate same value; duplicate conflict; multiple duplicate parameters in one workbook. | FIXED |
| CCS-REAUDIT-006 | MEDIUM | Да: `max_co2_mt=1` показывался как input, но model capture был `100 Mt`; изменение поля меняло fingerprint без изменения solve. | Производное значение было оформлено как независимый user input и лишь сопровождалось warning. | Поле удалено из UI/current scenario contract и fingerprint state. Внутреннее legacy-поле type/range-валидируется и всегда нормализуется к `co2_flow_mtpy × remaining_life_y`; оно не может влиять на модель. | Matching и contradictory legacy inputs нормализуются до derived `6/100 Mt`; AppTest подтверждает отсутствие `max_co2_mt` в текущем plants input state; adversarial scenario PASS. | FIXED |
| CCS-REAUDIT-007 | MEDIUM | Да: Hub Load dataset создавался только из `active_in_year == True`, поэтому нулевые годы отсутствовали. | Sparse plant-contribution rows одновременно использовались как временная ось графика. | Добавлен full-horizon scaffold: одна row на год с exact `hub_load_mtpy` (включая `0`) и `limit_mtpy`; plant bars остаются sparse и наслаиваются на scaffold. | Dataframe tests для leading/gap/trailing zero years, all-zero и single active year; unique years равно horizon; UI AppTest генерирует все charts/SVG. | FIXED |

## Tests

- Project suite: **39 passed, 0 failed, 0 skipped** (baseline был 24).
- `audit_evidence/runtime_checks.py`: **69 PASS, 0 FAIL, 1 WARNING**.
  - Единственный warning — неопределённая plant identity при полностью равных capture/cost/start objectives; это ранее принятое ограничение, не регрессия.
- `audit_evidence/ui_checks.py`: **11 PASS, 0 FAIL**.
- `audit_evidence/reaudit_adversarial.py`: **7/7 READV PASS**; файл не изменялся.
- Brute-force oracle внутри adversarial harness: **30/30 models PASS**.
- Real CBC timeout integration: **PASS**, `200 plants × 50 years`, `9,200` binary decisions, forced `0.8 s`; PuLP `Optimal` + solution `Solution Found` преобразованы в `feasible_not_proven_optimal`, incumbent сохранён.
- Clean Python 3.12 environment outside project: exact `requirements.txt` install **PASS**.
- `pip check`: **No broken requirements found**.
- Python source parse/compile gate: **PASS**.
- SVG/export: Streamlit AppTest successfully generated the four application charts/downloads after the Hub Load change; dedicated SVG XML regressions remain green.

## Modified production files

- `optimizer.py` — tonne scaling, documented numeric contract, centralized solver termination semantics, safe lexicographic stage policy, positive-remainder handling.
- `validation.py` — arbitrary-size integer/range handling, controlled real conversion, derived `max_co2_mt` normalization.
- `main.py` — safe CLI stream boundary, feasible-not-proven exit/status/export behavior.
- `models.py` — optimization status/message in exported system summary.
- `data_io.py` — strict `SystemParameters` workbook structure and duplicate detection; CLI summary status rendering.
- `analytics.py` — full-horizon Hub Load chart source builder.
- `app.py` — removal of `max_co2_mt` from the current user input contract; feasible-not-proven UI; full-horizon Hub Load scaffold/limit.

Documentation:

- `README.md` — CLI Unicode/status contract, derived-field semantics, supported numeric range/scaling.
- `OPTIMIZATION_LOGIC.md` — exact units, scaling, tolerances, rounding boundary and solver-status contract.
- `USER_MANUAL.md` — user-visible timeout semantics and zero-year chart behavior.

## Added tests and evidence

- `tests/test_round2_regressions.py` — all seven round-2 defect classes and adjacent boundaries.
- `audit_evidence/round2_timeout_integration.py` — real CBC `200×50` timeout integration.
- `DEVELOPMENT_TASK_ROUND2.md` — immutable copy of the assignment.
- `DEVELOPMENT_PROGRESS_ROUND2.md` — reproduction/root-cause/fix/test journal.

## Remaining limitations

- The installed native-app automation surface was unavailable in this session, so Microsoft Word was not re-driven in round 2. `chart_export.py` itself was not changed; the preceding independent Word 16.0 insertion/save/reopen gate remains the latest native Word evidence. The changed Hub Load chart was nevertheless converted to SVG successfully through the application path and the SVG regression suite passed.
- A very short CBC timing test may return either `NO_SOLUTION` or `FEASIBLE_NOT_PROVEN_OPTIMAL` depending on host load; neither is reported as `OPTIMAL`. The deterministic CBC solution-file contract and the real `200×50` incumbent integration cover both semantic branches.
- Exact-equivalent schedules still have no fourth plant-ID priority, matching the previously documented business contract.

## Release gate

**READY FOR RE-AUDIT — ROUND 2**

Не присваивать проекту `ACCEPTED` без нового независимого аудита.
